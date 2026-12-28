using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class BridgeDispatcher
{
    private readonly object personalSyncGate = new();
    private readonly Dictionary<string, JsonObject> personalSyncRequests = new(StringComparer.Ordinal);
    private readonly Dictionary<string, (string PeerId, TaskCompletionSource<bool> Completion)> personalSyncWebCommits = new(StringComparer.Ordinal);

    private GraphConfiguration GraphConfig => new(Path.Combine(paths.Root, "graph-config.json"), Path.Combine(AppContext.BaseDirectory, "build-config.json"));
    private GraphTokenStore GraphTokens => new(Path.Combine(paths.Root, "graph-token.dat"), new DpapiCurrentUserProtector());
    private NextcloudMailboxSettingsStore NextcloudSettings => new(paths.BaumMailboxSettings, paths.BaumMailboxPassword);
    private ManagedAccountOperations? managedAccountOperations;
    private ManagedAccountOperations ManagedAccounts
    {
        get
        {
            if (!paths.IsDefaultUserProfile) throw new InvalidOperationException("shared_accounts_require_default_profile");
            lock (serviceGate) return managedAccountOperations ??= new(() =>
                { lock (serviceGate) return currentPlainTextAvailable && !restoreInProgress && activeSync is null && (string.IsNullOrEmpty(currentEnvelope) || encryption.Session is not null); });
        }
    }

    private static string AccountDiagnostic(Exception error) => error switch
    {
        AccountRuntimeUpdatingException => "runtime_updating",
        OperationCanceledException => "cancelled_or_timed_out",
        TimeoutException => "timeout",
        InvalidDataException or JsonException => "invalid_account_data",
        UnauthorizedAccessException => "access_denied",
        IOException => "account_io_failed",
        _ => "account_operation_failed"
    };

    private async Task SignInInternetAccountAsync(JsonElement message)
    {
        object reply;
        try
        {
            using var timeout = NetworkDeadline(TimeSpan.FromSeconds(60));
            var receipt = await ManagedAccounts.ExecuteAsync("sign_in", Text(message, "anbieter"), "", Text(message, "email").Trim(), "", null, timeout.Token, forDisplay: true);
            if (receipt.State.Display["microsoft"]?["login"]?["cancelled"]?.GetValue<bool>() == true)
                reply = new { ok = true, cancelled = true };
            else
                reply = new { ok = true };
        }
        catch (AccountRuntimeUpdatingException)
        { reply = new { ok = false, runtime_updating = true }; }
        catch (Exception error)
        {
            await ReportErrorAsync("internet_konto_anmelden", AccountDiagnostic(error));
            reply = new { ok = false, fehler = T("Account sign-in could not be started. Please try again.") };
        }
        // Delivery is uncertain on failure. Never retry or pass raw errors to HandleCoreAsync.
        try { await form.SendAsync("App.internetKontoAnmeldung", reply); }
        catch (Exception) { await ReportErrorAsync("internet_konto_anmelden", "account_reply_failed"); }
    }

    // Published before queueing. A superseded read must not consume a later login event.
    private volatile string currentAccountStatusId = "";

    private Task SendAccountStatusAsync(bool initial, string requestId, object status) =>
        requestId.Length != 0
            ? form.SendAsync("App.internetKontenFolgestatus", new { requestId, status })
            : form.SendAsync(initial ? "App.internetKontenErststatus" : "App.internetKontenStatus", status);

    private async Task InternetAccountStatusAsync(bool initial, string requestId)
    {
        // Settings can open before sign-in but reach the account gate afterwards.
        // This snapshot must never consume the pending GUI cancellation.
        if (!paths.IsDefaultUserProfile || !ManagedInternetAccounts.Enabled)
        {
            await SendAccountStatusAsync(initial, requestId, new { bereit = false });
            return;
        }
        object status;
        try
        {
            using var timeout = NetworkDeadline(TimeSpan.FromSeconds(60));
            var receipt = await ManagedAccounts.ExecuteAsync("read", "", "", "", "", null, timeout.Token, forDisplay: !initial,
                displayCurrent: requestId.Length == 0 ? null : () => currentAccountStatusId == requestId);
            status = receipt.State.Display;
        }
        catch (AccountRuntimeUpdatingException)
        { status = new { bereit = false, runtime_updating = true }; }
        catch (Exception error)
        {
            await ReportErrorAsync("internet_konten_status", AccountDiagnostic(error));
            status = new { bereit = false, fehler = T("Unavailable") };
        }
        // A failed send may already have reached the page. Never replace a
        // delivered status with a second response for the same read.
        await SendAccountStatusAsync(initial, requestId, status);
    }

    private async Task ManageInternetAccountAsync(JsonElement message)
    {
        object reply;
        JsonObject? display = null;
        try
        {
            var provider = Text(message, "anbieter"); var action = Text(message, "aktion");
            var account = Text(message, "konto"); var name = Text(message, "name");
            if (provider is not ("google" or "microsoft") || action is not ("rename" or "remove" or "edit") ||
                string.IsNullOrWhiteSpace(account) || account.Length > 254 ||
                action == "rename" && (string.IsNullOrWhiteSpace(name) || name.Length > 254)) throw new InvalidDataException();
            using var timeout = NetworkDeadline(TimeSpan.FromSeconds(60));
            var receipt = await ManagedAccounts.ExecuteAsync(action, provider, account, "", name, null, timeout.Token, forDisplay: true);
            reply = new { ok = true };
            display = receipt.State.Display;
        }
        catch (AccountRuntimeUpdatingException)
        { reply = new { ok = false, runtime_updating = true }; }
        catch (Exception error)
        {
            await ReportErrorAsync("internet_konto_verwalten", AccountDiagnostic(error));
            reply = new { ok = false, fehler = T("Unavailable") };
        }
        try { await form.SendAsync("App.internetKontoVerwaltet", reply); }
        catch (Exception) { await ReportErrorAsync("internet_konto_verwalten", "account_reply_failed"); return; }
        if (display is null) return;
        try
        {
            await form.SendAsync("App.internetKontenStatus", display);
            await ContactSourcesAsync();
        }
        catch (Exception) { await ReportErrorAsync("internet_konto_verwalten", "account_refresh_failed"); }
    }

    private async Task ManagedAccountMcpAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        object reply;
        try
        {
            if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)) throw new InvalidOperationException("profile_locked");
            if (restoreInProgress) throw new InvalidOperationException("native_busy");
            var action = Text(message, "action");
            var revision = Text(message, "expectedRevision");
            if (action != "read" && !System.Text.RegularExpressions.Regex.IsMatch(revision, "^[a-f0-9]{64}$")) throw new InvalidOperationException("conflict");
            using var timeout = NetworkDeadline(TimeSpan.FromSeconds(20));
            var receipt = await ManagedAccounts.ExecuteAsync(action, Text(message, "provider"), Text(message, "account"), Text(message, "email").Trim(), Text(message, "name"),
                action == "read" ? null : revision, timeout.Token);
            reply = new { requestId, ok = true, action, revision = receipt.State.Revision,
                status = receipt.State.Public, accepted = receipt.Accepted, verified = receipt.Verified };
        }
        catch (Exception error)
        {
            var code = error is AccountRuntimeUpdatingException ? "native_busy" : error is OperationCanceledException cancellation ? cancellation.CancellationToken.IsCancellationRequested ? "native_timeout" : "locked_or_cancelled" :
                error is InvalidOperationException && error.Message is "conflict" or "not_found" or "profile_locked" or "native_busy" ? error.Message : "native_operation_failed";
            reply = new { requestId, ok = false, code };
        }
        try { await form.SendAsync("App.internetKontenMcp", reply); }
        catch (Exception) { await ReportErrorAsync("internet_konten_mcp", "account_reply_failed"); }
    }

    private async Task<IReadOnlyList<NextcloudDavSource>> SelectedThunderbirdSourcesAsync(string addressBook,
        IReadOnlyList<string> calendars, CancellationToken token)
    {
        var selected = calendars.Append(addressBook).Where(ThunderbirdBridge.IsSource).ToArray();
        if (selected.Length > 0 && !paths.IsDefaultUserProfile)
            throw new InvalidOperationException("shared_accounts_require_default_profile");
        var result = new List<NextcloudDavSource>();
        if (selected.Any(ThunderbirdBridge.IsManagedSource))
        {
            await ManagedInternetAccounts.EnsureStartedAsync(token);
            result.AddRange(await ThunderbirdBridge.SourcesAsync(token, managed: true));
        }
        if (selected.Any(id => !ThunderbirdBridge.IsManagedSource(id)))
            result.AddRange(await ThunderbirdBridge.SourcesAsync(token));
        return result;
    }

    private Task ContactSourcesAsync() => ContactSourcesAsync("");

    private async Task ContactSourcesAsync(string requestId)
    {
        var clientId = GraphConfig.ClientId; var signedIn = false;
        try { signedIn = GraphTokens.Exists; } catch (Exception) { }
        NextcloudDavSources dav = new([], []); var nextcloudConfigured = false; var nextcloudError = ""; var accountType = "nextcloud";
        try
        {
            var settings = NextcloudSettings; var loaded = settings.Load(); accountType = loaded?.AccountType ?? "nextcloud";
            nextcloudConfigured = loaded?.DavActive == true && settings.HasApplicationPassword;
            if (nextcloudConfigured)
            {
                using var davClient = new NextcloudDavClient(settings); using var timeout = NetworkDeadline(TimeSpan.FromSeconds(60));
                dav = await davClient.ListSourcesAsync(timeout.Token);
                nextcloudError = dav.Error;
            }
        }
        catch (Exception error) { nextcloudError = NextcloudStatusText.For(error); }
        IReadOnlyList<NextcloudDavSource> thunderbirdSources = [];
        var thunderbirdConnected = false;
        if (paths.IsDefaultUserProfile && File.Exists(ThunderbirdBridge.ManifestPath))
        {
            try
            {
                using var timeout = NetworkDeadline(TimeSpan.FromSeconds(10));
                thunderbirdSources = await ThunderbirdBridge.SourcesAsync(timeout.Token);
                thunderbirdConnected = true;
            }
            catch (Exception error) when (error is IOException or TimeoutException or OperationCanceledException)
            { /* A closed Thunderbird is unavailable, never an empty sync result. */ }
        }
        if (paths.IsDefaultUserProfile && ManagedInternetAccounts.Enabled)
        {
            try
            {
                using var timeout = NetworkDeadline(TimeSpan.FromSeconds(60));
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token);
                thunderbirdSources = thunderbirdSources.Concat(await ThunderbirdBridge.SourcesAsync(timeout.Token, managed: true)).ToArray();
            }
            catch (Exception error) { await ReportErrorAsync("internet_konten_status", AccountDiagnostic(error)); }
        }
        var addressBooks = new List<object> { new { uid = "windows-contacts", name = T("Windows Contacts folder"), art = "lokal", eingerichtet = true } };
        if (clientId.Length > 0 && signedIn) addressBooks.Add(new { uid = "microsoft-graph", name = "Outlook.com / Microsoft 365", art = "graph", eingerichtet = true });
        addressBooks.AddRange(dav.AddressBooks.Select(source => (object)new { uid = source.Uid, name = source.Name, art = accountType == "generic-dav" ? "generic-carddav" : "nextcloud-carddav", eingerichtet = true, canUpdate = source.CanUpdate }));
        addressBooks.AddRange(thunderbirdSources.Where(source => source.Kind == "addressbook")
            .Select(source => (object)new { uid = source.Uid, name = source.Name, art = "thunderbird", eingerichtet = true }));
        await form.SendAsync("App.edsStatus", new
        {
            requestId,
            verfuegbar = true, buchOk = nextcloudError.Length == 0, windows = true,
            kalender = dav.Calendars.Concat(thunderbirdSources.Where(source => source.Kind == "calendar"))
                .Select(source => new { uid = source.Uid, name = source.Name, art = ThunderbirdBridge.IsSource(source.Uid) ? "thunderbird" : accountType == "generic-dav" ? "generic-caldav" : "nextcloud-caldav", supportsVtodo = source.SupportsVTodo, readOnly = source.ReadOnly, eingerichtet = true }).ToArray(),
            adressbuecher = addressBooks.ToArray(),
            graph = new { eingerichtet = clientId.Length > 0, angemeldet = signedIn },
            thunderbird = new { verbunden = thunderbirdConnected },
            originalKontaktUpdates = new { verfuegbar = true, freigaben = originalContactSession?.GrantCount ?? 0 },
            nextcloud = new { eingerichtet = nextcloudConfigured, erreichbar = nextcloudConfigured && nextcloudError.Length == 0, kontoArt = accountType, fehler = nextcloudError }
        });
    }

    private async Task KdeMcpAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
            { await form.SendAsync("App.kdeMcpErgebnis", new { requestId, ok = false, code = "profile_locked" }); return; }
            if (restoreInProgress) { await form.SendAsync("App.kdeMcpErgebnis", new { requestId, ok = false, code = "native_busy" }); return; }
            var request = message.GetProperty("request");
            JsonObject result;
            if (Text(request, "action") == "read")
            {
                var status = kdeConnectSms.McpStatus();
                result = status is null ? new() { ["ok"] = false, ["code"] = "native_unavailable" } : new() { ["ok"] = true, ["status"] = status };
            }
            else if (Text(request, "action") == "refresh")
            {
                using var deadline = NetworkDeadline(TimeSpan.FromSeconds(20));
                result = await kdeConnectSms.McpRefreshAsync(Text(request, "expectedRevision"), deadline.Token);
            }
            else
            {
                using var deadline = NetworkDeadline(TimeSpan.FromSeconds(20));
                result = await kdeConnectSms.McpActionAsync(JsonNode.Parse(request.GetRawText())!.AsObject(), deadline.Token);
            }
            result["requestId"] = requestId;
            await form.SendAsync("App.kdeMcpErgebnis", result);
        }
        catch (Exception) { await form.SendAsync("App.kdeMcpErgebnis", new { requestId, ok = false, code = "native_operation_failed" }); }
    }

    private async Task TelefonMcpAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
            { await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "profile_locked" }); return; }
            if (restoreInProgress) { await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "native_busy" }); return; }
            var request = JsonNode.Parse(message.GetProperty("request").GetRawText())!.AsObject();
            var source = telefon;
            if (request["action"]?.GetValue<string>() == "media_status_read")
            {
                await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "source_changed" }, () =>
                {
                    if (disposed || restoreInProgress || !currentPlainTextAvailable || !ReferenceEquals(telefonInstance, source) ||
                        (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
                        return new JsonObject { ["requestId"] = requestId, ["ok"] = false, ["code"] = "source_changed" };
                    var current = source.McpMediaStatus(request); current["requestId"] = requestId; return current;
                });
                return;
            }
            JsonObject result;
            if (request["action"]?.GetValue<string>() == "read") result = new() { ["ok"] = true, ["status"] = source.McpStatus() };
            else
            {
                if (request["action"]?.GetValue<string>() == "pairing_begin" || request["action"]?.GetValue<string>() == "settings" && request["enabled"]?.GetValue<bool>() == true)
                {
                    if (request["expectedRevision"]?.GetValue<string>() != telefon.McpStatus()["revision"]!.GetValue<string>())
                    { await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "conflict" }); return; }
                    await EnsureFirewallAsync();
                }
                if (restoreInProgress || !currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
                { await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "native_busy" }); return; }
                using var deadline = NetworkDeadline(TimeSpan.FromSeconds(20));
                result = await source.ExecuteMcpAsync(request, deadline.Token, (id, fingerprint, revision) => RemoveTelefonAsync(id, fingerprint, revision));
            }
            if (result["ok"]?.GetValue<bool>() == true && result["deviceStatusToken"] is JsonValue tokenValue && tokenValue.TryGetValue<string>(out var token))
            {
                await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "source_changed" }, () =>
                {
                    if (disposed || restoreInProgress || !currentPlainTextAvailable || !ReferenceEquals(telefonInstance, source) ||
                        (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
                    {
                        source.CancelDeviceStatus(request["peerId"]?.GetValue<string>() ?? "", request["fingerprint"]?.GetValue<string>() ?? "", token);
                        return new { requestId, ok = false, code = "source_changed" };
                    }
                    var current = source.CurrentMcpDeviceStatus(token); current["requestId"] = requestId; return current;
                });
                return;
            }
            result["requestId"] = requestId;
            await form.SendAsync("App.telefonMcpErgebnis", result);
        }
        catch (Exception) { await form.SendAsync("App.telefonMcpErgebnis", new { requestId, ok = false, code = "native_operation_failed" }); }
    }

    private async Task BaumMcpAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
            { await form.SendAsync("App.baumMcpErgebnis", new { requestId, ok = false, code = "profile_locked" }); return; }
            var request = JsonNode.Parse(message.GetProperty("request").GetRawText())!.AsObject();
            if (restoreInProgress) { await form.SendAsync("App.baumMcpErgebnis", new { requestId, ok = false, code = "native_busy" }); return; }
            if (request["action"]?.GetValue<string>() == "settings" && request["enabled"]?.GetValue<bool>() == true)
                await EnsureFirewallAsync();
            if (restoreInProgress || !currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
            { await form.SendAsync("App.baumMcpErgebnis", new { requestId, ok = false, code = "native_busy" }); return; }
            using var deadline = NetworkDeadline(TimeSpan.FromSeconds(20));
            var result = await baum.ExecuteMcpAsync(request, deadline.Token);
            result["requestId"] = requestId;
            await form.SendAsync("App.baumMcpErgebnis", result);
        }
        catch (Exception) { await form.SendAsync("App.baumMcpErgebnis", new { requestId, ok = false, code = "native_operation_failed" }); }
    }

    private async Task ReportDavAccountStatusAsync(string requestId)
    {
        if (requestId.Length != 0 && (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)))
        {
            await form.SendAsync("App.baumBriefkastenStatus", new { requestId, ok = false, code = "profile_locked" });
            return;
        }
        await baum.ReportMailboxStatusAsync(requestId: requestId);
    }

    private async Task SaveDavAccountAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (requestId.Length != 0 && (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)))
        {
            await form.SendAsync("App.baumBriefkastenGespeichert", new { requestId, ok = false, code = "profile_locked", persisted = false, verified = false });
            return;
        }
        await baum.SaveMailboxAsync(Boolean(message, "davAktiv"), Boolean(message, "briefkastenAktiv"),
            Text(message, "url"), Text(message, "benutzer"), Text(message, "anwendungskennwort"),
            Boolean(message, "kennwortLoeschen"), Text(message, "kontoArt"), requestId, Text(message, "expectedRevision"));
    }

    private async Task ReportGraphAccountAsync(string requestId)
    {
        if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
        {
            await form.SendAsync("App.graphKontoStand", new { requestId, ok = false, code = "profile_locked" });
            return;
        }
        try
        {
            GraphAccountMetadata state;
            string revision;
            lock (serviceGate) { state = GraphConfig.ReadMetadata(GraphTokens, graphSignIn is not null); revision = GraphAccountRevision(); }
            await form.SendAsync("App.graphKontoStand", new { requestId, ok = true, clientId = state.ClientId,
                configured = state.Configured, tokenFilePresent = state.TokenFilePresent, signInPending = state.SignInPending, revision });
        }
        catch (Exception)
        {
            await form.SendAsync("App.graphKontoStand", new { requestId, ok = false, code = "native_operation_failed" });
        }
    }

    private async Task TestMailboxWriteAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
        {
            await form.SendAsync("App.baumMailboxSchreibpruefung", new { requestId, ok = false, code = "profile_locked" });
            return;
        }
        using var timeout = NetworkDeadline(TimeSpan.FromSeconds(20));
        await baum.TestMailboxWriteAsync(requestId, Text(message, "expectedRevision"), timeout.Token);
    }

    private async Task TestDavConnectionAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
        {
            await form.SendAsync("App.baumDavPruefung", new { requestId, ok = false, code = "profile_locked" });
            return;
        }
        try
        {
            using var timeout = NetworkDeadline(TimeSpan.FromSeconds(20));
            using var client = new NextcloudDavClient(NextcloudSettings);
            var result = await client.TestConnectionAsync(Text(message, "expectedRevision"), timeout.Token);
            await form.SendAsync("App.baumDavPruefung", new { requestId, ok = result.Ok, code = result.Code,
                revision = result.Revision, reachable = result.Reachable, partial = result.Partial,
                errorCode = result.ErrorCode, calendars = result.Calendars, addressBooks = result.AddressBooks });
        }
        catch (Exception)
        {
            await form.SendAsync("App.baumDavPruefung", new { requestId, ok = false, code = "native_operation_failed" });
        }
    }

    private async Task TestDavFileCollectionAsync(JsonElement message)
    {
        const string callback = "App.davOriginaleOrdnerPruefung";
        var requestId = Text(message, "requestId");
        bool ProfileAvailable() => !disposed && !restoreInProgress && currentPlainTextAvailable &&
            (string.IsNullOrEmpty(currentEnvelope) || encryption.Session is not null);
        if (!ProfileAvailable())
        {
            await form.SendAsync(callback, new { requestId, ok = false, code = "profile_locked" });
            return;
        }
        var remote = message.GetProperty("remote");
        if (remote.GetArrayLength() > 32 || remote.EnumerateArray().Any(item => item.ValueKind != JsonValueKind.String))
        {
            await form.SendAsync(callback, new { requestId, ok = false, code = "invalid_file_folder" });
            return;
        }
        try
        {
            using var timeout = NetworkDeadline(TimeSpan.FromSeconds(20));
            using var client = new NextcloudDavClient(NextcloudSettings);
            var components = remote.EnumerateArray().Select(item => item.GetString()!).ToArray();
            var result = await client.TestFileCollectionAsync(Text(message, "expectedRevision"), components, timeout.Token);
            if (!ProfileAvailable())
            {
                await form.SendAsync(callback, new { requestId, ok = false, code = "profile_locked" });
                return;
            }
            await form.SendAsync(callback, new { requestId, ok = result.Ok, code = result.Code, revision = result.Revision,
                verifiedCollection = result.Reachable, errorCode = result.ErrorCode });
        }
        catch (Exception)
        {
            await form.SendAsync(callback, new { requestId, ok = false, code = "native_operation_failed" });
        }
    }

    private string GraphAccountRevision() => GraphTokens.StateRevision(GraphConfig.StateMaterial, graphRevision);

    private void ChangeGraphAccount(string action, string clientId, string? expectedRevision)
    {
        lock (serviceGate)
        {
            if (expectedRevision is not null && GraphAccountRevision() != expectedRevision) throw new InvalidOperationException("conflict");
            if (action == "configure")
            {
                var previous = GraphConfig.ClientId;
                GraphConfig.SaveVerified(clientId);
                if (!Guid.TryParse(previous, out var oldId) || !Guid.TryParse(GraphConfig.ClientId, out var newId) || oldId != newId)
                {
                    graphRevision++; graphSignIn?.Cancel(); if (graphSync) activeSync?.Cancel(); GraphTokens.Delete();
                    if (GraphTokens.Exists) throw new InvalidDataException();
                }
            }
            else if (action == "sign_out")
            {
                graphRevision++; graphSignIn?.Cancel(); if (graphSync) activeSync?.Cancel(); GraphTokens.Delete();
                if (GraphTokens.Exists) throw new InvalidDataException();
            }
            else throw new InvalidDataException();
        }
    }

    private async Task ChangeGraphAccountMcpAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            GraphAccountMetadata state; string revision;
            lock (serviceGate)
            {
                if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)) throw new InvalidOperationException("profile_locked");
                if (restoreInProgress) throw new InvalidOperationException("native_busy");
                ChangeGraphAccount(Text(message, "action"), Text(message, "clientId"), Text(message, "expectedRevision"));
                state = GraphConfig.ReadMetadata(GraphTokens, graphSignIn is not null); revision = GraphAccountRevision();
            }
            await form.SendAsync("App.graphKontoGeaendert", new { requestId, ok = true, persisted = true, verified = true,
                clientId = state.ClientId, configured = state.Configured, tokenFilePresent = state.TokenFilePresent, signInPending = state.SignInPending, revision });
        }
        catch (Exception error)
        {
            var code = error is InvalidOperationException && error.Message is "conflict" or "profile_locked" or "native_busy" ? error.Message : "native_operation_failed";
            await form.SendAsync("App.graphKontoGeaendert", new { requestId, ok = false, code, persisted = false, verified = false });
        }
    }

    private async Task SaveGraphConfigurationAsync(JsonElement message)
    {
        try
        {
            ChangeGraphAccount("configure", Text(message, "clientId"), null);
            await form.SendAsync("App.graphKonfiguration", new { ok = true, fehler = "" }); _ = QueueBackground(ContactSourcesAsync);
        }
        catch (Exception error) { await form.SendAsync("App.graphKonfiguration", new { ok = false, fehler = error.Message }); }
    }

    private async Task SignInGraphAsync()
    {
        CancellationTokenSource? timeout = null;
        Task? running = null;
        try
        {
            GraphDeviceSignIn flow;
            lock (serviceGate) flow = CreateGraphSignIn(null, true, out timeout);
            running = flow.RunAsync();
            var first = await flow.Ready;
            if (first.State == "pending") await form.SendAsync("App.graphAnmeldung", new { ok = true, fertig = false,
                code = first.UserCode, url = first.VerificationUri, nachricht = "", browser = first.BrowserAccepted == true });
            await running;
            if (flow.Read().State != "succeeded") throw new InvalidOperationException(T("Sign-in failed. Check the account and authentication method required by your provider."));
            await form.SendAsync("App.graphAnmeldung", new { ok = true, fertig = true, code = "", url = "", nachricht = "Microsoft-Anmeldung abgeschlossen." });
            await ContactSourcesAsync();
        }
        catch (Exception error)
        {
            var text = error.Message == "not_configured" ? T("Save your Microsoft OAuth client ID first.") :
                error.Message is "native_busy" or "profile_locked" or "conflict"
                    ? T("Sign-in failed. Check the account and authentication method required by your provider.") : error.Message;
            await form.SendAsync("App.graphAnmeldung", new { ok = false, fertig = true, fehler = text });
        }
        finally
        {
            timeout?.Cancel();
            if (running is not null) await running;
            lock (serviceGate) { if (ReferenceEquals(graphSignIn, timeout)) graphSignIn = null; timeout?.Dispose(); }
        }
    }

    // Caller holds serviceGate. GUI and MCP share the provider flow and verified store callback.
    private GraphDeviceSignIn CreateGraphSignIn(string? expectedClientId, bool openBrowser, out CancellationTokenSource timeout)
    {
        if (graphSignIn is not null || activeSync is not null) throw new InvalidOperationException("native_busy");
        if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)) throw new InvalidOperationException("profile_locked");
        if (restoreInProgress) throw new InvalidOperationException("native_busy");
        var clientId = GraphConfig.ClientId;
        if (clientId.Length == 0) throw new InvalidOperationException("not_configured");
        var id = Guid.Parse(clientId);
        if (expectedClientId is not null && (!Guid.TryParse(expectedClientId, out var expected) || expected != id)) throw new InvalidOperationException("conflict");
        var lifetime = NetworkDeadline(TimeSpan.FromMinutes(16));
        timeout = lifetime;
        var revision = graphRevision;
        graphSignIn = lifetime;
        return new(new MicrosoftOAuthClient(http), clientId, lifetime.Token, refreshToken =>
        {
            lock (serviceGate)
            {
                lifetime.Token.ThrowIfCancellationRequested();
                if (!ReferenceEquals(graphSignIn, lifetime) || revision != graphRevision || !Guid.TryParse(GraphConfig.ClientId, out var current) || current != id)
                    throw new GraphSignInConflictException();
                if (!currentPlainTextAvailable || restoreInProgress || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
                    throw new OperationCanceledException(lifetime.Token);
                GraphTokens.SaveVerified(refreshToken);
                graphRevision++;
            }
        }, openBrowser ? ShellLauncher.OpenWebUri : null);
    }

    private async Task GraphMcpSignInAsync(JsonElement message, string action)
    {
        var requestId = Text(message, "requestId");
        var flowId = Text(message, "flowId");
        GraphDeviceSignIn? flow = null;
        var clientId = "";
        var cancellationRequested = false;
        try
        {
            if (!System.Text.RegularExpressions.Regex.IsMatch(flowId, "^[a-f0-9]{48}$")) throw new InvalidOperationException("not_found");
            lock (serviceGate)
            {
                if (action == "start")
                {
                    flow = CreateGraphSignIn(Text(message, "expectedClientId"), Boolean(message, "openBrowser"), out var timeout);
                    graphMcpSignIn = flow; graphMcpSignInId = flowId; graphMcpLifetime = timeout;
                    graphMcpClientId = Guid.Parse(GraphConfig.ClientId).ToString("D");
                    var runningFlow = flow;
                    var work = QueueBackground(runningFlow.RunAsync);
                    _ = work.ContinueWith(_ =>
                    {
                        lock (serviceGate) { if (ReferenceEquals(graphSignIn, timeout)) graphSignIn = null; if (ReferenceEquals(graphMcpLifetime, timeout)) graphMcpLifetime = null; timeout.Dispose(); }
                    }, CancellationToken.None, TaskContinuationOptions.ExecuteSynchronously, TaskScheduler.Default);
                }
                if (graphMcpSignInId != flowId || graphMcpSignIn is null) throw new InvalidOperationException("not_found");
                flow = graphMcpSignIn; clientId = graphMcpClientId;
                if (action == "cancel" && graphMcpLifetime is not null && ReferenceEquals(graphSignIn, graphMcpLifetime))
                {
                    graphMcpLifetime.Cancel(); cancellationRequested = true;
                }
                if (action != "cancel" && (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)))
                    throw new InvalidOperationException("profile_locked");
            }
            var state = flow.Read();
            await form.SendAsync("App.graphAnmeldeVorgang", new { requestId, ok = true, flowId, clientId, state = state.State,
                userCode = state.UserCode, verificationUri = state.VerificationUri, expiresAt = state.ExpiresAt, errorCode = state.ErrorCode,
                persistenceVerified = state.PersistenceVerified, tokenStorageMayHaveChanged = state.TokenStorageMayHaveChanged,
                browserAccepted = state.BrowserAccepted, cancellationRequested });
        }
        catch (Exception error)
        {
            var code = error is InvalidOperationException && error.Message is "native_busy" or "profile_locked" or "conflict" or "not_found" or "not_configured" ? error.Message : "native_operation_failed";
            await form.SendAsync("App.graphAnmeldeVorgang", new { requestId, ok = false, code });
        }
    }

    private async Task SignOutGraphAsync()
    {
        try
        {
            ChangeGraphAccount("sign_out", "", null);
            await form.SendAsync("App.graphAbmeldung", new { ok = true, fehler = "" }); _ = QueueBackground(ContactSourcesAsync);
        }
        catch (Exception error) { await form.SendAsync("App.graphAbmeldung", new { ok = false, fehler = error.Message }); }
    }

    private async Task SynchronizeContactsAsync(JsonElement message)
    {
        using var operation = NetworkDeadline(TimeSpan.FromMinutes(10));
        var locked = false;
        NextcloudDavClient? davClient = null;
        var thunderbirdClients = new List<NextcloudDavClient>();
        try
        {
            if (Boolean(message, "mcp") && (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))) throw new InvalidOperationException(T("Synchronization failed."));
            await MutationGate.Global.WaitAsync(operation.Token); locked = true;
            operation.Token.ThrowIfCancellationRequested();
            if (Boolean(message, "mcp")) await form.SendAsync("App.syncMcpGestartet", new { nativeId = Text(message, "transactionId") });
            var requestedSource = message.TryGetProperty("wahl", out var snapshotChoice) ? PropertyText(snapshotChoice, "adressbuchUid") : "";
            var snapshotPrepared = contactCleanupSnapshot.Consume(currentPlainText, requestedSource);
            MutationGate.Global.Release(); locked = false;
            var source = message.TryGetProperty("wahl", out var choice) ? PropertyText(choice, "adressbuchUid") : "";
            lock (serviceGate) { activeSync = operation; graphSync = source == "microsoft-graph"; }
            form.QueueTrayAppearanceRefresh();
            var calendarIds = choice.ValueKind == JsonValueKind.Object ? SelectedCalendarIds(choice) : [];
            if (!NextcloudDavSelection.IsSupported(source, calendarIds))
                throw new InvalidOperationException(T("Address book"));
            if (source.Length == 0 && calendarIds.Count == 0) throw new InvalidOperationException(T("First choose a calendar or address book in Settings."));
            if (!message.TryGetProperty("daten", out var data) || data.ValueKind != JsonValueKind.Object) throw new ArgumentException(T("The synchronization data is missing."));
            var originalEpoch = data.TryGetProperty("syncEpoch", out var originalEpochNode) && originalEpochNode.ValueKind == JsonValueKind.String
                ? originalEpochNode.GetString() ?? "" : "";
            var transactionId = Text(message, "transactionId");
            ValidateSynchronizationTransaction(transactionId);
            async Task EnsureSnapshot()
            {
                operation.Token.ThrowIfCancellationRequested();
                if (snapshotPrepared) return;
                await MutationGate.Global.WaitAsync(operation.Token);
                try
                {
                    if ((JsonNode.Parse(currentPlainText)?["syncEpoch"]?.GetValue<string>() ?? "") != originalEpoch)
                        throw new InvalidOperationException(T("Synchronization failed."));
                    if (!snapshotPrepared) { CreateSnapshot(SnapshotReason.PreContact); snapshotPrepared = true; }
                }
                finally { MutationGate.Global.Release(); }
            }
            var originalContent = SyncSnapshotHandoff.Content(JsonNode.Parse(data.GetRawText())!.AsObject());
            var syncJournal = SynchronizationJournal(transactionId);
            var requestedScope = NextcloudSyncJournal.CreateScope(source, calendarIds);
            if (!NextcloudSyncJournal.IsValidScope(requestedScope))
                throw new InvalidDataException(T("The data is invalid."));
            var phases = new List<string> { "start" };
            if (source.Length > 0) phases.Add("contacts:" + source);
            phases.AddRange(calendarIds.Select(id => "calendar:" + id));
            phases.Add("complete");
            var resumed = syncJournal.Load();
            if (resumed is { } prior && (prior.Payload["syncEpoch"]?.GetValue<string>() ?? "") != originalEpoch)
                throw new InvalidDataException(T("The data is invalid."));
            if (resumed is { } pending && (pending.Id != transactionId || !phases.Contains(pending.Phase)))
                throw new InvalidDataException(T("The data is invalid."));
            // Legacy journals stay on their existing verification path. Never
            // promote a legacy phase/create record to a newly proven scope.
            var scopeBound = resumed is { } stored
                ? stored.Payload.ContainsKey("syncScope") : !syncJournal.HasCreateJournal();
            if (resumed is { } bound && scopeBound &&
                !NextcloudSyncJournal.MatchesScope(bound.Payload, requestedScope))
                throw new InvalidDataException(T("The data is invalid."));
            var resumedPhase = resumed?.Phase ?? "";
            if (resumed is { Phase: "complete" } completedRun)
            {
                if (RecoveryJournal.HasRecoverableChanges(originalContent, SyncSnapshotHandoff.Content(completedRun.Payload))) await EnsureSnapshot();
                syncSnapshotHandoff.Completed(transactionId, completedRun.Payload, snapshotPrepared);
                await form.SendAsync("App.syncFertig", completedRun.Payload);
                return;
            }
            var thunderbirdSources = await SelectedThunderbirdSourcesAsync(source, calendarIds, operation.Token);
            if (resumed is { } saved)
            {
                using var resumeDocument = JsonDocument.Parse(saved.Payload.ToJsonString());
                data = resumeDocument.RootElement.Clone();
            }
            var contacts = ParseArray(data, "kontakte");
            var reconciliationBasis = data.TryGetProperty("syncAbgleichBasis", out var reconciliationNode)
                ? JsonNode.Parse(reconciliationNode.GetRawText())!.AsObject() : new JsonObject();
            if (reconciliationBasis.Count == 0)
                foreach (var field in new[] { "termine", "aufgaben", "kontakte", "jahrestage", "geloescht" })
                    if (data.TryGetProperty(field, out var value)) reconciliationBasis[field] = JsonNode.Parse(value.GetRawText());
            var deletedRoot = data.TryGetProperty("geloescht", out var deleted) && deleted.ValueKind == JsonValueKind.Object ? deleted : default;
            var tombstones = ParseArray(deletedRoot, "kontakte");
            var lastSync = data.TryGetProperty("letzterSync", out var last) && last.TryGetInt64(out var timestamp) ? timestamp : 0;
            var sourceCursors = data.TryGetProperty("letzteSyncs", out var syncsNode) && syncsNode.ValueKind == JsonValueKind.Object
                ? JsonNode.Parse(syncsNode.GetRawText())!.AsObject() : new JsonObject();
            var calendarCursors = sourceCursors["kalender"] as JsonObject ?? new JsonObject(); sourceCursors["kalender"] = calendarCursors;
            var taskCursors = sourceCursors["aufgaben"] as JsonObject ?? new JsonObject(); sourceCursors["aufgaben"] = taskCursors;
            var addressCursors = sourceCursors["adressbuecher"] as JsonObject ?? new JsonObject(); sourceCursors["adressbuecher"] = addressCursors;
            foreach (var item in sourceCursors.Where(item => item.Key is not ("kalender" or "aufgaben" or "adressbuecher")).ToArray())
            {
                if (NextcloudDavSelection.IsCalendar(item.Key)) calendarCursors[item.Key] = item.Value?.DeepClone();
                else addressCursors[item.Key] = item.Value?.DeepClone();
                sourceCursors.Remove(item.Key);
            }
            var syncMetadata = data.TryGetProperty("syncMetadaten", out var metadataNode) && metadataNode.ValueKind == JsonValueKind.Object
                ? JsonNode.Parse(metadataNode.GetRawText())!.AsObject() : new JsonObject();
            var nextcloudMetadata = syncMetadata["nextcloud"] as JsonObject ?? new JsonObject(); syncMetadata["nextcloud"] = nextcloudMetadata;
            var nextcloudCalendars = nextcloudMetadata["kalender"] as JsonObject ?? new JsonObject(); nextcloudMetadata["kalender"] = nextcloudCalendars;
            var nextcloudAddressBooks = nextcloudMetadata["adressbuecher"] as JsonObject ?? new JsonObject(); nextcloudMetadata["adressbuecher"] = nextcloudAddressBooks;
            nextcloudMetadata["quarantinedDeletes"] ??= new JsonObject(); nextcloudMetadata["transaktionen"] ??= new JsonObject();
            long Cursor(JsonObject cursors, string uid) => cursors[uid] is JsonValue cursor && cursor.TryGetValue<long>(out var value) ? value : lastSync;
            var additiveOnly = syncMetadata["ersteSyncLoeschungsfrei"]?.GetValue<bool>() == true ||
                data.TryGetProperty("syncNachRestore", out var restoreMode) &&
                restoreMode.ValueKind == JsonValueKind.Object && restoreMode.TryGetProperty("additiv", out var additive) && additive.ValueKind == JsonValueKind.True;
            var result = new ContactSyncResult(contacts, tombstones, new ContactSyncCounts(0, 0, 0, 0, 0));
            var taskCalendars = new HashSet<string>(StringComparer.Ordinal);
            var terms = data.TryGetProperty("termine", out var termsNode) ? JsonNode.Parse(termsNode.GetRawText()) : new JsonArray();
            var tasks = data.TryGetProperty("aufgaben", out var tasksNode) ? JsonNode.Parse(tasksNode.GetRawText()) : new JsonArray();
            var anniversaries = data.TryGetProperty("jahrestage", out var anniversariesNode) ? JsonNode.Parse(anniversariesNode.GetRawText()) : new JsonArray();
            var termTombstones = ParseArray(deletedRoot, "termine"); var taskTombstones = ParseArray(deletedRoot, "aufgaben");
            void SaveProgress(string phase)
            {
                var progress = new JsonObject
                {
                ["termine"] = terms?.DeepClone(), ["aufgaben"] = tasks?.DeepClone(), ["kontakte"] = result.Contacts.DeepClone(),
                ["jahrestage"] = anniversaries?.DeepClone(),
                ["geloescht"] = new JsonObject { ["termine"] = termTombstones.DeepClone(), ["aufgaben"] = taskTombstones.DeepClone(), ["kontakte"] = result.Tombstones.DeepClone() },
                ["letzterSync"] = lastSync, ["letzteSyncs"] = sourceCursors.DeepClone(),
                ["syncMetadaten"] = syncMetadata.DeepClone(), ["syncEpoch"] = originalEpoch,
                ["syncAbgleichBasis"] = reconciliationBasis.DeepClone(),
                ["syncNachRestore"] = data.TryGetProperty("syncNachRestore", out var restore) ? JsonNode.Parse(restore.GetRawText()) : null
                };
                if (scopeBound) progress["syncScope"] = requestedScope.DeepClone();
                syncJournal.Save(transactionId, phase, progress);
            }
            // Persist scope and baseline before the first provider mutation,
            // including the case where the first response is lost.
            if (resumed is null && scopeBound) SaveProgress("start");
            var resumedIndex = resumedPhase.Length == 0 ? -1 : phases.IndexOf(resumedPhase);
            if (source.Length > 0 && resumedIndex < phases.IndexOf("contacts:" + source))
            {
                IContactRemote remote;
                if (source == "windows-contacts")
                {
                    remote = new WindowsContactStore(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Contacts"));
                }
                else if (source == "microsoft-graph")
                {
                    string clientId; string? refresh; int revision;
                    lock (serviceGate)
                    {
                        if (graphSignIn is not null) throw new InvalidOperationException(T("Synchronization failed."));
                        clientId = GraphConfig.ClientId; refresh = GraphTokens.Load(); revision = graphRevision;
                    }
                    if (clientId.Length == 0) throw new InvalidOperationException(T("Microsoft Graph has not been configured yet."));
                    if (string.IsNullOrWhiteSpace(refresh)) throw new InvalidOperationException(T("Sign in to Microsoft first."));
                    var token = await new MicrosoftOAuthClient(http).RefreshAsync(clientId, refresh, operation.Token);
                    lock (serviceGate)
                    {
                        operation.Token.ThrowIfCancellationRequested();
                        if (revision != graphRevision || !GraphConfig.ClientId.Equals(clientId, StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException(T("Synchronization failed."));
                        if (token.RefreshToken.Length > 0) { GraphTokens.SaveVerified(token.RefreshToken); graphRevision++; }
                    }
                    remote = new GraphApiClient(http, token.AccessToken);
                }
                else if (ThunderbirdBridge.IsSource(source))
                {
                    var addressBook = thunderbirdSources.SingleOrDefault(item => item.Uid == source) ??
                        throw new InvalidOperationException(T("Address book"));
                    var bridgeClient = ThunderbirdBridge.CreateClient(addressBook, syncJournal, transactionId);
                    bridgeClient.BeforeMutation = EnsureSnapshot;
                    thunderbirdClients.Add(bridgeClient);
                    remote = new NextcloudCardDavRemote(bridgeClient, addressBook);
                }
                else
                {
                    davClient = new NextcloudDavClient(NextcloudSettings, journal: syncJournal, transactionId: transactionId);
                    davClient.BeforeMutation = EnsureSnapshot;
                    var sources = await davClient.ListSourcesAsync(operation.Token, calendars: false);
                    var addressBook = sources.AddressBooks.SingleOrDefault(item => item.Uid == source) ?? throw new InvalidOperationException(T("Address book"));
                    remote = new NextcloudCardDavRemote(davClient, addressBook);
                }
                var contactCursor = Cursor(addressCursors, source);
                var initialized = !NextcloudDavSelection.IsAddressBook(source) ||
                    nextcloudAddressBooks[source]?["initialisiert"]?.GetValue<bool>() == true;
                var firstContactRun = !initialized || !NextcloudDavSelection.IsAddressBook(source) &&
                    (contactCursor <= 0 || !contacts.Concat(tombstones).OfType<JsonObject>()
                        .Any(item => ContactFields.Source(item, source) is not null));
                result = await new ContactSyncEngine().SyncAsync(source, contacts, tombstones, contactCursor, remote,
                    operation.Token, additiveOnly || firstContactRun, EnsureSnapshot,
                    RegionalSettings.Read(paths.RegionalSettings)["homeCountry"]?.GetValue<string>() ?? "");
                if (result.Counts.Errors > 0)
                    throw new InvalidOperationException(T("The Nextcloud operation failed."));
                SaveProgress("contacts:" + source);
            }
            if (calendarIds.Count > 0)
            {
                IReadOnlyList<NextcloudDavSource> davCalendars = [];
                if (calendarIds.Any(id => !ThunderbirdBridge.IsSource(id)))
                {
                    davClient ??= new NextcloudDavClient(NextcloudSettings, journal: syncJournal, transactionId: transactionId);
                    davClient.BeforeMutation = EnsureSnapshot;
                    davCalendars = (await davClient.ListSourcesAsync(operation.Token, addressBooks: false)).Calendars;
                }
                var selected = calendarIds.Select(id => davCalendars.Concat(thunderbirdSources).SingleOrDefault(item => item.Uid == id) ??
                    throw new InvalidOperationException(T("No calendars found."))).ToArray();
                foreach (var calendar in selected.Where(item => item.SupportsVTodo && !item.ReadOnly)) taskCalendars.Add(calendar.Uid);
                var defaultTaskCalendar = NextcloudDavSelection.DefaultTaskCalendar(selected);
                var defaultEventCalendar = selected.FirstOrDefault(item => !item.ReadOnly)?.Uid ?? "";
                foreach (var calendar in selected)
                {
                    var calendarClient = davClient;
                    if (ThunderbirdBridge.IsSource(calendar.Uid))
                    {
                        calendarClient = ThunderbirdBridge.CreateClient(calendar, syncJournal, transactionId);
                        calendarClient.BeforeMutation = EnsureSnapshot;
                        thunderbirdClients.Add(calendarClient);
                    }
                    var phase = "calendar:" + calendar.Uid;
                    if (resumedIndex >= phases.IndexOf(phase)) continue;
                    var calendarCursor = Cursor(calendarCursors, calendar.Uid);
                    var firstCalendarRun = nextcloudCalendars[calendar.Uid]?["initialisiert"]?.GetValue<bool>() != true || calendarCursor <= 0;
                    var taskCursor = Cursor(taskCursors, calendar.Uid);
                    var firstTaskRun = nextcloudCalendars[calendar.Uid]?["aufgabenInitialisiert"]?.GetValue<bool>() != true || taskCursor <= 0;
                    var isDefaultCalendar = calendar.Uid == defaultEventCalendar;
                    var (calendarTerms, remainingTerms) = NextcloudDavSelection.SplitCalendarItems(
                        terms as JsonArray ?? [], calendar.Uid, isDefaultCalendar);
                    var (calendarAnniversaries, remainingAnniversaries) = NextcloudDavSelection.SplitCalendarItems(
                        anniversaries as JsonArray ?? [], calendar.Uid, isDefaultCalendar);
                    var (calendarTombstones, remainingTombstones) = NextcloudDavSelection.SplitCalendarTombstones(
                        termTombstones, calendar.Uid, isDefaultCalendar);
                    var (calendarTasks, remainingTasks) = NextcloudDavSelection.SplitCalendarItems(
                        tasks as JsonArray ?? [], calendar.Uid, calendar.Uid == defaultTaskCalendar);
                    var (calendarTaskTombstones, remainingTaskTombstones) = NextcloudDavSelection.SplitCalendarTombstones(
                        taskTombstones, calendar.Uid, calendar.Uid == defaultTaskCalendar);
                    // HTTP clients bound individual requests. A calendar can
                    // legitimately need many such requests; it shares only the
                    // cancellable overall run lifetime, not one request budget.
                    var birthdayArchive = syncJournal.BirthdayArchive(calendar.Uid, originalEpoch);
                    var calendarResult = await new NextcloudCalendarSync(calendarClient!, birthdayArchive).SyncAsync(calendar,
                        calendarTerms, calendarAnniversaries, calendarTombstones, calendarCursor,
                        additiveOnly || firstCalendarRun, operation.Token);
                    foreach (var item in calendarResult.Termine) remainingTerms.Add(item?.DeepClone());
                    foreach (var item in calendarResult.Jahrestage) remainingAnniversaries.Add(item?.DeepClone());
                    foreach (var item in calendarResult.Tombstones) remainingTombstones.Add(item?.DeepClone());
                    terms = remainingTerms; anniversaries = remainingAnniversaries; termTombstones = remainingTombstones;
                    NextcloudTaskResult taskResult;
                    if (calendar.SupportsVTodo && !calendar.ReadOnly)
                    {
                        taskResult = await new NextcloudTaskSync(calendarClient!).SyncAsync(calendar,
                            calendarTasks, calendarTaskTombstones, taskCursor,
                            additiveOnly || firstTaskRun, operation.Token);
                    }
                    else
                    {
                        foreach (var item in calendarTasks) remainingTasks.Add(item?.DeepClone());
                        foreach (var item in calendarTaskTombstones) remainingTaskTombstones.Add(item?.DeepClone());
                        taskResult = new NextcloudTaskResult([], [], 0, 0, 0, 0, 0);
                    }
                    foreach (var item in taskResult.Tasks) remainingTasks.Add(item?.DeepClone());
                    foreach (var item in taskResult.Tombstones) remainingTaskTombstones.Add(item?.DeepClone());
                    tasks = remainingTasks; taskTombstones = remainingTaskTombstones;
                    SaveProgress(phase);
                }
            }
            var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            if (source.Length > 0) addressCursors[source] = now;
            if (NextcloudDavSelection.IsAddressBook(source))
                nextcloudAddressBooks[source] = new JsonObject { ["initialisiert"] = true,
                    ["letzterSync"] = now, ["etags"] = SourceEtags(result.Contacts, source) };
            foreach (var calendarId in calendarIds)
            {
                calendarCursors[calendarId] = now;
                var supportsTasks = taskCalendars.Contains(calendarId);
                if (supportsTasks) taskCursors[calendarId] = now;
                var etags = SourceEtags(terms as JsonArray ?? [], calendarId);
                foreach (var item in SourceEtags(anniversaries as JsonArray ?? [], calendarId)) etags[item.Key] = item.Value?.DeepClone();
                foreach (var item in SourceEtags(tasks as JsonArray ?? [], calendarId)) etags[item.Key] = item.Value?.DeepClone();
                var priorMetadata = nextcloudCalendars[calendarId] as JsonObject;
                var calendarMetadata = new JsonObject { ["initialisiert"] = true,
                    ["letzterSync"] = now, ["etags"] = etags };
                if (supportsTasks)
                {
                    calendarMetadata["aufgabenInitialisiert"] = true;
                    calendarMetadata["letzterAufgabenSync"] = now;
                }
                else
                {
                    calendarMetadata["aufgabenInitialisiert"] = priorMetadata?["aufgabenInitialisiert"]?.DeepClone();
                    calendarMetadata["letzterAufgabenSync"] = priorMetadata?["letzterAufgabenSync"]?.DeepClone();
                }
                nextcloudCalendars[calendarId] = calendarMetadata;
            }
            operation.Token.ThrowIfCancellationRequested();
            nextcloudMetadata["pendingCommitId"] = transactionId;
            syncMetadata["ersteSyncLoeschungsfrei"] = false;
            var completed = new { transactionId, termine = terms, aufgaben = tasks, kontakte = result.Contacts, jahrestage = anniversaries,
                syncAbgleichBasis = reconciliationBasis,
                geloescht = new { termine = termTombstones, aufgaben = taskTombstones, kontakte = result.Tombstones }, letzterSync = now,
                letzteSyncs = sourceCursors,
                syncMetadaten = syncMetadata,
                syncEpoch = data.TryGetProperty("syncEpoch", out var epoch) ? epoch.GetString() : null,
                syncNachRestore = (object?)null, bericht = source == "windows-contacts" && calendarIds.Count == 0
                    ? T("Windows Contacts folder") + ": " + T("Synchronization completed.")
                    : T("Synchronization completed.") };
            var completedNode = JsonSerializer.SerializeToNode(completed)!.AsObject();
            if (scopeBound) completedNode["syncScope"] = requestedScope.DeepClone();
            if (RecoveryJournal.HasRecoverableChanges(originalContent, SyncSnapshotHandoff.Content(completedNode))) await EnsureSnapshot();
            syncJournal.Save(transactionId, "complete", completedNode);
            syncSnapshotHandoff.Completed(transactionId, completedNode, snapshotPrepared);
            await form.SendAsync("App.syncFertig", completedNode);
        }
        catch (Exception error)
        {
            var diagnostic = error.ToString();
            if (error is System.Net.Http.HttpRequestException { StatusCode: { } status })
                diagnostic = "http_status=" + ((int)status).ToString(System.Globalization.CultureInfo.InvariantCulture) + " " + diagnostic;
            await ReportErrorAsync("sync", diagnostic);
            if (Boolean(message, "mcp")) await form.SendAsync("App.syncMcpFehler", new { nativeId = Text(message, "transactionId"), code = "native_operation_failed" });
            else await form.SendAsync("App.syncFehler", T("Synchronization failed."));
        }
        finally
        {
            lock (serviceGate) if (ReferenceEquals(activeSync, operation)) { activeSync = null; graphSync = false; }
            form.QueueTrayAppearanceRefresh();
            try { davClient?.Dispose(); foreach (var client in thunderbirdClients) client.Dispose(); }
            finally { if (locked) MutationGate.Global.Release(); }
        }
    }

    private bool CommitSynchronization(string transactionId)
    {
        ValidateSynchronizationTransaction(transactionId);
        if (!MutationGate.Global.Wait(0)) return false;
        try
        {
            var journal = SynchronizationJournal(transactionId);
            if (journal.Load() is not { Phase: "complete" } completed || completed.Id != transactionId) return false;
            var text = store.Read(paths.Data);
            if (text is null) return false;
            if (EncryptionService.IsEncrypted(text)) text = encryption.DecryptDataWithSession(text);
            if (JsonNode.Parse(text) is not JsonObject saved || !SyncBaseline.ContainsSavedResult(completed.Payload, saved)) return false;
            return journal.Commit(transactionId) && journal.Load() is null;
        }
        finally { MutationGate.Global.Release(); }
    }

    private NextcloudSyncJournal SynchronizationJournal(string transactionId)
    {
        ValidateSynchronizationTransaction(transactionId);
        var path = paths.NextcloudSyncJournal + "." + transactionId;
        if (File.Exists(path) || File.Exists(path + ".creates")) return new NextcloudSyncJournal(path);
        var legacy = new NextcloudSyncJournal(paths.NextcloudSyncJournal).Load() ??
            new NextcloudSyncJournal(paths.NextcloudSyncJournal + ".creates").Load();
        if (legacy?.Id == transactionId) return new NextcloudSyncJournal(paths.NextcloudSyncJournal);
        var directory = Path.GetDirectoryName(path)!;
        var prefix = Path.GetFileName(paths.NextcloudSyncJournal) + ".";
        var pendingIds = Directory.Exists(directory) ? Directory.EnumerateFiles(directory, prefix + "*")
            .Select(file => Path.GetFileName(file)[prefix.Length..].Split('.')[0])
            .Where(id => id.Length == 64 && id.All(Uri.IsHexDigit)).Distinct(StringComparer.OrdinalIgnoreCase).Count() : 0;
        if (pendingIds + (legacy is null ? 0 : 1) >= 16) throw new InvalidDataException(T("Too many unfinished synchronization runs."));
        return new NextcloudSyncJournal(path);
    }

    private static void ValidateSynchronizationTransaction(string transactionId)
    {
        if (transactionId.Length != 64 || transactionId.Any(value => !Uri.IsHexDigit(value)))
            throw new InvalidDataException("Die Synchronisationstransaktion ist ungültig.");
    }

    private static JsonArray ParseArray(JsonElement parent, string name) => parent.ValueKind == JsonValueKind.Object && parent.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Array
        ? JsonNode.Parse(value.GetRawText())!.AsArray() : new JsonArray();

    private static JsonObject SourceEtags(JsonArray values, string source)
    {
        var result = new JsonObject();
        foreach (var value in values.OfType<JsonObject>())
        {
            var mapping = ContactFields.Source(value, source); var id = mapping?["id"]?.GetValue<string>() ?? "";
            if (id.Length > 0) result[id] = mapping?["etag"]?.DeepClone();
        }
        return result;
    }

    private static IReadOnlyList<string> SelectedCalendarIds(JsonElement choice)
    {
        JsonElement values;
        if (!choice.TryGetProperty("kalenderUids", out values) && !choice.TryGetProperty("kalender", out values)) return [];
        if (values.ValueKind != JsonValueKind.Array) throw new InvalidDataException("Die Kalenderauswahl ist ungültig.");
        var result = values.EnumerateArray().Select(value => value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" :
            value.ValueKind == JsonValueKind.Object ? PropertyText(value, "uid") : "").ToArray();
        if (result.Any(value => !NextcloudDavSelection.IsCalendar(value)) || result.Distinct(StringComparer.Ordinal).Count() != result.Length)
            throw new InvalidDataException("Die Kalenderauswahl ist ungültig.");
        return result;
    }

    private void HandleKdeStatusChanged(KdeConnectStatus status)
    {
        _ = status;
        form.QueueTrayAppearanceRefresh();
        _ = SafeBackgroundAsync(telefon.ReportStatusAsync);
    }

    private void HandleKdeSmsReceived(KdeConnectSmsReceived received) => _ = SafeBackgroundAsync(() =>
        form.SendAsync("App.telefonSmsEmpfangen", new
        {
            device_id = received.Message.DeviceId,
            thread_id = received.Message.ThreadId,
            sms_id = received.Message.SmsId,
            from = received.Message.From,
            addresses = received.Message.Addresses,
            group = received.Message.Group,
            text = received.Message.Text,
            timestamp_ms = received.Message.TimestampMs,
            incoming = received.Message.Incoming,
            history = received.History,
            notify = received.Notify
        }));

    private void HandleKdePairingChanged(KdeConnectPairingEvent pairing) => _ = SafeBackgroundAsync(async () =>
    {
        if (pairing.State == "requested")
        {
            form.ShowPairingRequest();
            pendingKdePairingId = pairing.DeviceId;
            await form.SendAsync("App.kdePairingCode", new { state = pairing.State, device_id = pairing.DeviceId,
                device_name = pairing.DeviceName, code = pairing.Code,
                expires_ms = pairing.ExpiresAt?.ToUnixTimeMilliseconds() ?? 0, error = "" });
        }
        else
        {
            if (pairing.State is "paired" or "rejected" or "failed") pendingKdePairingId = "";
            await form.SendAsync("App.kdePairingStatus", new { state = pairing.State == "rejected" ? "failed" : pairing.State,
                device_id = pairing.DeviceId, device_name = pairing.DeviceName,
                error = pairing.Reason, reason = pairing.Reason });
        }
    });

    private async Task SafeBackgroundAsync(Func<Task> action)
    {
        if (disposed) return;
        try { await action(); }
        catch (Exception) when (disposed) { }
        catch (ObjectDisposedException) { }
    }

    private async Task ContactGroupTitleAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId"); var device = Text(message, "device_id");
        if (!TelefonProtocolContract.IsUuidV4(requestId) || !device.StartsWith("notes:", StringComparison.Ordinal) || device.Length > 200) return;
        try
        {
            if (!currentPlainTextAvailable) throw new InvalidOperationException("contact_group_title_not_granted");
            var body = new JsonObject { ["version"] = PhoneContactGroupTitleWrite.Version, ["request_id"] = requestId,
                ["action"] = Text(message, "action"), ["uid"] = Text(message, "uid"),
                ["old_title"] = Text(message, "old_title"), ["new_title"] = Text(message, "new_title") };
            if (Text(message, "action") == "apply") body["token"] = Text(message, "token");
            else if (Text(message, "action") == "inspect")
            {
                body["group_id"] = Text(message, "group_id");
                body["account"] = message.TryGetProperty("account", out var account) ? JsonNode.Parse(account.GetRawText()) : null;
            }
            using var deadline = NetworkDeadline(TimeSpan.FromSeconds(8));
            var result = await telefon.ContactGroupTitleAsync(device[6..], Text(message, "fingerprint"), body, deadline.Token);
            if (!currentPlainTextAvailable) throw new InvalidOperationException("contact_group_title_not_granted");
            result["ok"] = true; result["requestId"] = requestId; result["device_id"] = device; result["fingerprint"] = Text(message, "fingerprint");
            await form.SendAsync("App.kontaktGruppenTitelErgebnis", result);
        }
        catch (Exception error)
        {
            var code = error is TimeoutException or OperationCanceledException ? "contact_group_title_timeout" :
                error.Message is "contact_group_title_not_granted" or "contact_groups_not_granted" ? "contact_group_title_not_granted" :
                error.Message == "contact_groups_stale" ? "contact_group_title_stale" :
                error.Message == "contact_groups_busy" ? "contact_group_title_busy" : "contact_group_title_failed";
            await form.SendAsync("App.kontaktGruppenTitelErgebnis", new { ok = false, requestId, code });
        }
    }

    private async Task ContactValuesAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId"); var device = Text(message, "device_id");
        if (!TelefonProtocolContract.IsUuidV4(requestId) || !device.StartsWith("notes:", StringComparison.Ordinal) || device.Length > 200) return;
        try
        {
            if (!currentPlainTextAvailable) throw new InvalidOperationException("contact_values_not_granted");
            var body = new JsonObject { ["version"] = PhoneContactValueWrite.Version, ["request_id"] = requestId,
                ["action"] = Text(message, "action"), ["uid"] = Text(message, "uid") };
            if (Text(message, "action") == "prepare")
                body["field_names"] = message.TryGetProperty("field_names", out var names) ? JsonNode.Parse(names.GetRawText()) : null;
            else if (Text(message, "action") == "apply")
            {
                body["token"] = Text(message, "token");
                body["fields"] = message.TryGetProperty("fields", out var fields) ? JsonNode.Parse(fields.GetRawText()) : null;
            }
            using var deadline = NetworkDeadline(TimeSpan.FromSeconds(8));
            var result = await telefon.ContactValuesAsync(device[6..], Text(message, "fingerprint"), body, deadline.Token);
            if (!currentPlainTextAvailable) throw new InvalidOperationException("contact_values_not_granted");
            result["ok"] = true; result["requestId"] = requestId; result["device_id"] = device; result["fingerprint"] = Text(message, "fingerprint");
            await form.SendAsync("App.kontaktWerteErgebnis", result);
        }
        catch (Exception error)
        {
            var code = error is TimeoutException or OperationCanceledException ? "contact_values_timeout" :
                error.Message is "contact_values_not_granted" or "contact_groups_not_granted" ? "contact_values_not_granted" :
                error.Message == "contact_groups_stale" ? "contact_values_stale" :
                error.Message == "contact_groups_busy" ? "contact_values_busy" : "contact_values_failed";
            await form.SendAsync("App.kontaktWerteErgebnis", new { ok = false, requestId, code });
        }
    }

    private async Task ContactGroupsAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId"); var device = Text(message, "device_id");
        if (!TelefonProtocolContract.IsUuidV4(requestId) || !device.StartsWith("notes:", StringComparison.Ordinal) || device.Length > 200) return;
        try
        {
            if (!currentPlainTextAvailable) throw new InvalidOperationException("contact_groups_not_granted");
            var body = new JsonObject { ["version"] = Text(message, "action") == "diagnostics" ? PhoneContactRead.GroupProbeVersion : PhoneContactRead.GroupWriteVersion, ["request_id"] = requestId,
                ["action"] = Text(message, "action"), ["uid"] = Text(message, "uid") };
            if (Text(message, "action") == "apply")
            {
                body["token"] = Text(message, "token");
                body["groups"] = message.TryGetProperty("groups", out var groups) ? JsonNode.Parse(groups.GetRawText()) : null;
            }
            using var deadline = NetworkDeadline(TimeSpan.FromSeconds(8));
            var result = await telefon.ContactGroupsAsync(device[6..], Text(message, "fingerprint"), body, deadline.Token);
            if (!currentPlainTextAvailable) throw new InvalidOperationException("contact_groups_not_granted");
            result["ok"] = true; result["requestId"] = requestId;
            result["device_id"] = device; result["fingerprint"] = Text(message, "fingerprint");
            await form.SendAsync("App.kontaktGruppenErgebnis", result);
        }
        catch (Exception error)
        {
            var code = error.Message is "contact_groups_not_granted" or "contact_groups_stale" or "contact_groups_busy" ? error.Message :
                error is TimeoutException or OperationCanceledException ? "contact_groups_timeout" : "contact_groups_failed";
            await form.SendAsync("App.kontaktGruppenErgebnis", new { ok = false, requestId, code });
        }
    }

    private async Task ReadContactPhotosAsync(JsonElement message, bool fullContacts = false)
    {
        var requestId = Text(message, "requestId");
        if (!Guid.TryParse(requestId, out _) || Text(message, "device_id").Length is < 1 or > 200) return;
        try
        {
            if (!currentPlainTextAvailable) throw new InvalidOperationException("locked");
            using var deadline = NetworkDeadline(TimeSpan.FromSeconds(8));
            JsonArray? uids = null;
            if (message.TryGetProperty("uids", out var requested))
            {
                if (requested.GetArrayLength() is < 1 or > 5) throw new InvalidDataException("invalid_contact_batch");
                uids = JsonNode.Parse(requested.GetRawText())!.AsArray();
            }
            var deviceId = Text(message, "device_id");
            var notes = deviceId.StartsWith("notes:", StringComparison.Ordinal);
            var result = notes ? await telefon.ReadContactsAsync(deviceId[6..], uids, deadline.Token) : uids is not null
                ? await kdeConnectSms.ContactVcardsAsync(uids, deviceId, deadline.Token)
                : await kdeConnectSms.ContactIndexAsync(deviceId, deadline.Token);
            if (uids is not null && fullContacts)
                KdeContactImport.Project(result, deviceId, KdeConnectProtocol.ContactUids(uids, 5), notes ? "notes" : "kde");
            else if (uids is not null)
            {
                foreach (var item in result["contacts"]!.AsArray().OfType<JsonObject>())
                {
                    var parsed = ExchangeCodec.ParseVCard(item["vcard"]!.GetValue<string>());
                    if (parsed.Kontakte.Count != 1) throw new InvalidDataException("invalid_contact_vcard");
                    var contact = parsed.Kontakte[0]!.AsObject();
                    item["werteVollstaendig"] = new JsonArray(PhoneContactValueWrite.ReadableFields(item["vcard"]!.GetValue<string>(), contact).Select(name => JsonValue.Create(name)).ToArray());
                    item.Remove("vcard");
                    foreach (var field in new[] { "foto", "telefone", "telefon", "mobil", "email", "emails", "emailEintraege", "sozialeMedien" })
                        item[field] = field == "foto" && message.TryGetProperty("includePhoto", out var includePhoto) && includePhoto.ValueKind == JsonValueKind.False
                            ? JsonValue.Create("") : contact[field]?.DeepClone();
                    item["gruppenZeilen"] = new JsonArray((contact["vcardRoundtrip"] as JsonArray ?? new JsonArray()).Where(line =>
                        System.Text.RegularExpressions.Regex.IsMatch(line?.GetValue<string>() ?? "", @"^(?:[A-Za-z0-9-]+\.)?CATEGORIES[;:]",
                            System.Text.RegularExpressions.RegexOptions.IgnoreCase)).Select(line => line!.DeepClone()).ToArray());
                }
            }
            if (!currentPlainTextAvailable || notes && !telefon.ContactSourceCurrent(deviceId[6..], result["fingerprint"]!.GetValue<string>())) throw new InvalidOperationException("locked");
            result["ok"] = true; result["requestId"] = requestId;
            if (fullContacts) await form.SendAsync("App.telefonKontakte", result);
            else await form.SendAsync("App.kontaktFotos", result);
        }
        catch (Exception)
        {
            if (fullContacts) await form.SendAsync("App.telefonKontakte", new { ok = false, requestId });
            else await form.SendAsync("App.kontaktFotos", new { ok = false, requestId });
        }
    }

    private async Task<object> KdeStatusForWebAsync()
    {
        KdeConnectStatus status;
        try { status = await kdeConnectSms.DirectStatusAsync(); }
        catch (Exception) { return new { available = false, device_count = 0, reason = "unavailable" }; }
        var contactDevices = kdeConnectSms.ContactDevices;
        var digitizerDevices = kdeConnectSms.DigitizerDevices;
        return new
        {
            available = status.Available,
            filesystem = kdeConnectSms.FilesystemStatus(),
            contacts_available = contactDevices.Count == 1,
            contacts_device_id = contactDevices.Count == 1 ? contactDevices[0] : "",
            digitizer_available = digitizerDevices.Count == 1,
            digitizer_device_id = digitizerDevices.Count == 1 ? digitizerDevices[0] : "",
            device_count = status.DeviceCount,
            reason = status.Reason,
            listening = status.Listening,
            listen_port = status.ListenerPort,
            paired = status.PairedCount == 1,
            paired_count = status.PairedCount,
            device_id = status.DeviceId,
            device_fingerprint = status.DeviceFingerprint,
            peer_name = status.PeerName,
            pairing_state = status.PairingState,
            unpaired_candidate_count = status.UnpairedCandidateCount,
            unpaired_candidate_id = status.UnpairedCandidateId,
            unpaired_candidate_name = status.UnpairedCandidateName,
            replacement_peer_id = status.ReplacementPeerId,
            unpaired_candidate_reachable = status.CandidateReachable,
            unpaired_candidate_age_seconds = status.CandidateAgeSeconds,
            connection_generation = status.ConnectionGeneration,
            connection_direction = status.ConnectionDirection,
            history_available = status.HistoryAvailable,
            bootstrap_state = status.BootstrapState,
            parse_valid = status.ParseValid,
            parse_skipped = status.ParseSkipped,
            last_receive_ms = status.LastReceiveMs,
            pairing_mismatch_count = status.PairingMismatchCount,
            next_reconnect_seconds = status.NextReconnectSeconds
        };
    }

    private async Task<JsonObject> BuildTelefonStatusAsync(JsonObject backend)
    {
        var bluetoothDevices = new JsonArray();
        if (TelefonBluetoothSupport.Available)
            foreach (var device in await TelefonBluetoothTransport.PairedDevicesAsync())
                bluetoothDevices.Add(new JsonObject { ["address"] = device.Address, ["name"] = device.Name });
        var phoneStatus = (backend["telefone"] as JsonArray)?.OfType<JsonObject>()
            .ToDictionary(item => item["kennung"]!.GetValue<string>(), StringComparer.Ordinal) ?? [];
        var localGrants = telefon.LocalGrants();
        var peers = new JsonArray();
        foreach (var peer in telefon.StatusPeers)
        {
            var status = phoneStatus.GetValueOrDefault(peer.Id);
            var transport = status?["online"]?.GetValue<bool>() == true ? status["transport"]?.GetValue<string>() ?? "offline" : "offline";
            var bluetoothAddress = status?["bluetooth_address"]?.GetValue<string>() ?? "";
            var personal = telefon.PersonalSettings(peer.Id);
            peers.Add(new JsonObject(PhoneContactRead.GuiAvailability(status))
            {
                ["device_id"] = peer.Id,
                ["display_name"] = peer.Name,
                ["state"] = peer.State == "pair_commit_pending" ? "pair_commit_pending" : transport is "wifi" or "bluetooth" ? "online_" + transport : "offline",
                ["transport"] = transport,
                ["fingerprint"] = TelefonCrypto.Fingerprint(peer.PublicKey),
                ["contacts_fingerprint"] = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(peer.PublicKey)).ToLowerInvariant(),
                ["decision_epoch"] = peer.DecisionEpoch ?? "",
                ["last_contact_ms"] = peer.LastSeenMs,
                ["capabilities"] = new JsonObject { ["revision"] = peer.CapabilityRevision,
                    ["items"] = peer.Capabilities.DeepClone() },
                ["grants"] = new JsonObject { ["revision"] = peer.GrantRevision,
                    ["grants"] = peer.Grants.DeepClone() },
                ["local_grants"] = new JsonObject { ["grants"] = localGrants.DeepClone() },
                ["own_device"] = personal.OwnDevice,
                ["initial_skip_deletions"] = telefon.InitialSkipDeletions,
                ["custom_sync"] = telefon.CustomSettings(peer.Id),
                ["note_sync"] = telefon.NoteSettings(peer.Id),
                ["shared_sync"] = telefon.SharedPreferences(peer.Id),
                ["time_sync"] = telefon.TimeSettings(peer.Id),
                ["remote_own_device"] = personal.RemoteOwnDevice,
                ["auto_wifi"] = personal.AutoWifi,
                ["personal_sync_active_auto"] = false,
                ["personal_connection_start_ready"] = status?["personal_connection_start_ready"]?.GetValue<bool>() == true,
                ["personal_sync_last_success"] = telefon.PersonalSuccess(peer.Id),
                ["status"] = telefon.CachedDeviceStatus(peer.Id),
                ["bluetooth_enabled"] = TelefonBluetoothClient.ValidAddress(bluetoothAddress),
                ["bluetooth_address"] = bluetoothAddress,
                ["connection_error"] = ""
            });
        }
        return new JsonObject
        {
            ["enabled"] = backend["an"]?.GetValue<bool>() == true,
            ["listening"] = backend["laeuft"]?.GetValue<bool>() == true,
            ["port"] = backend["port"]?.DeepClone(),
            ["service"] = backend["dienst"]?.DeepClone(),
            ["device_id"] = backend["kennung"]?.DeepClone(),
            ["display_name"] = backend["name"]?.DeepClone(),
            ["fingerprint"] = backend["fingerabdruck"]?.DeepClone(),
            ["pairing_open"] = backend["paarungOffen"]?.DeepClone(),
            ["pairing_until_ms"] = backend["paarungBis"]?.DeepClone(),
            ["binding_conflict"] = backend["binding_conflict"]?.DeepClone(),
            ["error"] = TelefonError(backend["fehler"]?.GetValue<string>() ?? ""),
            ["peers"] = peers,
            ["desktop_features"] = telefon.DesktopFeatures(),
            ["capabilities"] = backend["capabilities"]?.DeepClone(),
            ["call_audio"] = WindowsBluetoothRadio.CallRoutingCapability(),
            ["bluetooth"] = new JsonObject { ["available"] = TelefonBluetoothSupport.Available,
                ["reason"] = TelefonBluetoothSupport.Reason,
                ["blocker"] = TelefonBluetoothSupport.Blocker, ["devices"] = bluetoothDevices },
            ["kdeconnect"] = backend["kdeconnect"]?.DeepClone()
        };
    }

    /// <summary>
    /// Ergänzt die Rückmeldung des Koordinators um den Firewallhinweis. Ohne ihn
    /// bliebe die häufigste Windows-Ursache für eine scheiternde WLAN-Verbindung
    /// in der Oberfläche unsichtbar.
    /// </summary>
    private string TelefonError(string backendError)
    {
        var hint = firewallHint;
        if (hint.Length == 0 && telefon.Enabled && !WindowsFirewall.Configured()) hint = WindowsFirewall.FirewallHint;
        if (hint.Length == 0) return backendError;
        return backendError.Length == 0 ? hint : backendError + " · " + hint;
    }

    /// <summary>
    /// Merkt sich je Telefon, ob der Bluetooth-Rückfallweg gewünscht ist und
    /// welche in Windows gekoppelte Adresse dazugehört.
    /// </summary>
    private async Task SetTelefonBluetoothAsync(JsonElement message)
    {
        var id = Text(message, "kennung");
        var enabled = Boolean(message, "an");
        var address = Text(message, "adresse");
        if (id.Length == 0) throw new InvalidDataException(T("The phone was not specified."));
        if (enabled && !TelefonBluetoothSupport.Available)
        {
            await ReportErrorAsync("telefon_bluetooth_schalten", TelefonBluetoothSupport.Blocker);
            await telefon.ReportStatusAsync();
            return;
        }
        if (enabled && address.Length == 0) throw new InvalidDataException(T("No Bluetooth address was selected."));
        await telefon.SetBluetoothPreferenceAsync(id, enabled, address);
    }

    private JsonObject ReadTelefonSettings()
    {
        try { return JsonNode.Parse(store.ReadRecoverableJson(paths.TelefonSettings, 1024 * 1024) ?? "{}") as JsonObject
                ?? throw new InvalidDataException(T("The phone settings are damaged.")); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException)
        { throw new InvalidDataException(T("The phone settings are damaged."), error); }
    }

    private async Task HandleTelefonPairingEventAsync(JsonObject message)
    {
        var id = message["kennung"]?.GetValue<string>() ?? "";
        var code = message["code"]?.GetValue<string>() ?? "";
        if (message["fertig"]?.GetValue<bool>() == true)
        {
            pendingTelefonPairingId = "";
            await form.SendAsync("App.telefonGekoppelt", new { device_id = id,
                display_name = message["name"]?.GetValue<string>() ?? "" });
        }
        else if (id.Length > 0 && code.Length > 0)
        {
            form.ShowPairingRequest();
            pendingTelefonPairingId = id;
            await form.SendAsync("App.telefonPairingCode", new { attempt_id = id, device_id = id,
                display_name = message["name"]?.GetValue<string>() ?? "",
                code, fingerprint = message["fingerabdruck"]?.GetValue<string>() ?? "",
                confirmation_required = message["confirmation_required"]?.GetValue<bool>() != false });
        }
        else await form.SendAsync("App.telefonPairingOffen", new { port = TelefonCoordinator.Port,
            seconds = message["sekunden"]?.GetValue<int>() ?? 120 });
    }

    private void ConfirmTelefonPairing(JsonElement message)
    {
        var id = Text(message, "attemptId");
        if (id.Length == 0) id = Text(message, "kennung");
        if (id.Length == 0) id = pendingTelefonPairingId;
        if (id.Length == 0) throw new InvalidOperationException(T("No phone pairing is awaiting confirmation."));
        telefon.ConfirmPairing(id, Boolean(message, "ja"));
    }

    private void CancelTelefonPairing()
    {
        if (pendingTelefonPairingId.Length > 0) telefon.ConfirmPairing(pendingTelefonPairingId, false);
        pendingTelefonPairingId = "";
    }

    private string SoleTelefonId() => telefon.Peers is [var peer] ? peer.Id :
        throw new InvalidOperationException(T("Exactly one Magnolie Notes phone must be paired."));

    private async Task DialTelefonAsync(JsonElement message)
    {
        var number = PhoneUri.Normalize(Text(message, "nummer"), Text(message, "land"));
        var peerId = SoleTelefonId();
        if (Text(message, "kennung") is { Length: > 0 } expected && expected != peerId)
            throw new InvalidOperationException(T("The phone is not paired."));
        await telefon.RequestDialAsync(peerId, number, Text(message, "clientRef"));
    }

    private async Task AnswerTelefonAsync(JsonElement message)
    {
        var peerId = Text(message, "kennung");
        await telefon.RequestAnswerAsync(peerId, Text(message, "callRef"), Text(message, "commandRef"));
    }

    private Task EndTelefonCallAsync(JsonElement message)
    {
        var revision = message.TryGetProperty("revision", out var node) && node.TryGetInt64(out var value) ? value : 0;
        return telefon.RequestEndCallAsync(Text(message, "kennung"), Text(message, "callRef"), revision,
            Text(message, "commandRef"));
    }

    private async Task SendPersonalSyncAsync(JsonElement message)
    {
        var body = Object(message, "inhalt");
        var kind = Text(message, "art");
        try { await telefon.SendPersonalSyncAsync(Text(message, "kennung"), kind, body); }
        catch (Exception error) when (kind.StartsWith("personal_sync.custom_", StringComparison.Ordinal) || TimeSyncContract.IsKind(kind))
        { throw new InvalidOperationException(T("Personal synchronization failed."), error); }
    }

    private async Task SendPersonalSyncRunAsync(JsonElement message)
    {
        var peerId = Text(message, "kennung");
        var request = Object(message, "request");
        var batchNodes = NodeArray(message, "batches");
        var batches = batchNodes.OfType<JsonObject>().Select(item => item.DeepClone().AsObject()).ToArray();
        if (batches.Length != batchNodes.Count) throw new InvalidDataException(T("A personal synchronization batch is not an object."));
        if (batches.Length == 0) throw new InvalidDataException(T("Personal synchronization batches are missing."));
        PersonalSyncContract.ValidateBody("personal_sync.request", request);
        foreach (var batch in batches) PersonalSyncContract.ValidateBody("personal_sync.batch", batch);
        if (batches.Any(batch => !telefon.NoteDirectionAllowed(peerId, request.ContainsKey("send_item") ? "personal_sync.request" : "personal_sync.batch",
            request.ContainsKey("send_item") ? request : batch, true)))
            throw new InvalidOperationException(T("Personal synchronization is not permitted on both devices."));
        var runId = request["run_id"]!.GetValue<string>();
        if (batches.Any(batch => batch["run_id"]?.GetValue<string>() != runId ||
            batch["format"]!.GetValue<int>() != request["format"]!.GetValue<int>())) throw new InvalidDataException(T("The personal synchronization run does not match."));
        var reply = batches[0]["reply"]!.GetValue<bool>();
        PersonalSyncContract.ValidateSelectedRecords(request, batches.SelectMany(batch => batch["records"]!.AsArray().OfType<JsonObject>()), complete: true, reply: reply);
        if (reply)
        {
            if (!JsonNode.DeepEquals(telefon.PersonalRunRequest(peerId, runId), request))
                throw new InvalidDataException(T("The personal synchronization run does not match."));
        }
        string recordsHash;
        try { recordsHash = PersonalSyncContract.ValidateOutgoingDirection(request, batches); }
        catch (InvalidDataException error)
        {
            throw new InvalidDataException(T("The personal synchronization run does not match."), error);
        }
        var sources = ParseAttachmentSources(NodeArray(message, "sources"));
        var descriptors = batches.SelectMany(batch => (batch["records"] as JsonArray ?? []).OfType<JsonObject>())
            .SelectMany(record => (record["value"]?["attachments"] as JsonArray ?? []).OfType<JsonObject>())
            .GroupBy(descriptor => descriptor["sha256"]!.GetValue<string>(), StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.ToArray(), StringComparer.Ordinal);
        if (!descriptors.Keys.ToHashSet(StringComparer.Ordinal).SetEquals(sources.Keys)) throw new InvalidDataException(T("The personal synchronization attachment sources are incomplete."));
        // Check every reference to the source before the initial request can be sent.
        foreach (var source in sources.Values)
        {
            var references = descriptors[source.Hash];
            if (!PersonalSyncContract.AttachmentSourceMatches(references, source.Mime, source.Data.LongLength))
                throw new InvalidDataException(T("The personal synchronization attachment identity does not match."));
            source.Descriptor = references[0].DeepClone().AsObject();
        }
        if (!reply)
        {
            await telefon.SendInitialPersonalGroupAsync(peerId, request, batches, recordsHash,
                sources.Values.Select(source => (source.Descriptor, source.Data)).ToArray());
        }
        else
        {
            foreach (var source in sources.Values)
            {
                var chunks = source.Data.Chunk(PersonalSyncContract.ChunkRaw).Select((data, index) => (index, data));
                telefon.StagePersonalAttachment(peerId, runId, true, recordsHash, source.Descriptor, "outgoing",
                    request["trigger"]?.GetValue<string>() == "auto_wifi" ? DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeMilliseconds() : DateTimeOffset.UtcNow.AddDays(1).ToUnixTimeMilliseconds(), chunks);
            }
            foreach (var batch in batches) await telefon.SendPersonalSyncAsync(peerId, "personal_sync.batch", batch);
        }
        if (message.TryGetProperty("report", out var reportNode) && reportNode.ValueKind == JsonValueKind.Object)
            await telefon.StagePersonalReportAsync(peerId, JsonNode.Parse(reportNode.GetRawText())!.AsObject());
        if (message.TryGetProperty("commit", out var commit) && commit.ValueKind == JsonValueKind.Object)
        {
            var token = PropertyText(commit, "token");
            var committed = telefon.CommitPersonalSync(peerId, PropertyText(commit, "messageId"), token, "applied");
            CompletePersonalWebCommit(token, committed);
            if (!committed) throw new InvalidOperationException(T("The personal synchronization commit could not be confirmed."));
        }
    }

    private Task IndexPersonalSyncAttachmentsAsync(JsonElement message)
    {
        var sources = ParseAttachmentSources(NodeArray(message, "sources"));
        var peerId = Text(message, "kennung"); var runId = Text(message, "runId");
        var reply = Boolean(message, "reply"); var recordsHash = Text(message, "recordsHash");
        foreach (var source in sources.Values)
        {
            var descriptor = new JsonObject { ["attachment_id"] = source.Hash, ["name"] = source.Hash,
                ["kind"] = source.Mime.StartsWith("image/", StringComparison.Ordinal) ? "image" : "pdf",
                ["mime"] = source.Mime, ["size"] = source.Data.LongLength, ["sha256"] = source.Hash };
            try
            {
                telefon.StagePersonalAttachment(peerId, runId, reply, recordsHash, descriptor, "outgoing",
                    DateTimeOffset.UtcNow.AddDays(1).ToUnixTimeMilliseconds(),
                    source.Data.Chunk(PersonalSyncContract.ChunkRaw).Select((data, index) => (index, data)));
            }
            finally { CryptographicOperations.ZeroMemory(source.Data); }
        }
        return Task.CompletedTask;
    }

    private async Task QueueScopedConnectionReplyAsync(JsonElement message)
    {
        await MutationGate.Global.WaitAsync(backgroundLifetime.Token);
        try
        {
            if (disposed || restoreInProgress || !currentPlainTextAvailable ||
                store.Read(paths.Data) != (currentEnvelope.Length != 0 ? currentEnvelope : currentPlainText))
                throw new InvalidOperationException("The native scoped connection reply book is unavailable.");
            var batches = NodeArray(message, "batches")
                .Select(value => value as JsonObject ?? throw new InvalidDataException("Invalid scoped connection reply batch.")).ToArray();
            await telefon.QueueScopedConnectionReplyAsync(Text(message, "kennung"), Text(message, "messageId"),
                Text(message, "token"), batches, Integer(message, "conflicts"), Integer(message, "oversized"), backgroundLifetime.Token, currentPlainText);
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task PrepareScopedConnectionStartAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        JsonObject? plan = null;
        await MutationGate.Global.WaitAsync(backgroundLifetime.Token);
        try
        {
            if (!disposed && !restoreInProgress && currentPlainTextAvailable &&
                store.Read(paths.Data) == (currentEnvelope.Length != 0 ? currentEnvelope : currentPlainText))
                plan = await telefon.PrepareScopedConnectionStartAsync(Text(message, "kennung"), Text(message, "fingerprint"), backgroundLifetime.Token);
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or IOException) { }
        finally { MutationGate.Global.Release(); }
        await form.SendAsync("App.personalConnectionStartPlan", new { requestId, plan });
    }

    private async Task StageScopedConnectionStartAsync(JsonElement message)
    {
        await MutationGate.Global.WaitAsync(backgroundLifetime.Token);
        try
        {
            if (disposed || restoreInProgress || !currentPlainTextAvailable ||
                store.Read(paths.Data) != (currentEnvelope.Length != 0 ? currentEnvelope : currentPlainText))
                throw new InvalidOperationException("The native connection start document is unavailable.");
            var batches = NodeArray(message, "batches")
                .Select(value => value as JsonObject ?? throw new InvalidDataException("Invalid initial connection batch.")).ToArray();
            await telefon.StageScopedConnectionStartAsync(Text(message, "kennung"), Text(message, "token"), Text(message, "sha256"),
                Object(message, "request"), batches, currentPlainText, backgroundLifetime.Token);
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task CommitPersonalSyncAsync(JsonElement message)
    {
        var token = Text(message, "token");
        var success = Boolean(message, "erfolgreich");
        var outcome = message.TryGetProperty("outcome", out var result) && result.ValueKind == JsonValueKind.String
            ? result.GetString() ?? "invalid" : success ? "applied" : "invalid";
        var committed = telefon.CommitPersonalSync(Text(message, "kennung"), Text(message, "messageId"), token, outcome);
        CompletePersonalWebCommit(token, committed);
        if (!committed && success)
            await form.SendAsync("App.personalSyncFehler", new { fehler = T("The permanent personal synchronization commit was rejected.") });
    }

    private void CompletePersonalWebCommit(string token, bool committed)
    {
        TaskCompletionSource<bool>? completion;
        lock (personalSyncGate)
        {
            personalUiPending.Remove(token);
            completion = personalSyncWebCommits.Remove(token, out var pending) ? pending.Completion : null;
        }
        completion?.TrySetResult(committed);
    }

    private async Task HandlePersonalSyncEventAsync(JsonObject message)
    {
        lock (personalSyncGate) if (restoreInProgress) throw new OperationCanceledException();
        var peerId = message["device_id"]?.GetValue<string>() ?? "";
        var kind = message["kind"]?.GetValue<string>() ?? "";
        var body = message["body"] as JsonObject ?? new JsonObject();
        var scopeContext = telefon.ScopedEventContext(peerId, kind, body);
        if (message.ContainsKey("content_scope") && (scopeContext is null ||
            !JsonNode.DeepEquals(message["content_scope"], scopeContext["content_scope"]) ||
            !JsonNode.DeepEquals(message["content_scope_fingerprint"], scopeContext["content_scope_fingerprint"])))
            throw new InvalidOperationException("Scoped event changed before delivery to the UI.");
        if (scopeContext is not null) foreach (var (field, value) in scopeContext) message[field] = value!.DeepClone();
        if (kind == "personal_sync.request")
        {
            lock (personalSyncGate) personalSyncRequests[PersonalRunKey(peerId, body["run_id"]!.GetValue<string>())] = body.DeepClone().AsObject();
            await form.SendAsync("App.personalSync", message);
            return;
        }
        if (kind == "personal_sync.attachment_chunk") return;
        if (kind == "personal_sync.attachment_request")
        {
            await RespondToAttachmentRequestAsync(peerId, body);
            return;
        }
        if (kind is "personal_sync.attachment_result") return;
        if (kind == "personal_sync.batch")
        {
            var runId = body["run_id"]!.GetValue<string>();
            JsonObject? request;
            lock (personalSyncGate) personalSyncRequests.TryGetValue(PersonalRunKey(peerId, runId), out request);
            request ??= telefon.PersonalRunRequest(peerId, runId);
            if (request is null || body["format"]?.GetValue<int>() != request["format"]!.GetValue<int>())
                throw new InvalidDataException(T("The personal synchronization run does not match."));
            body["requested_modules"] = request?["modules"]?.DeepClone() ?? new JsonArray();
            if (request?["send_item"] is JsonObject selected) body["send_item"] = selected.DeepClone();
            body["trigger"] = request?["trigger"]?.DeepClone();
            if (body["format"]?.GetValue<int>() >= 2) body["attachment_data"] = BuildAttachmentData(peerId, body);
            var token = message["commit_token"]?.GetValue<string>() ?? throw new InvalidDataException(T("The personal synchronization commit token is missing."));
            var completion = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            lock (personalSyncGate)
            {
                if (restoreInProgress) throw new OperationCanceledException();
                personalUiPending.Add(token); personalSyncWebCommits[token] = (peerId, completion);
            }
            await form.SendAsync("App.personalSync", message);
            bool committed;
            try { committed = await completion.Task.WaitAsync(TimeSpan.FromSeconds(30)); }
            finally { lock (personalSyncGate) if (completion.Task.IsCompleted) personalSyncWebCommits.Remove(token); }
            if (!committed) throw new InvalidDataException(T("The personal synchronization batch was not saved permanently."));
            return;
        }
        if (kind is "personal_sync.deletion_proposals" or "personal_sync.deletion_decision")
        {
            var token = message["commit_token"]?.GetValue<string>() ?? throw new InvalidDataException();
            var completion = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            lock (personalSyncGate)
            {
                if (restoreInProgress) throw new OperationCanceledException();
                personalUiPending.Add(token); personalSyncWebCommits[token] = (peerId, completion);
            }
            await form.SendAsync("App.personalSync", message);
            try { await completion.Task.WaitAsync(TimeSpan.FromSeconds(30)); }
            finally { lock (personalSyncGate) if (completion.Task.IsCompleted) personalSyncWebCommits.Remove(token); }
            return;
        }
        await form.SendAsync("App.personalSync", message);
    }

    private Dictionary<string, PersonalAttachmentSource> ParseAttachmentSources(JsonArray values)
    {
        if (values.Count > 64) throw new InvalidDataException(T("There are too many personal synchronization attachments."));
        var result = new Dictionary<string, PersonalAttachmentSource>(StringComparer.Ordinal);
        foreach (var node in values.OfType<JsonObject>())
        {
            var claimed = node["sha256"]?.GetValue<string>() ?? "";
            var decoded = PersonalSyncContract.DecodeDataUrl(node["data"]?.GetValue<string>() ?? "");
            var actual = Convert.ToHexString(SHA256.HashData(decoded.Data)).ToLowerInvariant();
            if (claimed != actual || !result.TryAdd(claimed, new PersonalAttachmentSource(claimed, decoded.Mime, decoded.Data)))
                throw new InvalidDataException(T("A personal synchronization attachment hash is invalid or duplicated."));
        }
        if (result.Count != values.Count) throw new InvalidDataException(T("A personal synchronization attachment source is not an object."));
        return result;
    }

    private async Task SendAttachmentChunksAsync(string peerId, string runId, bool reply, string recordsHash,
        PersonalAttachmentSource source, IReadOnlyList<(int Start, int End)>? ranges = null)
    {
        var data = telefon.ReadPersonalAttachment(peerId, runId, reply, recordsHash, source.Hash, "outgoing", "wifi");
        try
        {
            var total = (data.Length + PersonalSyncContract.ChunkRaw - 1) / PersonalSyncContract.ChunkRaw;
            ranges ??= [(0, total)];
            foreach (var (start, end) in ranges)
                for (var index = start; index < end; index++)
                {
                    if (index < 0 || index >= total) throw new InvalidDataException(T("The attachment range is invalid."));
                    var offset = index * PersonalSyncContract.ChunkRaw;
                    var count = Math.Min(PersonalSyncContract.ChunkRaw, data.Length - offset);
                    var body = new JsonObject { ["format"] = 2, ["run_id"] = runId, ["reply"] = reply,
                        ["records_hash"] = recordsHash, ["sha256"] = source.Hash, ["index"] = index,
                        ["data"] = Convert.ToBase64String(data, offset, count) };
                    await telefon.SendPersonalSyncAsync(peerId, "personal_sync.attachment_chunk", body);
                }
        }
        finally { CryptographicOperations.ZeroMemory(data); }
    }

    private JsonObject BuildAttachmentData(string peerId, JsonObject body)
    {
        var result = new JsonObject();
        foreach (var record in (body["records"] as JsonArray ?? []).OfType<JsonObject>())
            foreach (var descriptor in (record["value"]?["attachments"] as JsonArray ?? []).OfType<JsonObject>())
            {
                PersonalSyncContract.ValidateAttachmentDescriptor(descriptor);
                var hash = descriptor["sha256"]!.GetValue<string>();
                if (result.ContainsKey(hash)) continue;
                var runId = body["run_id"]!.GetValue<string>(); var reply = body["reply"]!.GetValue<bool>();
                var recordsHash = body["records_hash"]!.GetValue<string>();
                var bytes = telefon.ReadPersonalAttachment(peerId, runId, reply, recordsHash, hash, "incoming", "wifi");
                try { result[hash] = $"data:{descriptor["mime"]!.GetValue<string>()};base64,{Convert.ToBase64String(bytes)}"; }
                finally { CryptographicOperations.ZeroMemory(bytes); }
            }
        return result;
    }

    private async Task RespondToAttachmentRequestAsync(string peerId, JsonObject body)
    {
        PersonalSyncContract.ValidateBody("personal_sync.attachment_request", body);
        foreach (var want in body["wants"]!.AsArray().OfType<JsonObject>())
        {
            var hash = want["sha256"]!.GetValue<string>();
            if (telefon.MissingPersonalAttachmentRanges(peerId, body["run_id"]!.GetValue<string>(),
                body["reply"]!.GetValue<bool>(), body["records_hash"]!.GetValue<string>(), hash, "outgoing").Count != 0)
                throw new InvalidDataException(T("The personal synchronization attachment source is incomplete."));
            var source = new PersonalAttachmentSource(hash, "", [], null);
            var ranges = want["ranges"]!.AsArray().OfType<JsonArray>().Select(range =>
                (range[0]!.GetValue<int>(), range[1]!.GetValue<int>())).ToArray();
            await SendAttachmentChunksAsync(peerId, body["run_id"]!.GetValue<string>(), body["reply"]!.GetValue<bool>(),
                body["records_hash"]!.GetValue<string>(), source, ranges);
        }
    }

    private static JsonObject Object(JsonElement parent, string name) => parent.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Object
        ? JsonNode.Parse(value.GetRawText())!.AsObject() : throw new InvalidDataException($"{name} fehlt.");
    private static JsonArray NodeArray(JsonElement parent, string name) => parent.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Array
        ? JsonNode.Parse(value.GetRawText())!.AsArray() : new JsonArray();
    private static string PersonalRunKey(string peerId, string runId) => peerId + "\0" + runId;
    private void ClearPersonalSyncRuntime()
    {
        lock (personalSyncGate)
        {
            foreach (var pending in personalSyncWebCommits.Values) pending.Completion.TrySetCanceled();
            personalSyncRequests.Clear(); personalSyncWebCommits.Clear();
        }
    }

    private void ClearPersonalSyncRuntime(string peerId)
    {
        lock (personalSyncGate)
        {
            foreach (var key in personalSyncRequests.Keys.Where(key => key.StartsWith(peerId + "\0", StringComparison.Ordinal)).ToArray()) personalSyncRequests.Remove(key);
            foreach (var token in personalSyncWebCommits.Where(item => item.Value.PeerId == peerId).Select(item => item.Key).ToArray())
                if (personalSyncWebCommits.Remove(token, out var pending)) pending.Completion.TrySetCanceled();
        }
    }

    private sealed record PersonalAttachmentSource(string Hash, string Mime, byte[] Data, JsonObject? InitialDescriptor = null)
    {
        internal JsonObject Descriptor { get; set; } = InitialDescriptor ?? new JsonObject();
    }
}
