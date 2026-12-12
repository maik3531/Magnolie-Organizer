using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace MagnolieOrganizer.Windows;

internal static partial class NoteImportPackageCheck
{
    // Observers always call the original methods, and never fabricate a result,
    // merge notes, acknowledge a save, or replace the application's data.
    private const string ObserverScript = """
        (() => {
          const proof = { init: null, imports: [], acks: [], sequence: 0 };
          window.__noteImportPackage917 = proof;
          const copy = value => value === undefined ? null : JSON.parse(JSON.stringify(value));
          function observe(app) {
            for (const [name, bucket] of [['init', 'init'], ['importErgebnis', 'imports'], ['gespeichert', 'acks']]) {
              const original = app[name];
              if (typeof original !== 'function') throw new Error('Missing product callback: ' + name);
              app[name] = function(...args) {
                const item = { sequence: ++proof.sequence, payload: copy(args[0]),
                  observedAfterImport: proof.imports.length > 0 };
                if (bucket === 'init') proof.init = item;
                else proof[bucket].push(item);
                return Reflect.apply(original, this, args);
              };
            }
          }
          Object.defineProperty(window, 'App', { configurable: true, enumerable: true,
            set(app) {
              observe(app);
              Object.defineProperty(window, 'App', { value: app, writable: true, configurable: true, enumerable: true });
            }
          });
        })();
        """;

    private sealed record SaveRequest(int Id, string Hash, string Text);

    private static void RunGui(Request request, WindowsPaths paths, JsonObject report, JsonObject? imported)
    {
        ApplicationConfiguration.Initialize();
        Exception? failure = null;
        string? bridgeError = null;
        var commands = 0;
        var closingReady = false;
        var saveRequests = new Dictionary<int, SaveRequest>();
        var autostartBefore = TraySettingsService.CaptureAutostart();
        using var lifetime = new CancellationTokenSource(TimeSpan.FromSeconds(request.Timeout));
        using var form = new MainForm(paths: paths, notifications:
            new WindowsCallNotifications(_ => Task.FromResult(false), isolationId: Guid.NewGuid(), listen: false));
        var webView = (WebView2)typeof(MainForm).GetField("webView", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(form)!;
        Task<string>? observationInstall = null;
        webView.CoreWebView2InitializationCompleted += (_, args) =>
        {
            if (!args.IsSuccess) { bridgeError = "WebView2 initialization failed."; return; }
            observationInstall = webView.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync(ObserverScript);
            webView.CoreWebView2.WebMessageReceived += (_, message) =>
            {
                try
                {
                    if (!Uri.TryCreate(message.Source, UriKind.Absolute, out var source) ||
                        source.Scheme != "https" || source.Host != "app.magnolie.invalid") return;
                    var value = JsonNode.Parse(message.TryGetWebMessageAsString())!.AsObject();
                    switch (Text(value, "cmd"))
                    {
                        case "import":
                            commands++;
                            if (request.Phase != "import" || Text(value, "art") != "lotus" || value.ContainsKey("pfad") || value.ContainsKey("requestId"))
                                bridgeError = "The import did not use the ordinary native Lotus file dialog.";
                            report["nativeImportCommandCount"] = commands;
                            break;
                        case "speichern":
                            var id = value["id"]!.GetValue<int>(); var text = Text(value, "text");
                            Require(id > 0 && text.Length is > 0 and <= 4 * 1024 * 1024, "Invalid observed save request.");
                            Require(!saveRequests.ContainsKey(id), "Repeated native save request ID.");
                            saveRequests.Add(id, new(id, HashText(text), text));
                            break;
                        case "beenden_bereit":
                            if (report["normalCloseRequested"]?.GetValue<bool>() != true)
                                bridgeError = "The application attempted to close before the import proof was complete.";
                            closingReady = true; report["beendenBereitObserved"] = true;
                            break;
                    }
                }
                catch (Exception error) { bridgeError = error.Message; }
            };
        };
        form.FormClosed += (_, _) =>
        {
            if (failure is null && closingReady && report["normalCloseRequested"]?.GetValue<bool>() == true)
                report["normalCloseCompleted"] = true;
        };
        form.Shown += async (_, _) =>
        {
            try
            {
                var area = Screen.FromHandle(form.Handle).WorkingArea;
                var frameWidth = form.Width - form.ClientSize.Width;
                var frameHeight = form.Height - form.ClientSize.Height;
                Require(frameWidth >= 0 && frameHeight >= 0, "The native window frame could not be measured.");
                report["desktop"] = new JsonObject {
                    ["sessionId"] = report["sessionId"]!.GetValue<int>(),
                    ["clientWidth"] = form.ClientSize.Width, ["clientHeight"] = form.ClientSize.Height,
                    ["frameWidth"] = frameWidth, ["frameHeight"] = frameHeight,
                    ["workAreaWidth"] = area.Width, ["workAreaHeight"] = area.Height };
                if (!InteractiveDesktop() || area.Width < 1200 + frameWidth || area.Height < 700 + frameHeight ||
                    form.ClientSize.Width < 1200 || form.ClientSize.Height < 700)
                    throw new Blocked("The live Windows desktop must fit at least 1200 x 700 client pixels and its measured window frame.");
                await UntilAsync(() =>
                {
                    Require(bridgeError is null, bridgeError ?? "");
                    return Task.FromResult(observationInstall is not null);
                }, lifetime.Token);
                await observationInstall!.WaitAsync(lifetime.Token);
                var web = webView.CoreWebView2;
                await UntilAsync(async () =>
                {
                    Require(bridgeError is null, bridgeError ?? "");
                    var value = await EvaluateAsync(web, "({ready:!!window.__noteImportPackage917?.init && !!window.OrganizerTest?.daten})", lifetime.Token);
                    return value["ready"]?.GetValue<bool>() == true;
                }, lifetime.Token);
                var initial = await SnapshotAsync(web, lifetime.Token);
                var init = initial["proof"]!["init"]!["payload"]!.AsObject();
                Require(Text(init, "datenPfad") == paths.Data && init["gesperrt"]?.GetValue<bool>() == false &&
                    init["neu"]?.GetValue<bool>() == false, "The UI did not load the existing isolated book through the native initialization path.");
                Require(JsonNode.DeepEquals(Notes(initial["notes"]), report["beforeNotes"]), "The native-loaded initial notes differ from the profile.");
                if (request.Phase == "import")
                {
                    var picker = SelectOwnFileAsync(form.Handle, Path.Combine(request.CaseRoot, "input.csv"), lifetime.Token);
                    try
                    {
                        // Real DOM button handlers: no App.importErgebnis, ImportAsync,
                        // mergeNotizen or native path/requestId shortcut is invoked here.
                        await EvaluateAsync(web, """
                            (() => {
                              const settings = document.querySelector('#knopf-einstellungen');
                              if (!settings || settings.disabled) throw new Error('Settings button unavailable');
                              settings.click();
                              const tab = document.querySelector('#einst-tab-import');
                              if (!tab || tab.disabled) throw new Error('Import tab unavailable');
                              tab.click();
                              const matches = [...document.querySelectorAll('#einst-seite-import button')]
                                .filter(button => button.textContent.startsWith('Lotus Organizer'));
                              if (matches.length !== 1 || matches[0].disabled) throw new Error('Lotus import button unavailable');
                              matches[0].click();
                              return {clicked:true};
                            })()
                            """, lifetime.Token);
                        var pickerCount = await picker.WaitAsync(lifetime.Token);
                        report["nativePickerSeen"] = pickerCount == 1; report["nativePickerCount"] = pickerCount;
                        Require(pickerCount == 1, "Exactly one native file picker must be observed.");
                    }
                    catch { lifetime.Cancel(); try { await picker; } catch (Exception) { } throw; }
                    JsonObject? proof = null;
                    JsonObject? save = null;
                    await UntilAsync(async () =>
                    {
                        Require(bridgeError is null, bridgeError ?? "");
                        proof = await SnapshotAsync(web, lifetime.Token);
                        var events = proof["proof"]!.AsObject();
                        var imports = events["imports"]!.AsArray();
                        Require(imports.Count <= 1, "More than one native import result was delivered.");
                        if (imports.Count != 1) return false;
                        var response = imports[0]!["payload"]!.AsObject();
                        Require(Text(response, "art") == "lotus" && !response.ContainsKey("requestId") &&
                            response["abgebrochen"]?.GetValue<bool>() != true && Text(response, "fehler").Length == 0,
                            "The native Lotus parser reported an error, cancellation or shortcut response.");
                        Require(Text(response, "datei") == "input.csv" && response["uebersprungen"]?.GetValue<int>() == 0 &&
                            new[] { "termine", "aufgaben", "kontakte", "jahrestage", "geburtstage" }
                                .All(field => response[field] is JsonArray collection && collection.Count == 0),
                            "The fixture was not read exclusively as three note rows.");
                        var rows = response["notizen"]!.AsArray();
                        var expected = request.CaseId is "empty-reverse" or "existing-left"
                            ? new[] { ("A", "B|C"), ("A|B", "C"), ("A", "B|C") }
                            : new[] { ("A|B", "C"), ("A", "B|C"), ("A|B", "C") };
                        Require(rows.Count == 3 && rows.Select((row, i) => Text(row!.AsObject(), "titel") == expected[i].Item1 &&
                            Text(row.AsObject(), "text") == expected[i].Item2).All(x => x), "The actual native parser did not return the three fixture rows in order.");
                        report["importedRows"] = new JsonArray(rows.Select(row => (JsonNode)new JsonObject {
                            ["titel"] = Text(row!.AsObject(), "titel"), ["text"] = Text(row.AsObject(), "text") }).ToArray());
                        report["nativeImportObserved"] = true;
                        CheckNotes(request, Notes(proof["notes"]));
                        foreach (var ackItem in events["acks"]!.AsArray().OfType<JsonObject>())
                        {
                            if (ackItem["observedAfterImport"]?.GetValue<bool>() != true) continue;
                            var ack = ackItem["payload"]!.AsObject(); var id = ack["id"]?.GetValue<int>() ?? 0;
                            if (!saveRequests.TryGetValue(id, out var sent)) continue;
                            // A startup save cannot satisfy the import's durable acknowledgement.
                            var sentNotes = Notes(JsonNode.Parse(sent.Text)!["notizen"]);
                            if (sentNotes.Count != 2) continue;
                            CheckNotes(request, sentNotes);
                            Require(ack["ok"]?.GetValue<bool>() == true && ack["committed"]?.GetValue<bool>() == true &&
                                ack["repairPending"]?.GetValue<bool>() == false, "The import was not durably acknowledged.");
                            var bytes = File.ReadAllBytes(paths.Data);
                            var dataHash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(bytes)).ToLowerInvariant();
                            Require(Text(ack, "standSha256") == sent.Hash && dataHash == sent.Hash,
                                "The native ACK, actual save request and read-back file hashes disagree.");
                            var notes = Notes(proof["notes"]); CheckNotes(request, notes);
                            Require(JsonNode.DeepEquals(notes, sentNotes) && JsonNode.DeepEquals(notes, Notes(JsonNode.Parse(bytes)!["notizen"])),
                                "UI, native request and durable note contents disagree.");
                            WriteExclusiveBytes(Path.Combine(request.CaseRoot, "import-ack-book.json"), bytes);
                            report["notes"] = notes;
                            save = new JsonObject { ["id"] = id, ["ok"] = true, ["committed"] = true,
                                ["repairPending"] = false, ["standSha256"] = Text(ack, "standSha256"),
                                ["requestSha256"] = sent.Hash, ["dataSha256"] = dataHash, ["observedAfterImport"] = true };
                            return true;
                        }
                        return false;
                    }, lifetime.Token);
                    Require(commands == 1 && save is not null, "The single native import/save chain is incomplete.");
                    report["save"] = save;
                }
                else
                {
                    var notes = Notes(initial["notes"]); CheckNotes(request, notes);
                    Require(JsonNode.DeepEquals(notes, imported!["notes"]), "Reopened notes or IDs differ from the closed import phase.");
                    Require(commands == 0 && initial["proof"]!["imports"]!.AsArray().Count == 0,
                        "Reopen must read the saved book without importing again.");
                    report["notes"] = notes;
                }
                Require(bridgeError is null, bridgeError ?? "");
                report["normalCloseRequested"] = true;
                form.Close(); // Product OnFormClosing -> App.vorBeenden -> beenden_bereit.
            }
            catch (Exception error)
            {
                failure = error is OperationCanceledException ? new TimeoutException("The native package-check phase timed out.") : error;
                CancelOwnDialogs(form.IsHandleCreated ? form.Handle : nint.Zero);
                form.Dispose(); Application.ExitThread(); // Failure cleanup only, never acceptance.
            }
        };
        using var cancel = lifetime.Token.Register(() =>
        {
            if (!form.IsDisposed && form.IsHandleCreated)
                try { form.BeginInvoke(() => {
                    failure ??= new TimeoutException("The application did not complete normal shutdown in time.");
                    CancelOwnDialogs(form.Handle); form.Dispose(); Application.ExitThread();
                }); } catch (InvalidOperationException) { }
        });
        Application.Run(form);
        if (failure is not null) throw failure;
        Require(bridgeError is null, bridgeError ?? "");
        Require(Equals(autostartBefore, TraySettingsService.CaptureAutostart()), "The isolated package check changed the user's autostart entry.");
    }

    private static Task<JsonObject> SnapshotAsync(CoreWebView2 web, CancellationToken token) => EvaluateAsync(web,
        "({proof: window.__noteImportPackage917, notes: OrganizerTest.daten().notizen})", token);
    private static async Task<JsonObject> EvaluateAsync(CoreWebView2 web, string expression, CancellationToken token)
    {
        var value = await web.ExecuteScriptAsync("(() => { try { return {value:(" + expression + ")}; } catch(error) { return {error:String(error.message || error)}; } })()").WaitAsync(token);
        var result = JsonNode.Parse(value)?.AsObject() ?? throw new InvalidDataException("The installed UI returned no observation.");
        Require(!result.ContainsKey("error"), Text(result, "error"));
        return result["value"]?.AsObject() ?? throw new InvalidDataException("The installed UI observation is unavailable.");
    }
    private static async Task UntilAsync(Func<Task<bool>> condition, CancellationToken token)
    {
        while (!await condition().WaitAsync(token)) await Task.Delay(50, token);
    }
}
