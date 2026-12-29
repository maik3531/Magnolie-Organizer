using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Runtime.InteropServices;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;

namespace MagnolieOrganizer.Windows;

internal sealed record ManagedAccountState(JsonObject Raw, JsonObject Public, string Revision, JsonObject Display);
internal sealed record ManagedAccountReceipt(ManagedAccountState State, bool Accepted, bool Verified);

// One GUI/MCP lane around the existing managed-runtime account operations.
internal sealed class ManagedAccountOperations
{
    private readonly SemaphoreSlim gate = new(1, 1);
    private readonly Func<bool> enabled;
    private readonly Func<CancellationToken, Task> ensure;
    private readonly Func<JsonObject, CancellationToken, Task<JsonObject>> call;
    private readonly Func<string, string, CancellationToken, Task<JsonObject>> begin;
    // Only the GUI which started this attempt may receive its terminal event.
    // Access under gate. Neither the correlation ID nor the event is inventory.
    private string? displayAttempt;
    private static string? Attempt(JsonObject reply) =>
        reply["attempt"] is JsonValue value && value.TryGetValue<string>(out var id) &&
        id is { Length: 36 } && Guid.TryParseExact(id, "D", out var guid) && guid != Guid.Empty ? id : null;

    private void ObserveLogin(ManagedAccountState state)
    {
        var expected = displayAttempt;
        displayAttempt = null;
        if (expected is null || state.Raw["microsoft"]?["login"] is not JsonObject login ||
            Attempt(login) != expected || state.Display["microsoft"] is not JsonObject microsoft ||
            microsoft["ready"]?.GetValue<bool>() != true ||
            state.Raw["google"]?["pending"] is not JsonValue google || !google.TryGetValue<bool>(out var busy) || busy ||
            login["pending"] is not JsonValue pending || !pending.TryGetValue<bool>(out var running) ||
            login["error"] is not JsonValue error || !error.TryGetValue<bool>(out var failed) || failed ||
            login["cancelled"] is not JsonValue flag || !flag.TryGetValue<bool>(out var cancelled)) return;
        if (running)
        {
            if (!cancelled) displayAttempt = expected;
            return;
        }
        if (cancelled) microsoft["login"]!["cancelled"] = true;
    }

    private readonly Func<bool> permitted;
    internal ManagedAccountOperations(Func<bool>? permitted = null) : this(() => ManagedInternetAccounts.Enabled,
        token => ManagedInternetAccounts.EnsureStartedAsync(token),
        (request, token) => ThunderbirdBridge.CallAsync(request, token, managed: true), ManagedInternetAccounts.BeginSignInAsync, permitted)
    {
        manualEnsure = (token, current) => ManagedInternetAccounts.EnsureStartedAsync(token, manual: current);
    }
    private readonly Func<CancellationToken, Func<bool>, Task>? manualEnsure;
    internal ManagedAccountOperations(Func<bool> enabled, Func<CancellationToken, Task> ensure,
        Func<JsonObject, CancellationToken, Task<JsonObject>> call, Func<string, string, CancellationToken, Task<JsonObject>> begin, Func<bool>? permitted = null)
    { this.enabled = enabled; this.ensure = ensure; this.call = call; this.begin = begin; this.permitted = permitted ?? (() => true); }

    internal async Task<ManagedAccountReceipt> ExecuteAsync(string action, string provider, string account, string email, string name,
        string? expectedRevision, CancellationToken token, bool forDisplay = false, Func<bool>? displayCurrent = null, bool manualRead = false)
    {
        if (action is not ("read" or "sign_in" or "rename" or "remove" or "edit")) throw new InvalidDataException();
        await gate.WaitAsync(token).ConfigureAwait(false);
        try
        {
            var before = await ReadAsync(token, manualRead && action == "read"
                ? () => permitted() && (displayCurrent?.Invoke() ?? true) : null).ConfigureAwait(false);
            if (expectedRevision is not null && expectedRevision != before.Revision) throw new InvalidOperationException("conflict");
            if (action == "read")
            {
                if (forDisplay && (displayCurrent?.Invoke() ?? true)) ObserveLogin(before);
                return new(before, false, false);
            }
            string? started = null;
            if (before.Public["google_pending"]!.GetValue<bool>() || before.Public["microsoft_pending"]!.GetValue<bool>()) throw new InvalidOperationException("native_busy");
            token.ThrowIfCancellationRequested();
            if (!permitted()) throw new OperationCanceledException(token);
            if (action == "sign_in")
            {
                if (provider is not ("google" or "personal-ms" or "office365") || email.Length > 254 || email.Any(char.IsControl) || !email.Contains('@')) throw new InvalidDataException();
                displayAttempt = null;
                var reply = await begin(provider, email, token).ConfigureAwait(false);
                if (forDisplay && provider != "google") started = Attempt(reply);
            }
            else
            {
                if (provider is not ("google" or "microsoft") || account.Length is < 1 or > 254 ||
                    action == "rename" && (string.IsNullOrWhiteSpace(name) || name.Length > 254)) throw new InvalidDataException();
                if (!before.Public["accounts"]!.AsArray().OfType<JsonObject>().Any(item =>
                    item["provider"]!.GetValue<string>() == provider && item["id"]!.GetValue<string>() == account)) throw new InvalidOperationException("not_found");
                if (action is "rename" or "remove") RequireInventory(before, provider);
                await ensure(token).ConfigureAwait(false);
                token.ThrowIfCancellationRequested();
                if (!permitted()) throw new OperationCanceledException(token);
                displayAttempt = null;
                var reply = await call(new() { ["op"] = "manage-account", ["provider"] = provider, ["action"] = action, ["accountId"] = account, ["name"] = name }, token).ConfigureAwait(false);
                if (forDisplay && action == "edit" && provider == "microsoft") started = Attempt(reply);
            }
            var after = await ReadAsync(token).ConfigureAwait(false);
            if (started is not null)
            {
                displayAttempt = started;
                ObserveLogin(after);
            }
            var verified = false;
            if (action is "rename" or "remove")
            {
                RequireInventory(after, provider);
                var expected = Inventory(before)
                    .Where(row => action != "remove" || row.Provider != provider || row.Id != account)
                    .Select(row => row.Provider == provider && row.Id == account
                        ? (row.Provider, row.Id, name, row.Enabled) : row);
                verified = expected.SequenceEqual(Inventory(after));
                if (!verified) throw new InvalidDataException("The account change could not be verified.");
            }
            return new(after, true, verified);
        }
        finally { gate.Release(); }
    }

    private static void RequireInventory(ManagedAccountState state, string provider)
    {
        static string RequiredText(JsonNode? node) =>
            node is JsonValue value && value.TryGetValue<string>(out var text) && !string.IsNullOrWhiteSpace(text)
                ? text : throw new InvalidDataException();

        if (state.Raw[provider] is not JsonObject source || source["accounts"] is not JsonArray accounts)
            throw new InvalidDataException();
        var rows = accounts;
        if (provider == "google")
        {
            if (source["details"] is not JsonArray details || details.Count != accounts.Count)
                throw new InvalidDataException();
            rows = details;
        }
        else if (source["protocol"] is not JsonValue protocol || !protocol.TryGetValue<int>(out var version) || version != 1 ||
            source["ready"] is not JsonValue ready || !ready.TryGetValue<bool>(out var connected) || !connected)
            throw new InvalidDataException();

        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var node in rows)
        {
            if (node is not JsonObject row || !ids.Add(RequiredText(row["id"])) ||
                row["enabled"] is not JsonValue enabled || !enabled.TryGetValue<bool>(out _))
                throw new InvalidDataException();
            RequiredText(row["name"]);
        }
        if (provider == "google" && accounts.Any(id => !ids.Remove(RequiredText(id))))
            throw new InvalidDataException();
    }

    // Project sorts by provider and ID. Error and sync state may change independently.
    private static IEnumerable<(string Provider, string Id, string Name, bool Enabled)> Inventory(ManagedAccountState state) =>
        state.Public["accounts"]!.AsArray().Select(row => (row!["provider"]!.GetValue<string>(),
            row!["id"]!.GetValue<string>(), row!["name"]!.GetValue<string>(), row!["enabled"]!.GetValue<bool>()));

    private async Task<ManagedAccountState> ReadAsync(CancellationToken token, Func<bool>? current = null)
    {
        JsonObject raw;
        if (!enabled()) raw = new() { ["bereit"] = false };
        else
        {
            if (current is not null && manualEnsure is not null)
                await manualEnsure(token, current).ConfigureAwait(false);
            else await ensure(token).ConfigureAwait(false);
            raw = await call(new() { ["op"] = "status" }, token).ConfigureAwait(false);
            raw["bereit"] = true;
        }
        return Project(raw);
    }
    internal static ManagedAccountState Project(JsonObject raw)
    {
        static bool Error(JsonNode? node) => node is not null && node.ToJsonString() is not ("null" or "false" or "0" or "\"\"");
        static string Text(JsonNode? node) { var value = node?.GetValue<string>() ?? ""; return value.Length <= 254 ? value : throw new InvalidDataException(); }
        var ready = raw["bereit"]?.GetValue<bool>() == true;
        var accounts = new List<JsonObject>();
        if (ready)
        {
            var google = raw["google"]?["accounts"]?.AsArray() ?? throw new InvalidDataException();
            var microsoft = raw["microsoft"]?["accounts"]?.AsArray() ?? throw new InvalidDataException();
            if (google.Count + microsoft.Count > 1000) throw new InvalidDataException();
            foreach (var item in google)
            {
                var id = Text(item);
                var detail = raw["google"]?["details"]?.AsArray().OfType<JsonObject>().FirstOrDefault(value => Text(value["id"]) == id);
                accounts.Add(new() { ["provider"] = "google", ["id"] = id, ["name"] = Text(detail?["name"]) is { Length: > 0 } name ? name : id,
                    ["enabled"] = detail?["enabled"]?.GetValue<bool>() != false, ["error_present"] = Error(detail?["error"]) });
            }
            foreach (var node in microsoft)
            {
                var item = node as JsonObject ?? throw new InvalidDataException();
                accounts.Add(new() { ["provider"] = "microsoft", ["id"] = Text(item["id"]), ["name"] = Text(item["name"]),
                    ["enabled"] = item["enabled"]?.GetValue<bool>() == true, ["error_present"] = Error(item["error"]) });
            }
        }
        if (accounts.Count > 1000 || accounts.Any(item => item["id"]!.GetValue<string>().Length == 0) ||
            accounts.Select(item => (item["provider"]!.GetValue<string>(), item["id"]!.GetValue<string>())).Distinct().Count() != accounts.Count) throw new InvalidDataException();
        var content = new JsonObject { ["ready"] = ready, ["google_pending"] = raw["google"]?["pending"]?.GetValue<bool>() == true,
            ["microsoft_pending"] = raw["microsoft"]?["login"]?["pending"]?.GetValue<bool>() == true,
            ["error_present"] = Error(raw["google"]?["error"]) || Error(raw["microsoft"]?["login"]?["error"]),
            ["google_tasks_available"] = JsonValue.Create(raw["google"]?["tasks"]?["available"]?.GetValue<bool>()),
            ["microsoft_tasks_available"] = JsonValue.Create(raw["microsoft"]?["tasks"]?["available"]?.GetValue<bool>()),
            ["accounts"] = new JsonArray(accounts.OrderBy(item => item["provider"]!.GetValue<string>(), StringComparer.Ordinal)
                .ThenBy(item => item["id"]!.GetValue<string>(), StringComparer.Ordinal).Select(item => (JsonNode)item).ToArray()) };
        var revision = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(content.ToJsonString()))).ToLowerInvariant();
        var display = new JsonObject { ["bereit"] = ready };
        if (ready)
        {
            if (raw["thunderbirdOffline"] is JsonValue mode && mode.TryGetValue<bool>(out var offline) && offline)
                display["thunderbirdOffline"] = true;
            // The WebView uses enabled && !error for Microsoft. Keep provider order,
            // and keep readiness out of the MCP revision and mutation inventory.
            var msReady = raw["microsoft"]?["protocol"] is JsonValue protocol && protocol.TryGetValue<int>(out var version) && version == 1 &&
                raw["microsoft"]?["ready"] is JsonValue value && value.TryGetValue<bool>(out var connected) && connected;
            var ids = new JsonArray();
            var details = new JsonArray();
            var microsoftRows = new JsonArray();
            foreach (var row in accounts)
            {
                var googleRow = row["provider"]!.GetValue<string>() == "google";
                var id = row["id"]!.GetValue<string>();
                if (googleRow) ids.Add(id);
                (googleRow ? details : microsoftRows).Add(new JsonObject
                {
                    ["id"] = id, ["name"] = row["name"]!.GetValue<string>(),
                    ["enabled"] = (googleRow || msReady) && row["enabled"]!.GetValue<bool>(),
                    ["error"] = row["error_present"]!.GetValue<bool>()
                });
            }
            display["google"] = new JsonObject
            {
                ["accounts"] = ids, ["details"] = details,
                ["pending"] = content["google_pending"]!.GetValue<bool>(), ["error"] = Error(raw["google"]?["error"]),
                ["tasks"] = new JsonObject { ["available"] = content["google_tasks_available"]?.DeepClone() }
            };
            display["microsoft"] = new JsonObject
            {
                ["accounts"] = microsoftRows, ["ready"] = msReady,
                ["login"] = new JsonObject { ["pending"] = content["microsoft_pending"]!.GetValue<bool>(),
                    ["error"] = Error(raw["microsoft"]?["login"]?["error"]) },
                ["tasks"] = new JsonObject { ["available"] = content["microsoft_tasks_available"]?.DeepClone() }
            };
        }
        return new(raw, content, revision, display);
    }
}

internal static class ManagedInternetAccounts
{
    internal static string Profile => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Magnolie Internet Accounts", "profile");
    internal static string Runtime => Path.Combine(AppContext.BaseDirectory, "account-runtime");
    internal static bool Enabled => File.Exists(Path.Combine(Profile, "magnolie-managed.json"));
    private static readonly SemaphoreSlim StartGate = new(1, 1);
    // Access only under StartGate. A launcher's exit is not the child's exit.
    internal sealed class ReadRequiredException : IOException { }
    private static readonly HelperOwner Owner = new();

    internal sealed class HelperOwner
    {
        internal Process? Target { get; private set; }
        internal string? ProfileName { get; private set; }
        internal string? Launch { get; private set; }
        internal bool Pending { get; private set; }
        internal bool Stopping { get; private set; }
        private string? refusedTicket;
        private string? stopLaunch;

        internal JsonObject ReadRequest(string profile, Func<bool>? manual)
        {
            var request = new JsonObject { ["op"] = "environment" };
            if (!Stopping) return request;
            if (manual?.Invoke() != true || Target is null || Target.HasExited || Pending ||
                refusedTicket is null || !string.Equals(ProfileName, profile, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Shutdown unresolved.");
            request["purpose"] = "resume-read";
            request["previousTicket"] = refusedTicket;
            request["expectedPid"] = Target.Id;
            request["profile"] = ProfileName;
            return request;
        }

        internal void AcceptRead(JsonObject reply, string profile, Func<bool>? manual)
        {
            if (!Stopping)
            {
                Bind(reply, profile, shutdown: false);
                return;
            }
            // CallAsync has already correlated version, id and ok. Never adopt a
            // process, or drop the outstanding ticket, on an incomplete read.
            if (manual?.Invoke() != true || Pending || Target is null || Target.HasExited ||
                !string.Equals(ProfileName, profile, StringComparison.OrdinalIgnoreCase) ||
                reply["managed"]?.GetValue<bool>() != true || !HelperReady(reply) ||
                reply["profile"]?.GetValue<string>() is not { Length: > 0 } path ||
                !string.Equals(ProfilePath(path), profile, StringComparison.OrdinalIgnoreCase) ||
                reply["pid"]?.GetValue<int>() != Target.Id ||
                reply["launch"]?.GetValue<string>() != stopLaunch ||
                refusedTicket is null || reply["refusedTicket"]?.GetValue<string>() != refusedTicket ||
                reply["refused"]?.GetValue<bool>() != true)
                throw new InvalidDataException("Missing shutdown refusal.");
            Stopping = false;
            refusedTicket = stopLaunch = null;
        }

        internal void Started(Process launcher, string profile, string launch)
        {
            Target = launcher;
            ProfileName = profile;
            Launch = launch;
            Pending = true;
        }

        internal bool ReleaseExited()
        {
            if (Target is null || Pending || !Target.HasExited) return false;
            Target.Dispose();
            Target = null;
            ProfileName = Launch = refusedTicket = stopLaunch = null;
            Stopping = false;
            return true;
        }

        internal Process Bind(JsonObject reply, string profile, bool shutdown)
        {
            if ((!shutdown && Stopping) ||
                (ProfileName is not null && !string.Equals(ProfileName, profile, StringComparison.OrdinalIgnoreCase)) ||
                reply["managed"]?.GetValue<bool>() != true ||
                reply["profile"]?.GetValue<string>() is not { Length: > 0 } path ||
                !string.Equals(ProfilePath(path), profile, StringComparison.OrdinalIgnoreCase) ||
                reply["pid"]?.GetValue<int>() is not int pid || pid <= 0 ||
                (Launch is not null && reply["launch"]?.GetValue<string>() != Launch) ||
                (!Pending && Target is not null && Target.Id != pid))
                throw new InvalidDataException("Unexpected account helper identity.");

            var old = Target;
            if (old is null || old.Id != pid)
            {
                var candidate = Process.GetProcessById(pid);
                try
                {
                    // Pin the process object before relying on its exit state.
                    _ = candidate.Handle;
                    if (candidate.HasExited) throw new InvalidDataException("Account helper exited.");
                }
                catch { candidate.Dispose(); throw; }
                Target = candidate;
                old?.Dispose();
            }
            else if (old.HasExited) throw new InvalidDataException("Account helper exited.");
            ProfileName = profile;
            Pending = false;
            return Target!;
        }

        internal async Task<JsonObject> ReadShutdownAsync(string profile, CancellationToken token,
            Func<JsonObject, CancellationToken, Task<JsonObject>> probe)
        {
            // StartGate holds the same owner throughout. The launcher may
            // already have exited while its child is still opening the pipe.
            var pending = token.CanBeCanceled && Pending && !Stopping && Target is not null &&
                string.Equals(ProfileName, profile, StringComparison.OrdinalIgnoreCase) &&
                Guid.TryParseExact(Launch, "N", out var launch) && launch != Guid.Empty;
            while (true)
            {
                token.ThrowIfCancellationRequested();
                try
                {
                    return await probe(new JsonObject { ["op"] = "environment", ["purpose"] = "shutdown" },
                        token).ConfigureAwait(false);
                }
                catch (ThunderbirdBridge.ShutdownConnectTimeout) when (pending)
                {
                    await Task.Delay(100, token).ConfigureAwait(false);
                }
            }
        }

        internal async Task<bool> SendStopAsync(JsonObject reply, string profile, CancellationToken token,
            Func<JsonObject, CancellationToken, Task> send)
        {
            token.ThrowIfCancellationRequested();
            var target = Bind(reply, profile, shutdown: true);
            var request = ShutdownRequest(reply, profile, target.Id, null);
            if (request is null) return false;
            token.ThrowIfCancellationRequested();
            if (ReleaseExited()) return true;
            // A lost response cannot distinguish delayed dispatch from rejection.
            stopLaunch = reply["launch"]?.GetValue<string>();
            refusedTicket = request["ticket"]!.GetValue<string>();
            Stopping = true;
            await send(request, token).ConfigureAwait(false);
            await target.WaitForExitAsync(token).ConfigureAwait(false);
            return ReleaseExited();
        }
    }

    private static string? failedProfile;
    private static DateTimeOffset nextStartAttempt;

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(nint window, out uint process);
    [DllImport("user32.dll")]
    private static extern bool ShowWindow(nint window, int command);
    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(nint window);

    internal static int MailWindows(JsonObject environment, bool hide)
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException();
        var pid = environment["pid"]!.GetValue<int>();
        var visible = 0;
        foreach (var item in environment["mailWindows"]?.AsArray() ?? [])
        {
            var text = item!.GetValue<string>();
            if (text.StartsWith("0x", StringComparison.OrdinalIgnoreCase)) text = text[2..];
            if (!long.TryParse(text, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var value)) throw new InvalidDataException();
            var window = (nint)value;
            GetWindowThreadProcessId(window, out var owner);
            if (owner != pid) throw new InvalidDataException("Mail window does not belong to the account helper.");
            if (hide) ShowWindow(window, 0);
            if (IsWindowVisible(window)) visible++;
        }
        return visible;
    }

    private static string ProfilePath(string path) =>
        Path.TrimEndingDirectorySeparator(Path.GetFullPath(path));

    private static FileStream ReserveProfile(string profile)
    {
        var parent = Directory.GetParent(profile) ?? throw new InvalidDataException("Invalid profile root.");
        for (DirectoryInfo? directory = parent; directory is not null; directory = directory.Parent)
            if (ExistingAttributes(directory.FullName) is { } attributes &&
                (attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                throw new InvalidDataException("Invalid account profile parent.");
        parent.Create();
        var path = Path.Combine(parent.FullName, ".magnolie-" + Path.GetFileName(profile).ToUpperInvariant() + ".start.lock");
        if (ExistingAttributes(path) is { } existing &&
            (existing & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
            throw new InvalidDataException("Invalid account profile reservation.");
        // Only the open handle denotes ownership. Never truncate or unlink the shared name.
        var reservation = File.Open(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        try
        {
            ExtensionTarget.CheckHandle(reservation);
            return reservation;
        }
        catch { reservation.Dispose(); throw; }
    }

    private static void RequireIdleProfile(string profile)
    {
        if (ProfileIsLocked(profile))
            throw new IOException("The account helper profile is in use; another helper will not be launched.");
    }

    internal static void PrepareProfile(string profile, string runtime, string bridgeXpi, string language) =>
        PrepareIsolatedProfile(profile, runtime, bridgeXpi, language, null);

    internal static void PrepareProfileForBuild(string profile, string runtime, string bridgeXpi, string language,
        Version runtimeVersion) =>
        PrepareIsolatedProfile(profile, runtime, bridgeXpi, language,
            runtimeVersion ?? throw new ArgumentNullException(nameof(runtimeVersion)));

    internal enum SetupStep
    {
        DirectoryCreated, ExtensionsCreated, SyncWritten, EasWritten, BridgeWritten,
        PreferencesFlushed, PreferencesPublished, MarkerFlushed, MarkerPublished, ProfilePublished
    }

    internal static void PrepareIsolatedProfile(string profile, string runtime, string bridgeXpi, string language,
        Version? runtimeVersion, Action<SetupStep>? checkpoint = null)
    {
        profile = ProfilePath(profile);
        using var reservation = ReserveProfile(profile);
        PrepareReservedProfile(profile, runtime, bridgeXpi, language, runtimeVersion, checkpoint);
    }

    private const string SyncId = "tbsync@jobisoft.de", EasId = "eas4tbsync@jobisoft.de";
    private const string ProfileMarker = "magnolie-managed.json";

    private static void RequireDirectory(string path)
    {
        if ((File.GetAttributes(path) & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device))
            != FileAttributes.Directory) throw new InvalidDataException("Invalid account profile directory.");
    }

    private static void VerifyMarker(string profile, string? expected = null)
    {
        RequireDirectory(profile);
        var path = Path.Combine(profile, ProfileMarker);
        if (ExistingAttributes(path) is not { } flags ||
            (flags & (FileAttributes.Directory | FileAttributes.Device | FileAttributes.ReparsePoint)) != 0)
            throw new InvalidDataException("Refusing to reconfigure a profile not owned by Magnolie.");
        using var file = File.OpenRead(path);
        ExtensionTarget.CheckHandle(file);
        using var reader = new StreamReader(file);
        var text = reader.ReadToEnd();
        if ((expected is not null && text != expected) || JsonNode.Parse(text)?["schema"]?.GetValue<int>() != 1)
            throw new InvalidDataException("Unknown account profile format.");
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    private static extern bool CreateDirectoryW(string path, IntPtr security);

    [DllImport("libc", EntryPoint = "mkdir", SetLastError = true)]
    private static extern int MakeDirectory(string path, uint mode);

    // Directory.CreateDirectory silently accepts an existing directory. Never adopt
    // one, even if it is empty or looks like debris from one of our own attempts.
    private static void CreateNewDirectory(string path)
    {
        const uint ownerOnly = 0x1C0; // 0700
        if (OperatingSystem.IsWindows() ? !CreateDirectoryW(path, IntPtr.Zero) : MakeDirectory(path, ownerOnly) != 0)
            throw new IOException("Cannot reserve account directory.", new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error()));
        RequireDirectory(path);
    }

    private static void PrepareReservedProfile(string profile, string runtime, string bridgeXpi, string language,
        Version? runtimeVersion, Action<SetupStep>? checkpoint = null)
    {
        var fresh = ExistingAttributes(profile) is null;
        if (!fresh) VerifyMarker(profile);
        RequireIdleProfile(profile);
        foreach (var file in new[] { "thunderbird.exe", "runtime.json",
            "magnolie-extensions/tbsync@jobisoft.de.xpi", "magnolie-extensions/eas4tbsync@jobisoft.de.xpi" })
            if (!File.Exists(Path.Combine(runtime, file))) throw new FileNotFoundException("The packaged account helper is incomplete.");
        // Keep the validated sources open through staging; never reopen by name.
        using var sync = File.OpenRead(Path.Combine(runtime, "magnolie-extensions", SyncId + ".xpi"));
        using var eas = File.OpenRead(Path.Combine(runtime, "magnolie-extensions", EasId + ".xpi"));
        using var bridge = File.OpenRead(bridgeXpi);
        var syncManifest = ManagedAccountRuntimeResolver.ReadExtension(sync, SyncId);
        var easManifest = ManagedAccountRuntimeResolver.ReadExtension(eas, EasId);
        // Selection may have seen different files. Check the streams held through Stage().
        if (runtimeVersion is not null &&
            (!ManagedAccountRuntimeResolver.ProviderRange(syncManifest.Gecko).Supports(runtimeVersion) ||
             !ManagedAccountRuntimeResolver.ProviderRange(easManifest.Gecko).Supports(runtimeVersion)))
            throw new InvalidDataException("Account extensions do not support the selected Thunderbird version.");
        var bridgeManifest = ManagedAccountRuntimeResolver.ReadExtension(bridge, ThunderbirdBridge.ExtensionId);
        if (runtimeVersion is not null)
        {
            static string Bound(JsonNode? node) =>
                node is JsonValue value && value.TryGetValue<string>(out var text) && !string.IsNullOrWhiteSpace(text)
                    ? text : throw new InvalidDataException("Invalid Thunderbird bridge version bound.");
            var gecko = bridgeManifest.Gecko;
            var minimum = Bound(gecko["strict_min_version"]);
            var maximum = gecko.TryGetPropertyValue("strict_max_version", out var limit) ? Bound(limit) : null;
            if (!AccountAddonCompatibility.Parse(minimum, maximum).Supports(runtimeVersion))
                throw new InvalidDataException("Account bridge does not support the selected Thunderbird version.");
        }
        // #272: a single same-parent rename publishes the entire first setup.
        // Keep the reservation on the FINAL name. A crash before the rename can
        // leave only an unused sibling. Never scan, reuse or delete such paths.
        var work = fresh
            ? Path.Combine(Path.GetDirectoryName(profile)!, ".magnolie-init-" + Guid.NewGuid().ToString("N"))
            : profile;
        if (fresh)
        {
            CreateNewDirectory(work);
            checkpoint?.Invoke(SetupStep.DirectoryCreated);
        }
        var preferences = PopulateProfile(work, language, sync, syncManifest.Version, eas, easManifest.Version,
            bridge, bridgeManifest.Version, fresh, checkpoint);
        if (!fresh) return;

        // All extension handles must be closed before renaming on Windows.
        RequireDirectory(work);
        var marker = new JsonObject { ["schema"] = 1, ["setup"] = Guid.NewGuid().ToString("N") }.ToJsonString();
        new AtomicStore(_ => checkpoint?.Invoke(SetupStep.MarkerFlushed)).WriteNew(Path.Combine(work, ProfileMarker), marker);
        checkpoint?.Invoke(SetupStep.MarkerPublished);
        VerifyMarker(work, marker);
        // The rename requires closed handles. Recheck the contents after releasing
        // the staging handles, including foreign entries or changed extension bytes.
        var extensions = Path.Combine(work, "extensions");
        RequireDirectory(extensions);
        if (Directory.EnumerateFileSystemEntries(work).Take(4).Count() != 3 ||
            Directory.EnumerateFileSystemEntries(extensions).Take(4).Count() != 3)
            throw new InvalidDataException("Unexpected first setup contents.");
        using (var prefs = new MemoryStream(Encoding.UTF8.GetBytes(preferences)))
            VerifyStagedFile(Path.Combine(work, "user.js"), prefs);
        VerifyStagedFile(Path.Combine(extensions, SyncId + ".xpi"), sync);
        VerifyStagedFile(Path.Combine(extensions, EasId + ".xpi"), eas);
        VerifyStagedFile(Path.Combine(extensions, ThunderbirdBridge.ExtensionId + ".xpi"), bridge);
        RequireIdleProfile(work);
        Directory.Move(work, profile); // No replacement or fallback to copying into a competing profile.
        checkpoint?.Invoke(SetupStep.ProfilePublished);
    }

    private static void VerifyStagedFile(string path, Stream source)
    {
        if ((File.GetAttributes(path) & (FileAttributes.Directory | FileAttributes.Device | FileAttributes.ReparsePoint)) != 0)
            throw new InvalidDataException("Invalid first setup file.");
        using var file = File.OpenRead(path);
        ExtensionTarget.CheckHandle(file);
        source.Position = 0;
        if (file.Length != source.Length || !SHA256.HashData(file).SequenceEqual(SHA256.HashData(source)))
            throw new InvalidDataException("First setup contents changed.");
    }

    private static string PopulateProfile(string profile, string language, Stream sync, string syncVersion,
        Stream eas, string easVersion, Stream bridge, string bridgeVersion, bool fresh, Action<SetupStep>? checkpoint)
    {
        RequireDirectory(profile);
        var extensions = Path.Combine(profile, "extensions");
        if (ExistingAttributes(extensions) is { } attributes &&
            (attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
            throw new InvalidDataException("Invalid account extensions directory.");
        using var syncTarget = new ExtensionTarget(extensions, SyncId, sync, syncVersion);
        using var easTarget = new ExtensionTarget(extensions, EasId, eas, easVersion);
        using var bridgeTarget = new ExtensionTarget(extensions, ThunderbirdBridge.ExtensionId, bridge, bridgeVersion);
        var targets = new[] { syncTarget, easTarget, bridgeTarget };
        if (fresh)
        {
            CreateNewDirectory(extensions);
            checkpoint?.Invoke(SetupStep.ExtensionsCreated);
        }
        else
        {
            var cachedVersions = CachedAddonVersions(profile, targets);
            // Reserve and snapshot changed originals before modifying the profile.
            foreach (var target in targets) target.Reserve(cachedVersions);
            RequireIdleProfile(profile);
            VerifyMarker(profile);
            Directory.CreateDirectory(extensions);
        }
        RequireDirectory(extensions);
        var preferences = new Dictionary<string, object>
        {
            ["extensions.magnolie.managed"] = true,
            ["extensions.autoDisableScopes"] = 0, ["extensions.enabledScopes"] = 15,
            ["extensions.startupScanScopes"] = 15, ["extensions.sideloadScopes"] = 15,
            ["extensions.update.enabled"] = false, ["app.update.auto"] = false,
            ["app.update.background.enabled"] = false, ["app.update.service.enabled"] = false,
            ["mail.provider.enabled"] = false, ["mail.provider.suppress_dialog_on_startup"] = true,
            ["mail.shell.checkDefaultClient"] = false, ["mailnews.start_page.enabled"] = false,
            // Thunderbird also opens its integration dialog for Windows Search's
            // first run, independently of the default-mail-client preference.
            ["mail.winsearch.firstRunDone"] = true, ["mail.winsearch.enable"] = false,
            ["toolkit.telemetry.enabled"] = false,
            ["intl.locale.requested"] = language, ["intl.accept_languages"] = language,
            ["mail.accountmanager.accounts"] = "account1", ["mail.accountmanager.localfoldersserver"] = "server1",
            ["mail.account.account1.server"] = "server1", ["mail.server.server1.type"] = "none",
            ["mail.server.server1.hostname"] = "Local Folders", ["mail.server.server1.userName"] = "nobody",
            ["mail.server.server1.name"] = "Magnolie"
        };
        var prefs = Path.Combine(profile, "user.js");
        var content = string.Join("\n", preferences.Select(item =>
            $"user_pref({JsonSerializer.Serialize(item.Key)}, {JsonSerializer.Serialize(item.Value)});")) + "\n";
        try
        {
            syncTarget.Stage();
            checkpoint?.Invoke(SetupStep.SyncWritten);
            easTarget.Stage();
            checkpoint?.Invoke(SetupStep.EasWritten);
            bridgeTarget.Stage();
            checkpoint?.Invoke(SetupStep.BridgeWritten);
            if (ExistingAttributes(prefs) is { } attributesBeforeCommit &&
                (attributesBeforeCommit & (FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
                throw new IOException("Invalid account preferences target.");
            if (fresh)
            {
                new AtomicStore(_ => checkpoint?.Invoke(SetupStep.PreferencesFlushed)).WriteNew(prefs, content);
                checkpoint?.Invoke(SetupStep.PreferencesPublished);
            }
            else new AtomicStore().Write(prefs, content);
            return content;
        }
        catch (Exception failure) when (!fresh)
        {
            try
            {
                RequireIdleProfile(profile);
                for (DirectoryInfo? parent = new DirectoryInfo(extensions); parent is not null; parent = parent.Parent)
                    if ((File.GetAttributes(parent.FullName) & (FileAttributes.ReparsePoint | FileAttributes.Directory))
                        != FileAttributes.Directory) throw new IOException("Invalid account rollback directory.");
                // Validate all changed targets before undoing any member.
                foreach (var target in targets) target.ValidateUndo();
                foreach (var target in targets.Reverse()) target.Undo();
            }
            catch (Exception recovery)
            {
                throw new IOException("Account extension rollback incomplete.",
                    new AggregateException(failure, recovery));
            }
            throw;
        }
    }

    private static Dictionary<string, string> CachedAddonVersions(string profile, ExtensionTarget[] targets)
    {
        static JsonElement Unique(JsonElement item, string name)
        {
            JsonElement found = default;
            foreach (var property in item.EnumerateObject())
            {
                if (!property.NameEquals(name)) continue;
                if (found.ValueKind != JsonValueKind.Undefined) return default;
                found = property.Value;
            }
            return found;
        }

        static string? CacheString(JsonElement field)
        {
            if (field.ValueKind != JsonValueKind.String) return null;
            // Parse accepts isolated surrogate escapes; GetString cannot decode them.
            try { return field.GetString(); }
            catch (InvalidOperationException) { return null; }
        }

        var byId = targets.ToDictionary(target => target.Id, StringComparer.Ordinal);
        var result = new Dictionary<string, string>(StringComparer.Ordinal);
        var path = Path.Combine(profile, "extensions.json");
        try
        {
            var file = new FileInfo(path);
            if (!file.Exists || file.Length is < 1 or > 16 * 1024 * 1024 ||
                (file.Attributes & FileAttributes.ReparsePoint) != 0) return result;
            using var document = JsonDocument.Parse(File.ReadAllText(path));
            var root = document.RootElement;
            if (root.ValueKind != JsonValueKind.Object) return result;
            var addons = Unique(root, "addons");
            if (addons.ValueKind != JsonValueKind.Array) return result;
            foreach (var addon in addons.EnumerateArray())
            {
                if (addon.ValueKind != JsonValueKind.Object) continue;
                var id = CacheString(Unique(addon, "id"));
                if (id is null || !byId.TryGetValue(id, out var target)) continue;
                if (addon.TryGetProperty("location", out _))
                {
                    if (CacheString(Unique(addon, "location")) != "app-profile") continue;
                }
                // A later matching row must not hide an explicitly stale one.
                if (CacheString(Unique(addon, "version")) is { } value && value != target.Version)
                    result[target.Id] = value;
                var date = Unique(addon, "updateDate");
                if (date.ValueKind == JsonValueKind.Number && date.TryGetDouble(out var ms) &&
                    ms >= -62135596800000L && ms <= 253402300799999L && ms == Math.Truncate(ms))
                    target.UpdateDates.Add((long)ms);
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or System.Text.Json.JsonException) { }
        // Thunderbird owns this optional cache. Inspect it, never rewrite it.
        return result;
    }

    internal static string ExtensionVersion(Stream source, string expectedId) =>
        ManagedAccountRuntimeResolver.ReadExtension(source, expectedId).Version;

    private static FileAttributes? ExistingAttributes(string path)
    {
        try { return File.GetAttributes(path); }
        catch (FileNotFoundException) { return null; }
        catch (DirectoryNotFoundException) { return null; }
    }

    internal static DateTime NextExtensionStamp(DateTime now, DateTime previous, HashSet<long> updateDates)
    {
        // Gecko compares Unix milliseconds. Never advance from an untrusted future date.
        var candidate = new DateTimeOffset(now).ToUnixTimeMilliseconds();
        var old = new DateTimeOffset(previous).ToUnixTimeMilliseconds();
        // At most Count + 1 distinct values can be blocked.
        while (candidate == old || updateDates.Contains(candidate)) candidate--;
        return DateTimeOffset.FromUnixTimeMilliseconds(candidate).UtcDateTime;
    }

    private sealed class ExtensionTarget(string directory, string id, Stream source, string version) : IDisposable
    {
        internal string Id => id;
        internal string Version => version;
        internal HashSet<long> UpdateDates { get; } = new();

        private readonly string path = Path.Combine(directory, id + ".xpi");
        private FileStream? file;
        private bool copy;
        private DateTime? stamp;

        // Only valid while the original exclusive handle is still held.
        private byte[]? original, originalHash, expectedHash;
        private DateTime previousStamp;
        private DateTime? stagedStamp;
        private bool created, changed;
        private byte[]? undoHash;

        // Evidence for handled failures only, while this exclusive handle stays open.
        // A failed write or flush leaves no trustworthy checkpoint.
        private void Checkpoint(FileStream held, byte[] writtenHash)
        {
            held.Flush();
            undoHash = writtenHash;
            stagedStamp = File.GetLastWriteTimeUtc(held.SafeFileHandle);
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
        private static extern Microsoft.Win32.SafeHandles.SafeFileHandle CreateFileW(
            string path, uint access, FileShare share, IntPtr security, FileMode mode, uint flags, IntPtr template);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetFileInformationByHandle(
            Microsoft.Win32.SafeHandles.SafeFileHandle handle, int kind, ref byte disposition, uint size);

        private FileStream CreateTarget()
        {
            if (!OperatingSystem.IsWindows())
                return File.Open(path, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None);
            // Request DELETE at creation. Never release the reservation to unlink by name.
            const uint readWriteDelete = 0xC0010000, openReparsePoint = 0x00200000;
            var handle = CreateFileW(path, readWriteDelete, FileShare.None, IntPtr.Zero,
                FileMode.CreateNew, openReparsePoint, IntPtr.Zero);
            if (handle.IsInvalid)
            {
                var error = System.Runtime.InteropServices.Marshal.GetLastWin32Error();
                handle.Dispose();
                throw new IOException("Cannot create account extension.", new System.ComponentModel.Win32Exception(error));
            }
            changed = true; // CREATE_NEW succeeded even if wrapping the handle fails.
            try { return new FileStream(handle, FileAccess.ReadWrite); }
            catch { handle.Dispose(); throw; }
        }

        private static byte[] Digest(Stream input)
        {
            input.Position = 0;
            return SHA256.HashData(input);
        }

        internal void ValidateUndo()
        {
            if (!changed) return;
            if (stagedStamp is not { } staged || undoHash is null)
                throw new IOException("Account extension rollback incomplete: unverified write.");
            var held = file ?? throw new IOException();
            RequireFile(File.GetAttributes(path));
            CheckHandle(held);
            if (File.GetLastWriteTimeUtc(held.SafeFileHandle) != staged ||
                !Digest(held).SequenceEqual(undoHash) ||
                (original is not null && !SHA256.HashData(original).SequenceEqual(originalHash!)))
                throw new IOException("Account extension rollback evidence changed.");
        }

        internal void Undo()
        {
            if (!changed) return;
            ValidateUndo();
            var held = file ?? throw new IOException();
            if (created)
            {
                const int fileDispositionInfo = 4;
                byte delete = 1;
                if (!OperatingSystem.IsWindows() ||
                    !SetFileInformationByHandle(held.SafeFileHandle, fileDispositionInfo, ref delete, 1))
                    throw new IOException("Cannot remove new account extension by handle.");
                return;
            }
            if (original is not null)
            {
                held.Position = 0;
                held.Write(original);
                held.SetLength(original.Length);
                held.Flush();
                if (!Digest(held).SequenceEqual(originalHash!))
                    throw new IOException("Account extension restore readback failed.");
            }
            File.SetLastWriteTimeUtc(held.SafeFileHandle, previousStamp);
            if (File.GetLastWriteTimeUtc(held.SafeFileHandle) != previousStamp)
                throw new IOException("Account extension timestamp restore failed.");
        }

        public void Dispose() => file?.Dispose();

        [StructLayout(LayoutKind.Sequential)]
        private struct FileInformation
        {
            internal FileAttributes Attributes;
            internal System.Runtime.InteropServices.ComTypes.FILETIME Creation, Access, Write;
            internal uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool GetFileInformationByHandle(
            Microsoft.Win32.SafeHandles.SafeFileHandle handle, out FileInformation information);

        internal static void CheckHandle(FileStream file)
        {
            if (OperatingSystem.IsWindows() && (!GetFileInformationByHandle(file.SafeFileHandle, out var info) ||
                info.Links != 1 || (info.Attributes & (FileAttributes.ReparsePoint | FileAttributes.Directory | FileAttributes.Device)) != 0))
                throw new InvalidDataException("Account extensions must be regular files without links.");
        }

        private static void RequireFile(FileAttributes attributes)
        {
            if ((attributes & (FileAttributes.ReparsePoint | FileAttributes.Directory | FileAttributes.Device)) != 0)
                throw new InvalidDataException("Account extensions cannot be filesystem links.");
        }

        internal void Reserve(IReadOnlyDictionary<string, string> cachedVersions)
        {
            if (ExistingAttributes(path) is not { } attributes) return;
            RequireFile(attributes);
            source.Position = 0;
            var digest = SHA256.HashData(source);
            var stale = cachedVersions.TryGetValue(id, out var cached) && cached != version;
            file = File.OpenRead(path);
            CheckHandle(file);
            // A current XPI can stay shared with other readers.
            if (!stale && digest.SequenceEqual(SHA256.HashData(file))) return;

            file.Dispose();
            RequireFile(File.GetAttributes(path));
            file = File.Open(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            CheckHandle(file);
            // The object may have changed while upgrading the reservation.
            originalHash = SHA256.HashData(file);
            copy = !digest.SequenceEqual(originalHash);
            if (!copy && !stale) return;
            expectedHash = digest;
            var previous = File.GetLastWriteTimeUtc(file.SafeFileHandle);
            previousStamp = previous;
            if (copy)
            {
                // Bound the in-memory undo set; never truncate without a verified copy.
                if (file.Length > 32 * 1024 * 1024) throw new IOException("Account extension too large to restore.");
                original = new byte[(int)file.Length];
                file.Position = 0;
                file.ReadExactly(original);
                if (!SHA256.HashData(original).SequenceEqual(originalHash))
                    throw new IOException("Account extension snapshot changed.");
            }
            stamp = NextExtensionStamp(DateTime.UtcNow, previous, UpdateDates);
        }

        internal void Stage()
        {
            if (file is null)
            {
                expectedHash = Digest(source);
                file = CreateTarget();
                created = changed = true;
                CheckHandle(file);
                if (file.Length != 0) throw new IOException("Unexpected new extension contents.");
                Checkpoint(file, SHA256.HashData(Array.Empty<byte>()));
                copy = true;
                stamp = NextExtensionStamp(DateTime.UtcNow, stagedStamp!.Value, UpdateDates);
            }
            if (stamp is not { } next) return;
            if (copy)
            {
                source.Position = 0;
                file.Position = 0;
                using var written = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
                var buffer = new byte[81920];
                changed = true;
                stagedStamp = null;
                file.SetLength(0);
                // Derive evidence from successful writes, never from a suspect target.
                while (true)
                {
                    int count;
                    try { count = source.Read(buffer, 0, buffer.Length); }
                    catch
                    {
                        Checkpoint(file, written.GetHashAndReset());
                        throw;
                    }
                    if (count == 0) break;
                    file.Write(buffer, 0, count);
                    written.AppendData(buffer, 0, count);
                }
                Checkpoint(file, written.GetHashAndReset());
                if (!expectedHash!.SequenceEqual(undoHash!))
                    throw new IOException("Account extension source changed.");
            }
            else
            {
                undoHash = expectedHash;
                stagedStamp = previousStamp;
                changed = true;
            }
            // On failure only the last confirmed state is eligible for undo.
            File.SetLastWriteTimeUtc(file.SafeFileHandle, next);
            stagedStamp = next;
            if (!Digest(file).SequenceEqual(expectedHash!))
                throw new IOException("Account extension staging readback failed.");
            if (File.GetLastWriteTimeUtc(file.SafeFileHandle) != next)
                throw new IOException("Account extension timestamp readback failed.");
        }
    }

    internal static async Task EnsureStartedAsync(CancellationToken token, string? profile = null,
        string? runtime = null, string? nativeExecutable = null, Action<string>? diagnostics = null, Func<bool>? manual = null)
    {
        await RunStartAsync(token, (active, epoch) =>
            StartAsync(active, epoch, profile, runtime, nativeExecutable, diagnostics, manual)).ConfigureAwait(false);
    }

    internal static async Task RunStartAsync(CancellationToken token, Func<CancellationToken, CancellationToken, Task> start)
    {
        var epoch = ManagedAccountRuntimeUpdater.Capture();
        epoch.ThrowIfCancellationRequested();
        using var linked = CancellationTokenSource.CreateLinkedTokenSource(token, epoch);
        var finished = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        await StartGate.WaitAsync(linked.Token).ConfigureAwait(false);
        try
        {
            ManagedAccountRuntimeUpdater.RegisterStart(epoch, finished.Task);
            linked.Token.ThrowIfCancellationRequested();
            await start(linked.Token, epoch).ConfigureAwait(false);
            epoch.ThrowIfCancellationRequested();
        }
        finally
        {
            StartGate.Release();
            finished.TrySetResult();
        }
    }

    private static async Task StartAsync(CancellationToken token, CancellationToken epoch, string? profile,
        string? runtime, string? nativeExecutable, Action<string>? diagnostics, Func<bool>? manual)
    {
        string? attemptedProfile = null;
        try
        {
            var explicitRuntime = runtime is not null;
            profile = ProfilePath(profile ?? Profile);
            runtime = Path.GetFullPath(runtime ?? Runtime);
            using var reservation = ReserveProfile(profile);
            Owner.ReleaseExited();
            JsonObject? running = null;
            try
            {
                running = await ThunderbirdBridge.CallAsync(Owner.ReadRequest(profile, manual), token, 500, managed: true).ConfigureAwait(false);
            }
            catch (TimeoutException) when (Owner.Target is null) { }
            if (running is not null)
            {
                token.ThrowIfCancellationRequested();
                Owner.AcceptRead(running, profile, manual);
                if (!HelperReady(running)) throw new IOException("Account helper is not ready.");
                MailWindows(running, hide: true);
                failedProfile = null;
                return;
            }
            if (Owner.Target is not null)
                throw new IOException("Account helper ownership is unresolved.");
            if (string.Equals(failedProfile, profile, StringComparison.OrdinalIgnoreCase) && DateTimeOffset.UtcNow < nextStartAttempt)
                throw new IOException("The account helper could not start; a retry is temporarily deferred.");
            RequireIdleProfile(profile);
            var selected = await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, runtime, !explicitRuntime, token, epoch).ConfigureAwait(false);
            token.ThrowIfCancellationRequested();
            RequireIdleProfile(profile);
            epoch.ThrowIfCancellationRequested();
            token.ThrowIfCancellationRequested();
            var xpi = ThunderbirdBridge.InstallHost(managed: true, nativeExecutable);
            PrepareReservedProfile(profile, runtime, xpi, System.Globalization.CultureInfo.CurrentUICulture.Name,
                selected.Build.Version);
            RequireIdleProfile(profile);
            var start = CreateStartInfo(selected.Executable, profile);
            if (diagnostics is not null) start.Environment["MAGNOLIE_ACCOUNT_PROBE_TRACE"] = profile;
            var launch = Guid.NewGuid().ToString("N");
            start.Environment["MAGNOLIE_ACCOUNT_LAUNCH"] = launch;
            epoch.ThrowIfCancellationRequested();
            token.ThrowIfCancellationRequested();
            attemptedProfile = profile;
            var started = Process.Start(start) ?? throw new IOException("Could not start account helper.");
            Owner.Started(started, profile, launch);
            diagnostics?.Invoke("started-pid=" + started.Id.ToString(CultureInfo.InvariantCulture));
            if (diagnostics is not null) started.ErrorDataReceived += (_, data) =>
            {
                if (data.Data?.StartsWith("JavaScript error:", StringComparison.Ordinal) == true ||
                    data.Data?.Contains("tbsync", StringComparison.OrdinalIgnoreCase) == true) diagnostics(data.Data!);
            };
            // The account runtime must not inherit the caller's console pipes.
            // Its provider diagnostics may contain account identifiers, so do
            // not relay them into the organizer log or the parent process.
            started.BeginOutputReadLine(); started.BeginErrorReadLine();
            using var startup = CancellationTokenSource.CreateLinkedTokenSource(token);
            startup.CancelAfter(TimeSpan.FromSeconds(45));
            string? previousReadiness = null;
            while (true)
            {
                startup.Token.ThrowIfCancellationRequested();
                // Mozilla's Windows launcher may successfully hand off to a
                // child process and exit before extension startup completes.
                if (Owner.Pending && started.HasExited && started.ExitCode != 0)
                    throw new IOException($"The account helper exited before it was ready (0x{started.ExitCode:X8}).");
                try
                {
                    var ready = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, startup.Token, 500, managed: true);
                    var readiness = $"managed={ready["managed"]}, provider={ready["providerReady"]}";
                    if (readiness != previousReadiness) { diagnostics?.Invoke(readiness); previousReadiness = readiness; }
                    Owner.Bind(ready, profile, shutdown: false);
                    MailWindows(ready, hide: true);
                    if (!HelperReady(ready)) { await Task.Delay(300, startup.Token).ConfigureAwait(false); continue; }
                    failedProfile = null;
                    return;
                }
                catch (TimeoutException)
                { await Task.Delay(300, startup.Token).ConfigureAwait(false); }
            }
        }
        catch (Exception error) when (Owner.Stopping && error is
            (InvalidDataException or IOException or TimeoutException or InvalidOperationException))
        {
            throw new ReadRequiredException();
        }
        catch
        {
            if (attemptedProfile is not null && !epoch.IsCancellationRequested) { failedProfile = attemptedProfile; nextStartAttempt = DateTimeOffset.UtcNow.AddMinutes(1); }
            throw;
        }
    }

    internal static ProcessStartInfo CreateStartInfo(string executable, string profile)
    {
        var start = new ProcessStartInfo(executable)
        { WorkingDirectory = Path.GetDirectoryName(executable)!, UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true, RedirectStandardError = true };
        // Mozilla reads this before command-line/extension startup. -silent
        // alone suppresses the mail window but does not retain a warm profile's
        // event loop, so deferred extensions otherwise run during shutdown.
        start.Environment["MOZ_APP_SILENT_START"] = "1";
        // Thunderbird's supported silent mode suppresses default mail/privacy
        // windows while retaining the background extension/native-message host.
        foreach (var value in new[] { "-no-remote", "-silent", "-purgecaches", "-profile", profile }) start.ArgumentList.Add(value);
        return start;
    }

    internal static bool ProfileIsLocked(string profile)
    {
        var path = Path.Combine(profile, "parent.lock");
        try
        {
            if (ExistingAttributes(path) is not { } attributes) return false;
            if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
                return true;
            using var existing = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            return false;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return true; }
    }

    internal static async Task<JsonObject> BeginSignInAsync(string provider, string email, CancellationToken token)
    {
        if (provider is not ("google" or "personal-ms" or "office365")) throw new ArgumentException();
        if (email.Length > 254 || email.Any(char.IsControl) || !email.Contains('@')) throw new ArgumentException();
        await EnsureStartedAsync(token).ConfigureAwait(false);
        return await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "login", ["provider"] = provider, ["email"] = email },
            token, managed: true).ConfigureAwait(false);
    }

    internal static bool HelperReady(JsonObject reply) => reply["ready"]?.GetValue<bool>() == true;

    internal static Task<bool> StopAsync() => StopAndConfirmAsync(ShutdownAsync);

    internal static async Task<bool> StopAndConfirmAsync(Func<CancellationToken, Task<bool>> shutdown,
        TimeSpan? stageLimit = null)
    {
        Task? stop = null;
        var confirmed = await ConfirmStopAsync(shutdown,
            action => stop = StopAsync(action, stageLimit)).ConfigureAwait(false);
        return confirmed && stop is not null && ManagedAccountRuntimeUpdater.IsStopRetired(stop);
    }

    internal static async Task<bool> ConfirmStopAsync(Func<CancellationToken, Task<bool>> shutdown,
        Func<Func<CancellationToken, Task>, Task> bounded)
    {
        // A bounded return (including joining another stop) is not an exit receipt.
        var confirmed = 0;
        await bounded(async token =>
        {
            if (await shutdown(token).ConfigureAwait(false) && !token.IsCancellationRequested)
                Interlocked.Exchange(ref confirmed, 1);
        }).ConfigureAwait(false);
        return Volatile.Read(ref confirmed) != 0;
    }

    internal static Task StopAsync(Func<CancellationToken, Task> shutdown,
        TimeSpan? stageLimit = null, Func<Task>? shutdownTimeout = null) =>
        ManagedAccountRuntimeUpdater.StopAsync(async token =>
        {
            await StartGate.WaitAsync(token).ConfigureAwait(false);
            try
            {
                token.ThrowIfCancellationRequested();
                await shutdown(token).ConfigureAwait(false);
            }
            finally { StartGate.Release(); }
        }, stageLimit, shutdownTimeout);

    internal static JsonObject? ShutdownRequest(JsonObject running, string profile, int? pid, string? pending)
    {
        if (running["managed"]?.GetValue<bool>() != true ||
            running["profile"]?.GetValue<string>() is not { Length: > 0 } path ||
            !string.Equals(ProfilePath(path), ProfilePath(profile), StringComparison.OrdinalIgnoreCase) ||
            running["pid"]?.GetValue<int>() is not int current || current <= 0 ||
            running["shutdownTicket"]?.GetValue<string>() is not { Length: 32 } ticket ||
            !Guid.TryParseExact(ticket, "N", out _) ||
            (pending is not null ? running["launch"]?.GetValue<string>() != pending : pid is not null && pid != current))
            return null;
        return new JsonObject { ["op"] = "shutdown-owned", ["expectedPid"] = current,
            ["profile"] = path, ["ticket"] = ticket };
    }

    private static bool HasStopFootprint(string profile)
    {
        var parent = Directory.GetParent(profile) ?? throw new InvalidDataException();
        return ExistingAttributes(profile) is not null ||
            ExistingAttributes(Path.Combine(parent.FullName,
                ".magnolie-" + Path.GetFileName(profile).ToUpperInvariant() + ".start.lock")) is not null;
    }

    internal static FileStream? ReserveForStop(string profile, bool tracked) =>
        tracked || HasStopFootprint(profile) ? ReserveProfile(profile) : null;

    private static async Task<bool> ShutdownAsync(CancellationToken token)
    {
        try
        {
            if (Owner.ReleaseExited()) return true;
            var profile = Owner.ProfileName ?? ProfilePath(Profile);
            using var reservation = ReserveForStop(profile, Owner.Target is not null);
            JsonObject running;
            try
            {
                running = await Owner.ReadShutdownAsync(profile, token,
                    (probe, active) => ThunderbirdBridge.CallAsync(probe, active, 500, managed: true))
                    .ConfigureAwait(false);
            }
            catch (ThunderbirdBridge.ShutdownConnectTimeout) when (Owner.Target is null)
            {
                // No local launch, no bridge and no occupied profile.
                return !token.IsCancellationRequested && !ProfileIsLocked(profile) &&
                    (reservation is not null || !HasStopFootprint(profile));
            }
            return await Owner.SendStopAsync(running, profile, token,
                (request, active) => ThunderbirdBridge.CallAsync(request, active, 500, managed: true))
                .ConfigureAwait(false);
        }
        catch (Exception error) when (error is IOException or TimeoutException or OperationCanceledException or
            ArgumentException or InvalidOperationException or InvalidDataException or System.ComponentModel.Win32Exception or
            UnauthorizedAccessException or JsonException or NotSupportedException)
        {
            return false;
        }
    }
}
