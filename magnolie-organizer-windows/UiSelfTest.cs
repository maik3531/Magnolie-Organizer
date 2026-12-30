using System.Reflection;
using System.Text.Json;

namespace MagnolieOrganizer.Windows;

internal static partial class UiSelfTest
{
    internal static int Run(bool contacts = false, bool notes = false)
    {
        if (!OperatingSystem.IsWindows()) return 0;
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-ui-self-test-{Guid.NewGuid():N}");
        Exception? failure = null;
        try
        {
            var autostartBefore = contacts ? TraySettingsService.CaptureAutostart() : null;
            var paths = new WindowsPaths(root);
            paths.EnsureDirectories();
            Test(ProtectedAssetReader.Read(Path.Combine(AppContext.BaseDirectory, "web", "kaffee-qr.mga"), 1, 1).Length > 0,
                "Der geschützte QR-Code der Organizeroberfläche konnte nicht direkt entschlüsselt werden.");
            Test(ProtectedAssetReader.Read(Path.Combine(AppContext.BaseDirectory, "handbuch", "kaffee-qr.mga"), 1, 1).Length > 0,
                "Der geschützte QR-Code des Handbuchs konnte nicht direkt entschlüsselt werden.");
            Test(ProtectedAssetReader.Read(Path.Combine(AppContext.BaseDirectory, "handbuch", "maik-walter.mga"), 2, 2).Length > 0,
                "Das geschützte Porträt des Handbuchs konnte nicht direkt entschlüsselt werden.");
            new TraySettingsService(paths.TraySettings).Save(new TraySettings(true, true, true, true, false, false, "centered"));

            ApplicationConfiguration.Initialize();
            using var form = new MainForm(true, paths: paths, notifications:
                new WindowsCallNotifications(_ => Task.FromResult(false), isolationId: Guid.NewGuid(), listen: false));
            Test(form.ClientSize.Width >= 1200 && form.ClientSize.Height >= 700,
                $"Unerwartete normale Startgröße: {form.ClientSize.Width}x{form.ClientSize.Height}.");
            var originalHandle = nint.Zero;
            var iteration = 0;
            var readinessAttempts = 0;
            var restore = typeof(MainForm).GetMethod("RestoreFromTray", BindingFlags.Instance | BindingFlags.NonPublic)!;
            var hide = typeof(MainForm).GetMethod("HideToTray", BindingFlags.Instance | BindingFlags.NonPublic)!;
            var timer = new System.Windows.Forms.Timer { Interval = 100 };
            timer.Tick += async (_, _) =>
            {
                try
                {
                    if (!form.IsHandleCreated) return;
                    var webView = (Microsoft.Web.WebView2.WinForms.WebView2)typeof(MainForm)
                        .GetField("webView", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(form)!;
                    if (webView.CoreWebView2 is null || webView.Source?.Host != "app.magnolie.invalid")
                    {
                        Test(readinessAttempts++ < 300, "WebView2 lud die Organizeroberfläche nicht rechtzeitig.");
                        return;
                    }
                    originalHandle = originalHandle == nint.Zero ? form.Handle : originalHandle;
                    Test(originalHandle == form.Handle, "Das MainForm-HWND änderte sich beim Hide/Restore.");
                    Test(form.ShowInTaskbar, "Hide/Restore entfernte MainForm aus der Taskleiste.");
                    if (iteration++ < 12)
                    {
                        hide.Invoke(form, null);
                        restore.Invoke(form, null);
                        return;
                    }
                    timer.Stop();

                    if (notes)
                    {
                        await TestNotesRoundTripAsync(form, webView.CoreWebView2
                            ?? throw new InvalidOperationException("WebView2 war für den Notiztest nicht bereit."), paths);
                        form.Dispose();
                        Application.ExitThread();
                        return;
                    }
                    if (contacts)
                    {
                        await TestContactImportAsync(webView.CoreWebView2
                            ?? throw new InvalidOperationException("WebView2 war für den Kontakttest nicht bereit."), paths);
                        form.Dispose();
                        Application.ExitThread();
                        return;
                    }

                    var coreWebView = webView.CoreWebView2
                        ?? throw new InvalidOperationException("WebView2 war für den Schriftentest nicht bereit.");
                    var fontDiagnosticResult = await coreWebView.ExecuteScriptAsync("""
                        (() => JSON.stringify({
                          checked: document.fonts.check('15px "DejaVu Sans"', '17.08.2026'),
                          serifChecked: document.fonts.check('15px "Noto Serif"', 'Vitalwerte'),
                          status: document.fonts.status,
                          href: location.href,
                          fonts: [...document.fonts].map(face => ({
                            family: face.family,
                            weight: face.weight,
                            status: face.status
                          }))
                        }))()
                        """);
                    var fontDiagnostic = fontDiagnosticResult.StartsWith('"')
                        ? JsonSerializer.Deserialize<string>(fontDiagnosticResult) ?? "{}"
                        : fontDiagnosticResult;
                    using var fontDocument = JsonDocument.Parse(fontDiagnostic);
                    var fontRoot = fontDocument.RootElement;
                    var fontChecked = fontRoot.TryGetProperty("checked", out var checkedProperty) &&
                        checkedProperty.GetBoolean();
                    var fontLoaded = fontRoot.GetProperty("fonts").EnumerateArray().Any(face =>
                        face.GetProperty("family").GetString() == "DejaVu Sans" &&
                        face.GetProperty("status").GetString() == "loaded");
                    var serifChecked = fontRoot.TryGetProperty("serifChecked", out var serifCheckedProperty) &&
                        serifCheckedProperty.GetBoolean();
                    var serifLoaded = fontRoot.GetProperty("fonts").EnumerateArray().Any(face =>
                        face.GetProperty("family").GetString() == "Noto Serif" &&
                        face.GetProperty("status").GetString() == "loaded");
                    Test(fontChecked && fontLoaded && serifChecked && serifLoaded,
                        "Die eingebettete DejaVu-Sans-Schrift wurde nicht geladen: " + fontDiagnostic);
                    await TestTrayLayoutAsync(coreWebView);
                    await TestImageAsync(coreWebView, ".kaffee-qr", 266, 266,
                        "QR-Code unter Einstellungen > Über", "https://appassets.magnolie.invalid/kaffee-qr.png", """
                        const settings = document.querySelector('#einstellungen-schleier');
                        const settingsButton = document.querySelector('#knopf-einstellungen');
                        if (settings?.classList.contains('verborgen')) settingsButton?.click();
                        const about = document.querySelector('#einst-tab-ueber');
                        if (!document.querySelector('.kaffee-qr')) about?.click();
                        preparation = { readyState: document.readyState,
                          appAvailable: !!window.App, settingsButton: !!settingsButton,
                          settingsVisible: !!settings && !settings.classList.contains('verborgen'),
                          aboutTab: !!about };
                        """);
                    Console.WriteLine("WINDOWS-ORGANIZER-SETTINGS-ABOUT-QR-OK");
                    await TestQrDialogAsync(coreWebView, ".kaffee-qr");
                    await coreWebView.ExecuteScriptAsync("document.querySelector('#einstellungen-zu')?.click();");
                    await coreWebView.ExecuteScriptAsync("window.OrganizerTest.wechsel('gesundheit')");
                    await Task.Delay(300);
                    var layoutDiagnosticResult = await coreWebView.ExecuteScriptAsync("""
                        (() => {
                          const date = document.querySelector('.vitalwert-tabelle .datumsfeld');
                          const time = document.querySelector('.vitalwert-tabelle .gesundheit-zeit');
                          if (!date || !time) return JSON.stringify({ error: 'Gesundheitsfelder fehlen.' });
                          const style = getComputedStyle(date);
                          const timeStyle = getComputedStyle(time);
                          const pageWidth = date.closest('.seiten-inhalt').clientWidth;
                          return JSON.stringify({
                            dateFontSize: style.fontSize,
                            dateFontSizeCorrect: style.fontSize === (pageWidth <= 568 ? '12px' : '15px'),
                            dateFontFamily: style.fontFamily,
                            datePaddingLeft: style.paddingLeft,
                            datePaddingRight: style.paddingRight,
                            dateHasList: date.hasAttribute('list'),
                            dateOptions: document.querySelectorAll('#gesundheit-datum-vorschlaege option').length,
                            timeType: time.type,
                            timeChildInputs: time.querySelectorAll('input').length,
                            timeFontFamily: timeStyle.fontFamily,
                            timeAppearance: timeStyle.appearance
                          });
                        })()
                        """);
                    var layoutDiagnostic = layoutDiagnosticResult.StartsWith('"')
                        ? JsonSerializer.Deserialize<string>(layoutDiagnosticResult) ?? "{}"
                        : layoutDiagnosticResult;
                    using var layoutDocument = JsonDocument.Parse(layoutDiagnostic);
                    var layoutRoot = layoutDocument.RootElement;
                    Test(layoutRoot.TryGetProperty("dateFontSizeCorrect", out var dateFontSizeCorrect) &&
                         dateFontSizeCorrect.GetBoolean() &&
                         layoutRoot.TryGetProperty("dateFontFamily", out var dateFontFamily) &&
                         dateFontFamily.GetString()!.Contains("DejaVu Sans", StringComparison.Ordinal) &&
                         layoutRoot.TryGetProperty("datePaddingLeft", out var datePaddingLeft) &&
                         datePaddingLeft.GetString() == "0px" &&
                         layoutRoot.TryGetProperty("datePaddingRight", out var datePaddingRight) &&
                         datePaddingRight.GetString() == "0px" &&
                         layoutRoot.TryGetProperty("dateHasList", out var dateHasList) &&
                         dateHasList.GetBoolean() &&
                         layoutRoot.TryGetProperty("dateOptions", out var dateOptions) &&
                         dateOptions.GetInt32() == 3 &&
                         layoutRoot.TryGetProperty("timeType", out var timeType) && timeType.GetString() == "text" &&
                         layoutRoot.TryGetProperty("timeChildInputs", out var timeChildInputs) &&
                         timeChildInputs.GetInt32() == 0 &&
                         layoutRoot.TryGetProperty("timeFontFamily", out var timeFontFamily) &&
                         timeFontFamily.GetString() == dateFontFamily.GetString(),
                        "Datum oder Zeit verwenden nicht unverändert die Linux-Schrift und Terminsteuerung: " + layoutDiagnostic);
                    NativeMethods.ApplySystemTitleBarTheme(form.Handle);
                    var tray = (NotifyIcon)typeof(MainForm).GetField("trayIcon", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(form)!;
                    var trayMenu = tray.ContextMenuStrip!;
                    Test(trayMenu.Items.OfType<ToolStripMenuItem>().Any(item => item.Text == "Telefone"),
                        "Das dynamische Telefone-Untermenü fehlt.");
                    var traySettings = trayMenu.Items.OfType<ToolStripMenuItem>()
                        .Single(item => item.Text == "Einstellungen");
                    Test(trayMenu.Items[0].Text == "Öffnen" && trayMenu.Items[1] == traySettings,
                        "Öffnen und Einstellungen stehen nicht am Anfang des Tray-Menüs.");
                    Test(await coreWebView.ExecuteScriptAsync("""
                        (() => {
                          const settings = document.querySelector('#einstellungen-schleier');
                          if (settings.classList.contains('verborgen')) document.querySelector('#knopf-einstellungen').click();
                          const about = document.querySelector('#einst-tab-ueber');
                          about.click();
                          return !settings.classList.contains('verborgen') &&
                            document.querySelector('#einst-tab-ueber')?.getAttribute('aria-selected') === 'true' &&
                            document.querySelector('#einst-tab-allgemein').getAttribute('aria-selected') !== 'true';
                        })()
                        """) == "true", "Vor dem Tray-Klick war der Reiter Über nicht ausgewählt.");
                    form.Hide();
                    Test(!form.Visible, "Das Fenster war vor dem Tray-Klick nicht verborgen.");
                    traySettings.PerformClick();
                    Test(form.Visible, "Die Tray-Einstellungen haben das Fenster nicht wieder angezeigt.");
                    var traySettingsVisible = false;
                    for (var attempt = 0; attempt < 30 && !traySettingsVisible; attempt++)
                    {
                        traySettingsVisible = await coreWebView.ExecuteScriptAsync("""
                            !document.querySelector('#einstellungen-schleier').classList.contains('verborgen') &&
                            document.querySelector('#einst-tab-allgemein')?.getAttribute('aria-selected') === 'true'
                            """) == "true";
                        if (!traySettingsVisible) await Task.Delay(100);
                    }
                    Test(traySettingsVisible, "Die Tray-Einstellungen haben den Reiter Allgemein nicht geöffnet.");
                    Console.WriteLine("WINDOWS-TRAY-ORDER-HIDDEN-ABOUT-TO-GENERAL-OK");
                    await coreWebView.ExecuteScriptAsync("document.querySelector('#einstellungen-zu')?.click();");
                    tray.Visible = false;
                    form.ShowReminder("UI-Selbsttest", "Native Benachrichtigungsprobe bei verborgenem Tray-Symbol.",
                        "notification", "system");
                    Test(tray.BalloonTipTitle == "UI-Selbsttest", "Die native NotifyIcon-Benachrichtigung wurde nicht vorbereitet.");
                    Test(form.OwnedForms.Length == 0, "ShowReminder/Benachrichtigung erzeugte eine eigene Popup-Form.");
                    var manualPath = Path.Combine(AppContext.BaseDirectory, "handbuch", "index.html");
                    Test(await form.OpenHandbookAsync(manualPath), "Das eigene Handbuchfenster konnte nicht geöffnet werden.");
                    Test(form.OwnedForms.Count(owned => owned is HandbookForm) == 1,
                        "Das Handbuch wurde nicht in genau einem eigenen Fenster geöffnet.");
                    var handbook = (HandbookForm)form.OwnedForms.Single(owned => owned is HandbookForm);
                    var handbookWebView = (Microsoft.Web.WebView2.WinForms.WebView2)typeof(HandbookForm)
                        .GetField("webView", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(handbook)!;
                    var handbookCore = handbookWebView.CoreWebView2
                        ?? throw new InvalidOperationException("Die Handbuch-WebView2 war nicht bereit.");
                    await handbookCore.ExecuteScriptAsync(
                        "Handbuch.oeffneBuch(); Handbuch.blaettereZuId('support-with-a-coffee');");
                    await TestImageAsync(handbookCore, "#seiten .kaffee-qr", 266, 266,
                        "QR-Code im Handbuch", "https://handbuchassets.magnolie.invalid/kaffee-qr.png");
                    Console.WriteLine("WINDOWS-HANDBOOK-QR-OK");
                    await TestQrDialogAsync(handbookCore, "#seiten .kaffee-qr");
                    await handbookCore.ExecuteScriptAsync("Handbuch.blaettereZuId('about-maik-walter');");
                    await TestImageAsync(handbookCore, "#seiten .autorenfoto", 1080, 1074,
                        "Porträt im Handbuch", "https://handbuchassets.magnolie.invalid/maik-walter.jpg");
                    Console.WriteLine("WINDOWS-HANDBOOK-PORTRAIT-OK");
                    Test(await form.OpenHandbookAsync(manualPath) && form.OwnedForms.Count(owned => owned is HandbookForm) == 1,
                        "Erneutes Öffnen erzeugte ein zweites Handbuchfenster.");
                    await TestHandbookStoreAsync(handbookCore);
                    await TestAnniversaryReminderAsync(form);
                    form.ShowReminder("UI-Erinnerungsfenster-Lebenszyklus", "Synthetische Benachrichtigung ohne Ton.",
                        "notification", "magnolie");
                    var reminders = Application.OpenForms.Cast<Form>()
                        .Where(window => window.Text == "UI-Erinnerungsfenster-Lebenszyklus").ToArray();
                    Test(reminders.Length == 1 && !reminders[0].IsDisposed,
                        "Das Magnolie-Erinnerungsfenster wurde nicht angelegt.");
                    form.Dispose();
                    Application.DoEvents();
                    Test(reminders.All(window => window.IsDisposed),
                        "Ein Erinnerungsfenster überlebte das Ende seines Hauptfensters.");
                    Console.WriteLine("WINDOWS-REMINDER-LIFETIME-OK");
                    Application.ExitThread();
                }
                catch (Exception error)
                {
                    failure = error;
                    timer.Stop();
                    form.Dispose();
                    Application.ExitThread();
                }
            };
            if (form.IsHandleCreated) timer.Start();
            else form.HandleCreated += (_, _) => timer.Start();
            Application.Run(form);
            if (failure is not null) throw failure;
            Test(iteration > 12, "Der Start-hidden/WebView-Lifecycle erreichte den Hide/Restore-Test nicht.");
            if (notes)
            {
                Console.WriteLine("WINDOWS-NOTES-UI-NATIVE-ROUNDTRIP-OK");
                return 0;
            }
            if (contacts)
            {
                Test(Equals(autostartBefore, TraySettingsService.CaptureAutostart()),
                    "Das private Kontaktprofil änderte den Benutzerautostart.");
                Console.WriteLine("WINDOWS-CONTACT-USER-AUTOSTART-UNCHANGED");
                return 0;
            }
            Console.WriteLine("WINDOWS-BUNDLED-FONT-OK");
            Console.WriteLine("WINDOWS-HEALTH-LAYOUT-OK");
            Console.WriteLine("REMINDER-NATIVE-WINDOWS-OK");
            return 0;
        }
        catch (Exception error)
        {
            var log = Path.Combine(root, "Logs", "webview.log");
            if (File.Exists(log)) Console.Error.WriteLine(File.ReadAllText(log));
            Console.Error.WriteLine("Windows-UI-Selbsttest fehlgeschlagen: " + error);
            return 1;
        }
        finally
        {
            try { if (Directory.Exists(root)) Directory.Delete(root, true); } catch (Exception) { }
        }
    }

    private static async Task TestAnniversaryReminderAsync(MainForm form)
    {
        static IEnumerable<Control> Descendants(Control root) => root.Controls.Cast<Control>()
            .SelectMany(child => new[] { child }.Concat(Descendants(child)));
        const string title = "UI-Geburtstag-71";
        form.ShowScheduledReminder(new ReminderNotice(title, "Testperson hat heute Geburtstag.", "notification", "system", true));
        var paper = Application.OpenForms.Cast<Form>().Single(window => window.Text == title);
        var text = Descendants(paper).OfType<ReminderTextPanel>().Single();
        var indicator = text.Controls.OfType<Panel>().Single();
        Test(!indicator.Visible, "Kurzer Geburtstagstext zeigt eine Scrollleiste.");
        Test(text.AccessibleDescription == "Testperson hat heute Geburtstag.", "Erinnerungstext ist nicht zugänglich.");
        text.Text = string.Join("\n", Enumerable.Range(1, 80).Select(n => $"Lange Testzeile {n}: vollständig erreichbarer Erinnerungstext."));
        var cursor = Cursor.Position;
        try
        {
            Cursor.Position = text.PointToScreen(new Point(Math.Max(1, text.Width / 2), Math.Max(1, text.Height / 2)));
            typeof(Control).GetMethod("OnMouseEnter", BindingFlags.Instance | BindingFlags.NonPublic)!
                .Invoke(text, [EventArgs.Empty]);
            Test(indicator.Visible && indicator.Width <= Math.Max(3, text.DeviceDpi * 3 / 96),
                $"Langer Text zeigt bei Hover keine schmale Scrollanzeige: viewport={text.ClientSize}, body={text.Controls.OfType<Label>().Single().Size}, " +
                $"cursor={text.PointToClient(Cursor.Position)}, visible={indicator.Visible}, width={indicator.Width}, dpi={text.DeviceDpi}.");
            typeof(ReminderTextPanel).GetMethod("OnMouseWheel", BindingFlags.Instance | BindingFlags.NonPublic)!
                .Invoke(text, [new HandledMouseEventArgs(MouseButtons.None, 0, 10, 10, -120)]);
            Test(text.Controls.OfType<Label>().Single().Top < 0, "Mausrad erreicht lange Erinnerung nicht.");
            typeof(ReminderTextPanel).GetMethod("OnKeyDown", BindingFlags.Instance | BindingFlags.NonPublic)!
                .Invoke(text, [new KeyEventArgs(Keys.End)]);
            Test(text.Controls.OfType<Label>().Single().Bottom <= text.ClientSize.Height,
                "Tastatur erreicht das Ende der Erinnerung nicht.");
            form.Activate(); Cursor.Position = form.PointToScreen(new Point(10, 10)); Application.DoEvents();
            typeof(Control).GetMethod("OnMouseLeave", BindingFlags.Instance | BindingFlags.NonPublic)!
                .Invoke(text, [EventArgs.Empty]);
            Test(!indicator.Visible, "Scrollanzeige bleibt ohne Hover sichtbar.");
            text.Text = "Testperson hat heute Geburtstag.";
            await Task.Delay(TimeSpan.FromSeconds(47));
            Test(!paper.IsDisposed && paper.Visible, "Jahrestag verschwand ohne aktives Schließen.");
            Descendants(paper).OfType<Button>().Single().PerformClick();
            Test(paper.IsDisposed, "Schließen beendet die Jahrestagserinnerung nicht.");
            Console.WriteLine("WINDOWS-ANNIVERSARY-DISMISSAL-SCROLL-OK");
        }
        finally { Cursor.Position = cursor; if (!paper.IsDisposed) paper.Dispose(); }
    }

    private static void Test(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private static async Task TestHandbookStoreAsync(Microsoft.Web.WebView2.Core.CoreWebView2 core)
    {
        var version = typeof(UiSelfTest).Assembly.GetName().Version?.ToString(3)
            ?? throw new InvalidOperationException("Die Organizer-Version fehlt.");
        using var manual = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory, "handbuch", "version.json")));
        Test(manual.RootElement.GetProperty("version").GetString() == version,
            "Die Handbuchversion passt nicht zum Organizer " + version + ".");
        var result = await core.ExecuteScriptAsync($$"""
            (() => {
              const pages = Handbuch.anzeige();
              const install = 'installing-the-organizer', updates = 'version-and-updates';
              const target = pages.findIndex(page => page.id === updates);
              const url = 'https://apps.microsoft.com/detail/9PGN3T53HJD3';
              const single = document.querySelector('#buch').classList.contains('einzelseite');
              const side = i => !single && i % 2 ? 'links' : 'rechts';
              let store = false, linked = false;
              function read(id) {
                const text = [];
                pages.forEach((page, i) => {
                  if ((page.quellId || page.id) !== id) return;
                  Handbuch.blaettereZu(i);
                  const body = document.querySelector('#seiten #inhalt-' + side(i));
                  if (!body.getClientRects().length) return;
                  text.push(body.innerText);
                  if (id !== install) return;
                  const link = body.querySelector(`a[href="${url}"]`);
                  if (link?.getClientRects().length && link.innerText.trim() === url) store = true;
                  const ref = body.querySelector(`b[data-page="${updates}"]`);
                  if (!ref?.getClientRects().length || !ref.innerText.trim() || ref.closest('a')) return;
                  const before = Handbuch.bogen();
                  ref.click();
                  linked = Handbuch.bogen() !== before && Handbuch.bogen() === Math.ceil(target / 2) &&
                    document.querySelector('#kopf-' + side(target) + ' h2')?.textContent === pages[target].titel;
                });
                return text.join(' ').replace(/\s+/g, ' ');
              }
              const setup = read(install);
              const installers = setup.match(/\bMagnolie-Organizer-Windows-[\d.]+-Setup-x64\.exe\b/g) || [];
              if (!store || installers.length !== 1 || installers[0] !== 'Magnolie-Organizer-Windows-{{version}}-Setup-x64.exe' ||
                  !setup.includes('Portable ZIP-Datei')) return 'Store-Link, Setup oder ZIP';
              if (!setup.includes('Store-Installationen erhalten Updates für Organizer und das mitgelieferte Handbuch über den Microsoft Store.'))
                return 'Installationshinweis';
              if (!linked) return 'Verweis auf Aktualisierungen';
              return read(updates).includes('Der Microsoft Store aktualisiert Organizer und mitgeliefertes Handbuch gemeinsam.');
            })()
            """);
        Test(result == "true", "Handbuch: Store-Aktualisierung fehlt oder ist nicht erreichbar: " + result);
        Console.WriteLine("WINDOWS-HANDBOOK-STORE-SETUP-ZIP-UPDATE-LINK-OK");
    }

    private static async Task TestTrayLayoutAsync(Microsoft.Web.WebView2.Core.CoreWebView2 core)
    {
        var result = await core.ExecuteScriptAsync("""
            (() => {
              if (document.querySelector('#einstellungen-schleier')?.classList.contains('verborgen'))
                document.querySelector('#knopf-einstellungen')?.click();
              document.querySelector('#einst-tab-allgemein')?.click();
              const group = document.querySelector('#allgemein-gruppe-tray'); group.open = true;
              const row = group.querySelector('.allgemein-tray-hauptzeile');
              const [first,second] = [...row.querySelectorAll('label')].map(label => label.getBoundingClientRect());
              const sameRow = Math.abs(first.top-second.top)<2;
              return {sameRow,gap:sameRow?second.left-first.right:second.top-first.bottom,
                option:!!document.querySelector('#allgemein-tray-telefon-verbinden')};
            })()
            """);
        using var document = JsonDocument.Parse(result);
        var value = document.RootElement;
        Test(value.GetProperty("option").GetBoolean() && value.GetProperty("gap").GetDouble() >=
            (value.GetProperty("sameRow").GetBoolean() ? 8 : 6), "Tray-Checkboxabstand oder Telefonoption fehlen im nativen Fenster.");
        Console.WriteLine("WINDOWS-TRAY-PHONE-PREFERENCE-LAYOUT-OK");
    }

    private static async Task TestQrDialogAsync(Microsoft.Web.WebView2.Core.CoreWebView2 core, string selector)
    {
        // Digest of the independently decoded reviewed asset; never log its text.
        const string expectedDigest = "86dc6bf612f4f32f168fac72a5272f56fd8d03f5a692488bb1795e722434bf82";
        foreach (var keyboard in new[] { false, true })
        {
            await core.ExecuteScriptAsync($$"""
                (() => {
                  window.__qrDialogProof = null;
                  const image = document.querySelector({{JsonSerializer.Serialize(selector)}});
                  image.focus();
                  if ({{(keyboard ? "true" : "false")}}) image.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter',bubbles:true}));
                  else image.click();
                  (async () => {
                    const deadline = Date.now() + 10000;
                    while (!document.querySelector('.magnolie-qr-text') && Date.now() < deadline)
                      await new Promise(resolve => setTimeout(resolve, 25));
                    const dialog = document.querySelector('.magnolie-qr-dialog');
                    const text = dialog.querySelector('pre').textContent;
                    const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
                    const digest = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2,'0')).join('');
                    const textOnly = !dialog.querySelector('.magnolie-qr-open');
                    dialog.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape',bubbles:true}));
                    window.__qrDialogProof = {digest,textOnly,closed:!document.querySelector('.magnolie-qr-dialog'),focus:document.activeElement===image};
                  })().catch(() => {window.__qrDialogProof = {failed:true};});
                })()
                """);
            var passed = false;
            for (var attempt = 0; attempt < 120; attempt++)
            {
                await Task.Delay(100);
                var result = await core.ExecuteScriptAsync("window.__qrDialogProof");
                if (result == "null") continue;
                using var document = JsonDocument.Parse(result);
                var proof = document.RootElement;
                passed = proof.TryGetProperty("digest", out var digest) && digest.GetString() == expectedDigest &&
                    proof.GetProperty("textOnly").GetBoolean() && proof.GetProperty("closed").GetBoolean() &&
                    proof.GetProperty("focus").GetBoolean();
                break;
            }
            Test(passed, "Der tatsächliche QR-Dialog konnte das Originalbild nicht korrekt lesen/schließen (Inhalt ausgelassen).");
        }
        Console.WriteLine("WINDOWS-QR-DIALOG-CANVAS-KEYBOARD-OK");
    }

    private static async Task TestImageAsync(Microsoft.Web.WebView2.Core.CoreWebView2 core,
        string selector, int expectedWidth, int expectedHeight, string label, string expectedSource,
        string? prepareScript = null)
    {
        var diagnostic = "{}";
        var elapsed = System.Diagnostics.Stopwatch.StartNew();
        while (elapsed.Elapsed < TimeSpan.FromSeconds(20))
        {
            var result = await core.ExecuteScriptAsync($$"""
                (() => {
                  try {
                    let preparation = null;
                    {{prepareScript ?? ""}}
                    const image = document.querySelector({{JsonSerializer.Serialize(selector)}});
                    const csp = document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.content || '';
                    if (!image) return JSON.stringify({ error: 'Bildelement fehlt.', preparation, href: location.href, csp });
                    image.scrollIntoView({ block: 'center', inline: 'nearest' });
                    const rect = image.getBoundingClientRect();
                    const visible = image.isConnected && rect.width > 0 && rect.height > 0 &&
                      image.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) &&
                      document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === image;
                    return JSON.stringify({ complete: image.complete, width: image.naturalWidth,
                      height: image.naturalHeight, source: image.currentSrc, visible,
                      box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                      preparation, href: location.href, csp });
                  } catch (error) { return JSON.stringify({ error: String(error) }); }
                })()
                """).WaitAsync(TimeSpan.FromSeconds(20) - elapsed.Elapsed);
            diagnostic = result.StartsWith('"')
                ? JsonSerializer.Deserialize<string>(result) ?? "{}"
                : result;
            using var document = JsonDocument.Parse(diagnostic);
            var root = document.RootElement;
            if (!root.TryGetProperty("error", out _) &&
                root.TryGetProperty("complete", out var complete) && complete.GetBoolean() &&
                root.TryGetProperty("width", out var width) && width.GetInt32() == expectedWidth &&
                root.TryGetProperty("height", out var height) && height.GetInt32() == expectedHeight &&
                root.TryGetProperty("source", out var source) && source.GetString() == expectedSource &&
                root.TryGetProperty("visible", out var visible) && visible.GetBoolean())
            {
                Console.WriteLine($"WINDOWS-ASSET-DISPLAY {diagnostic}");
                return;
            }
            await Task.Delay(100);
        }
        Test(false, $"{label} wurde nicht vollständig entschlüsselt und dargestellt: {diagnostic}");
    }
}
