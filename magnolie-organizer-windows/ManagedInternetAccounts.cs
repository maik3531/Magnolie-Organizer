using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Runtime.InteropServices;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.IO.Compression;

namespace MagnolieOrganizer.Windows;

internal sealed record ManagedAccountState(JsonObject Raw, JsonObject Public, string Revision);
internal sealed record ManagedAccountReceipt(ManagedAccountState State, bool Accepted, bool Verified);

// One GUI/MCP lane around the existing managed-runtime account operations.
internal sealed class ManagedAccountOperations
{
    private readonly SemaphoreSlim gate = new(1, 1);
    private readonly Func<bool> enabled;
    private readonly Func<CancellationToken, Task> ensure;
    private readonly Func<JsonObject, CancellationToken, Task<JsonObject>> call;
    private readonly Func<string, string, CancellationToken, Task> begin;
    private readonly Func<bool> permitted;
    internal ManagedAccountOperations(Func<bool>? permitted = null) : this(() => ManagedInternetAccounts.Enabled,
        token => ManagedInternetAccounts.EnsureStartedAsync(token),
        (request, token) => ThunderbirdBridge.CallAsync(request, token, managed: true), ManagedInternetAccounts.BeginSignInAsync, permitted) { }
    internal ManagedAccountOperations(Func<bool> enabled, Func<CancellationToken, Task> ensure,
        Func<JsonObject, CancellationToken, Task<JsonObject>> call, Func<string, string, CancellationToken, Task> begin, Func<bool>? permitted = null)
    { this.enabled = enabled; this.ensure = ensure; this.call = call; this.begin = begin; this.permitted = permitted ?? (() => true); }

    internal async Task<ManagedAccountReceipt> ExecuteAsync(string action, string provider, string account, string email, string name,
        string? expectedRevision, CancellationToken token)
    {
        if (action is not ("read" or "sign_in" or "rename" or "remove" or "edit")) throw new InvalidDataException();
        await gate.WaitAsync(token).ConfigureAwait(false);
        try
        {
            var before = await ReadAsync(token).ConfigureAwait(false);
            if (expectedRevision is not null && expectedRevision != before.Revision) throw new InvalidOperationException("conflict");
            if (action == "read") return new(before, false, false);
            if (before.Public["google_pending"]!.GetValue<bool>() || before.Public["microsoft_pending"]!.GetValue<bool>()) throw new InvalidOperationException("native_busy");
            token.ThrowIfCancellationRequested();
            if (!permitted()) throw new OperationCanceledException(token);
            if (action == "sign_in")
            {
                if (provider is not ("google" or "personal-ms" or "office365") || email.Length > 254 || email.Any(char.IsControl) || !email.Contains('@')) throw new InvalidDataException();
                await begin(provider, email, token).ConfigureAwait(false);
            }
            else
            {
                if (provider is not ("google" or "microsoft") || account.Length is < 1 or > 254 ||
                    action == "rename" && (string.IsNullOrWhiteSpace(name) || name.Length > 254)) throw new InvalidDataException();
                if (!before.Public["accounts"]!.AsArray().OfType<JsonObject>().Any(item =>
                    item["provider"]!.GetValue<string>() == provider && item["id"]!.GetValue<string>() == account)) throw new InvalidOperationException("not_found");
                await ensure(token).ConfigureAwait(false);
                token.ThrowIfCancellationRequested();
                if (!permitted()) throw new OperationCanceledException(token);
                await call(new() { ["op"] = "manage-account", ["provider"] = provider, ["action"] = action, ["accountId"] = account, ["name"] = name }, token).ConfigureAwait(false);
            }
            var after = await ReadAsync(token).ConfigureAwait(false);
            var verified = false;
            if (action is "rename" or "remove")
            {
                if (after.Public["ready"]!.GetValue<bool>() != true) throw new InvalidDataException();
                var target = after.Public["accounts"]!.AsArray().OfType<JsonObject>().SingleOrDefault(item =>
                    item["provider"]!.GetValue<string>() == provider && item["id"]!.GetValue<string>() == account);
                verified = action == "remove" ? target is null : target?["name"]?.GetValue<string>() == name;
                if (!verified) throw new InvalidDataException("The account change could not be verified.");
            }
            return new(after, true, verified);
        }
        finally { gate.Release(); }
    }

    private async Task<ManagedAccountState> ReadAsync(CancellationToken token)
    {
        JsonObject raw;
        if (!enabled()) raw = new() { ["bereit"] = false };
        else
        {
            await ensure(token).ConfigureAwait(false);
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
        return new(raw, content, Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(content.ToJsonString()))).ToLowerInvariant());
    }
}

internal static class ManagedInternetAccounts
{
    internal static string Profile => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Magnolie Internet Accounts", "profile");
    internal static string Runtime => Path.Combine(AppContext.BaseDirectory, "account-runtime");
    internal static bool Enabled => File.Exists(Path.Combine(Profile, "magnolie-managed.json"));
    private static readonly SemaphoreSlim StartGate = new(1, 1);
    private static Process? ownedProcess;
    private static string? ownedProfile;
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

    internal static void PrepareProfile(string profile, string runtime, string bridgeXpi, string language,
        Action<int>? afterExtensionReplace = null, Action<int>? afterExtensionRestore = null)
    {
        profile = Path.TrimEndingDirectorySeparator(Path.GetFullPath(profile));
        using var preparation = OpenProfilePreparation(profile);
        PrepareProfileUnderGate(profile, runtime, bridgeXpi, language, afterExtensionReplace, afterExtensionRestore);
    }

    private static void PrepareProfileUnderGate(string profile, string runtime, string bridgeXpi, string language,
        Action<int>? afterExtensionReplace = null, Action<int>? afterExtensionRestore = null)
    {
        ValidateOwnedProfile(profile);
        var extensions = Path.Combine(profile, "extensions");
        // Recover an interrupted previous generation even if the new sources
        // are now invalid or unavailable. Both profile locks are held here.
        RecoverExtensionSet(profile, extensions, afterExtensionRestore);
        foreach (var file in new[] { "thunderbird.exe", "runtime.json",
            "magnolie-extensions/tbsync@jobisoft.de.xpi", "magnolie-extensions/eas4tbsync@jobisoft.de.xpi" })
            if (!File.Exists(Path.Combine(runtime, file))) throw new FileNotFoundException("The packaged account helper is incomplete.");
        var addonSources = new[]
        {
            Path.Combine(runtime, "magnolie-extensions", ExtensionIds[0] + ".xpi"),
            Path.Combine(runtime, "magnolie-extensions", ExtensionIds[1] + ".xpi"),
            bridgeXpi
        };
        for (int i = 0; i < ExtensionIds.Length; i++) ReadExtensionVersion(addonSources[i], ExtensionIds[i]);
        Directory.CreateDirectory(extensions);
        CheckExtensionDirectory(extensions);
        var cachedVersions = CachedAddonVersions(profile);
        StageExtensionSet(profile, extensions, addonSources, cachedVersions, afterExtensionReplace);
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
        new AtomicStore().Write(Path.Combine(profile, "user.js"), string.Join("\n", preferences.Select(item =>
            $"user_pref({JsonSerializer.Serialize(item.Key)}, {JsonSerializer.Serialize(item.Value)});")) + "\n");
    }

    private static Dictionary<string, string> CachedAddonVersions(string profile)
    {
        var result = new Dictionary<string, string>(StringComparer.Ordinal);
        var path = Path.Combine(profile, "extensions.json");
        try
        {
            var file = new FileInfo(path);
            if (!file.Exists || file.Length is < 1 or > 16 * 1024 * 1024 ||
                (file.Attributes & FileAttributes.ReparsePoint) != 0) return result;
            if (JsonNode.Parse(File.ReadAllText(path)) is not JsonObject root || root["addons"] is not JsonArray addons) return result;
            foreach (var addon in addons.OfType<JsonObject>())
                if (addon["id"] is JsonValue id && id.TryGetValue<string>(out var key) && key is not null &&
                    addon["version"] is JsonValue version && version.TryGetValue<string>(out var value) && value is not null)
                    result[key] = value;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or System.Text.Json.JsonException) { }
        // Thunderbird owns this optional cache. Inspect it, never rewrite it.
        return result;
    }

    private static readonly string[] ExtensionIds =
        ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];

    private sealed record ExtensionChange(int Index, bool HadOriginal, string? OriginalHash,
        long OriginalStamp, string NewHash, long NewStamp);
    private sealed record ExtensionPlan(int Schema, string Token, ExtensionChange[] Changes);

    private static string ExtensionJournal(string profile) => Path.Combine(profile, "magnolie-extension-transaction.json");
    private static string ExtensionWork(string profile, string token) => Path.Combine(profile, ".magnolie-extension-" + token);
    private static string ExtensionTarget(string extensions, int index) => Path.Combine(extensions, ExtensionIds[index] + ".xpi");
    private static string ExtensionOld(string work, int index) => Path.Combine(work, "old-" + index);
    private static string ExtensionNew(string work, int index) => Path.Combine(work, "new-" + index);

    private static bool CheckedExtensionFile(string path)
    {
        try
        {
            if ((File.GetAttributes(path) & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != 0)
                throw new InvalidDataException("Account extension transaction cannot use filesystem links or directories as files.");
            return true;
        }
        catch (FileNotFoundException) { return false; }
        catch (DirectoryNotFoundException) { return false; }
    }

    private static void CheckExtensionDirectory(string path)
    {
        for (var directory = new DirectoryInfo(Path.GetFullPath(path)); directory is not null; directory = directory.Parent)
        {
            if (!directory.Exists || (directory.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("Account extension transaction requires ordinary directories.");
        }
    }

    private static FileStream OpenExtensionGate(string profile)
    {
        CheckExtensionDirectory(profile);
        var path = Path.Combine(profile, "magnolie-extension-transaction.lock");
        CheckedExtensionFile(path);
        return new FileStream(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
    }

    internal static void ValidateOwnedProfile(string profile)
    {
        CheckExtensionDirectory(profile);
        var marker = Path.Combine(profile, "magnolie-managed.json");
        if (!CheckedExtensionFile(marker) ||
            JsonNode.Parse(new AtomicStore().Read(marker, 1024) ?? "null")?["schema"]?.GetValue<int>() != 1)
            throw new InvalidDataException("Refusing to reconfigure a profile not owned by Magnolie.");
    }

    internal static void InitializeProfile(string profile, Action? beforePublish = null)
    {
        profile = Path.TrimEndingDirectorySeparator(Path.GetFullPath(profile));
        if (Directory.Exists(profile)) { ValidateOwnedProfile(profile); return; }
        var parent = Path.GetDirectoryName(profile) ?? throw new InvalidDataException("Invalid account profile path.");
        Directory.CreateDirectory(parent);
        CheckExtensionDirectory(parent);
        var staged = Path.Combine(parent, ".magnolie-profile-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(staged);
        try
        {
            CheckExtensionDirectory(staged);
            // Publish the directory with its ownership marker already present.
            // A kill before this rename cannot leave an unowned target profile.
            new AtomicStore().Write(Path.Combine(staged, "magnolie-managed.json"), "{\"schema\":1}");
            beforePublish?.Invoke();
            try { Directory.Move(staged, profile); }
            catch (IOException) when (Directory.Exists(profile))
            {
                // Another first setup may have won. Its target must satisfy
                // exactly the same ownership/link rules as an existing profile.
                ValidateOwnedProfile(profile);
            }
            ValidateOwnedProfile(profile);
        }
        finally
        {
            if (Directory.Exists(staged))
            {
                try
                {
                    CheckExtensionDirectory(staged);
                    var marker = Path.Combine(staged, "magnolie-managed.json");
                    if (CheckedExtensionFile(marker)) File.Delete(marker);
                    Directory.Delete(staged); // never remove an arbitrary tree
                }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidDataException) { }
            }
        }
    }

    private sealed class ProfilePreparation(FileStream extensionGate, FileStream runtimeGate) : IDisposable
    {
        // Thunderbird uses an exclusive native handle to parent.lock on Windows.
        // Holding that same file closes the check-then-write race, including a
        // late helper from a previous failed startup. Do not truncate its data.
        internal void ReleaseRuntimeLock() => runtimeGate.Dispose();
        public void Dispose() { runtimeGate.Dispose(); extensionGate.Dispose(); }
    }

    private static ProfilePreparation OpenProfilePreparation(string profile)
    {
        InitializeProfile(profile);
        var extensionGate = OpenExtensionGate(profile);
        try
        {
            ValidateOwnedProfile(profile);
            var nativeLock = Path.Combine(profile, "parent.lock");
            CheckedExtensionFile(nativeLock);
            var runtimeGate = new FileStream(nativeLock, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            return new ProfilePreparation(extensionGate, runtimeGate);
        }
        catch { extensionGate.Dispose(); throw; }
    }

    private static string ExtensionHash(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(stream));
    }

    private static string ReadExtensionVersion(string source, string expectedId)
    {
        using var archive = ZipFile.OpenRead(source);
        var entry = archive.GetEntry("manifest.json") ?? throw new InvalidDataException("Account extension manifest is missing.");
        if (entry.Length is < 1 or > 256 * 1024) throw new InvalidDataException("Invalid account extension manifest.");
        using var reader = new StreamReader(entry.Open());
        var manifest = JsonNode.Parse(reader.ReadToEnd()) as JsonObject ?? throw new InvalidDataException("Invalid account extension manifest.");
        if (manifest["browser_specific_settings"]?["gecko"]?["id"]?.GetValue<string>() != expectedId ||
            manifest["version"]?.GetValue<string>() is not { Length: > 0 and <= 128 } version)
            throw new InvalidDataException("Unexpected account extension identity.");
        return version;
    }

    private static bool IsExtensionHash(string? value) => value is { Length: 64 } && value.All(Uri.IsHexDigit);

    private static bool MatchesExtension(string target, string hash, long stamp) =>
        CheckedExtensionFile(target) && ExtensionHash(target) == hash && File.GetLastWriteTimeUtc(target).Ticks == stamp;

    // Delete only the generated files, never an arbitrary recursive tree.
    // Once the journal is gone, cleanup failure cannot invalidate a committed set.
    private static void CleanExtensionWork(string work)
    {
        try
        {
            CheckExtensionDirectory(work);
            foreach (var name in Enumerable.Range(0, ExtensionIds.Length)
                .SelectMany(index => new[] { "old-" + index, "new-" + index, "restore-" + index }))
            {
                var file = Path.Combine(work, name);
                if (CheckedExtensionFile(file)) File.Delete(file);
            }
            Directory.Delete(work);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidDataException) { }
    }

    private static void RecoverExtensionSet(string profile, string extensions, Action<int>? afterRestore = null)
    {
        var journal = ExtensionJournal(profile);
        if (!CheckedExtensionFile(journal)) return;
        CheckExtensionDirectory(profile);
        CheckExtensionDirectory(extensions);
        var plan = JsonSerializer.Deserialize<ExtensionPlan>(new AtomicStore().Read(journal, 64 * 1024)
            ?? throw new InvalidDataException("Missing account extension transaction."));
        if (plan is null || plan.Schema != 1 || !Guid.TryParseExact(plan.Token, "N", out _) ||
            plan.Changes is null || plan.Changes.Length is < 1 or > 3 ||
            plan.Changes.Any(change => change is null) ||
            plan.Changes.Select(change => change.Index).Distinct().Count() != plan.Changes.Length)
            throw new InvalidDataException("Invalid account extension transaction.");
        var work = ExtensionWork(profile, plan.Token);
        CheckExtensionDirectory(work);
        // Validate ALL backup and destination identities before any recovery
        // write. An unexpected third-party edit is never overwritten.
        foreach (var change in plan.Changes)
        {
            if (change.Index < 0 || change.Index >= ExtensionIds.Length || !IsExtensionHash(change.NewHash) ||
                change.NewStamp <= 0 || change.NewStamp > DateTime.MaxValue.Ticks ||
                (change.HadOriginal && (!IsExtensionHash(change.OriginalHash) ||
                    change.OriginalStamp < 0 || change.OriginalStamp > DateTime.MaxValue.Ticks)) ||
                (!change.HadOriginal && (change.OriginalHash is not null || change.OriginalStamp != 0)))
                throw new InvalidDataException("Invalid account extension transaction member.");
            var target = ExtensionTarget(extensions, change.Index);
            if (change.HadOriginal && (!CheckedExtensionFile(ExtensionOld(work, change.Index)) ||
                ExtensionHash(ExtensionOld(work, change.Index)) != change.OriginalHash))
                throw new InvalidDataException("Account extension recovery backup does not match.");
            if (CheckedExtensionFile(target))
            {
                var actual = ExtensionHash(target);
                if (actual != change.OriginalHash && actual != change.NewHash)
                    throw new InvalidDataException("Account extension changed outside the pending transaction.");
            }
        }
        foreach (var change in plan.Changes.Reverse())
        {
            var target = ExtensionTarget(extensions, change.Index);
            if (change.HadOriginal)
            {
                if (MatchesExtension(target, change.OriginalHash!, change.OriginalStamp)) continue;
                var restore = Path.Combine(work, "restore-" + change.Index);
                if (CheckedExtensionFile(restore)) File.Delete(restore);
                File.Copy(ExtensionOld(work, change.Index), restore);
                File.SetLastWriteTimeUtc(restore, new DateTime(change.OriginalStamp, DateTimeKind.Utc));
                File.Move(restore, target, true);
                if (!MatchesExtension(target, change.OriginalHash!, change.OriginalStamp))
                    throw new IOException("Account extension rollback readback failed.");
            }
            else if (CheckedExtensionFile(target))
            {
                File.Delete(target);
                if (CheckedExtensionFile(target)) throw new IOException("Account extension rollback removal failed.");
            }
            afterRestore?.Invoke(change.Index); // internal process-abort checkpoint
        }
        File.Delete(journal);
        CleanExtensionWork(work);
    }

    private static void StageExtensionSet(string profile, string extensions, string[] sources,
        IReadOnlyDictionary<string, string> cachedVersions, Action<int>? afterReplace)
    {
        var token = Guid.NewGuid().ToString("N");
        var work = ExtensionWork(profile, token);
        var journal = ExtensionJournal(profile);
        var changes = new List<ExtensionChange>();
        try
        {
            for (int index = 0; index < ExtensionIds.Length; index++)
            {
                var source = sources[index];
                var target = ExtensionTarget(extensions, index);
                var version = ReadExtensionVersion(source, ExtensionIds[index]);
                var sourceHash = ExtensionHash(source);
                var exists = CheckedExtensionFile(target);
                var oldHash = exists ? ExtensionHash(target) : null;
                var previous = exists ? File.GetLastWriteTimeUtc(target) : DateTime.MinValue;
                var stale = cachedVersions.TryGetValue(ExtensionIds[index], out var cached) && cached != version;
                if (sourceHash == oldHash && !stale) continue;
                Directory.CreateDirectory(work);
                CheckExtensionDirectory(work);
                var staged = ExtensionNew(work, index);
                File.Copy(source, staged);
                if (ReadExtensionVersion(staged, ExtensionIds[index]) != version || ExtensionHash(staged) != sourceHash)
                    throw new IOException("Account extension source changed during staging.");
                if (exists)
                {
                    var backup = ExtensionOld(work, index);
                    File.Copy(target, backup);
                    if (ExtensionHash(backup) != oldHash || !MatchesExtension(target, oldHash!, previous.Ticks))
                        throw new IOException("Account extension target changed during staging.");
                }
                // Cache invalidation still requires a newer stamp even when
                // reproducible package bytes or timestamps are unchanged.
                var stamp = DateTime.UtcNow;
                if (stamp <= previous) stamp = previous.AddSeconds(2);
                File.SetLastWriteTimeUtc(staged, stamp);
                changes.Add(new(index, exists, oldHash, previous.Ticks, sourceHash, File.GetLastWriteTimeUtc(staged).Ticks));
            }
            if (changes.Count == 0) return;
            // Bind the entire set to on-disk recovery before the first move.
            // File.Move is a single same-volume replacement, not a multi-file
            // atomic commit; the journal keeps the previous set recoverable.
            new AtomicStore().Write(journal, JsonSerializer.Serialize(new ExtensionPlan(1, token, changes.ToArray())), 64 * 1024);
            foreach (var change in changes)
            {
                var target = ExtensionTarget(extensions, change.Index);
                if (change.HadOriginal ? !MatchesExtension(target, change.OriginalHash!, change.OriginalStamp) : CheckedExtensionFile(target))
                    throw new IOException("Account extension target changed before replacement.");
                File.Move(ExtensionNew(work, change.Index), target, true);
                if (!MatchesExtension(target, change.NewHash, change.NewStamp))
                    throw new IOException("Account extension replacement readback failed.");
                afterReplace?.Invoke(change.Index); // internal test checkpoint
            }
            File.Delete(journal);
        }
        catch (Exception original)
        {
            if (CheckedExtensionFile(journal))
            {
                try { RecoverExtensionSet(profile, extensions); }
                catch (Exception recovery)
                {
                    // Preserve journal/backups. A later PrepareProfile must
                    // recover them before starting the account helper.
                    throw new IOException("Account extension update failed; rollback remains pending.",
                        new AggregateException(original, recovery));
                }
            }
            throw;
        }
        finally
        {
            if (!CheckedExtensionFile(journal) && Directory.Exists(work)) CleanExtensionWork(work);
        }
    }

    internal static async Task EnsureStartedAsync(CancellationToken token, string? profile = null,
        string? runtime = null, string? nativeExecutable = null, Action<string>? diagnostics = null,
        string? testPipeName = null)
    {
        await StartGate.WaitAsync(token).ConfigureAwait(false);
        string? attemptedProfile = null;
        try
        {
            var explicitRuntime = runtime is not null;
            profile = Path.TrimEndingDirectorySeparator(Path.GetFullPath(profile ?? Profile));
            runtime = Path.GetFullPath(runtime ?? Runtime);
            var expectedHost = nativeExecutable ?? Environment.ProcessPath ?? throw new InvalidOperationException();
            if (!Path.IsPathFullyQualified(expectedHost)) throw new InvalidDataException("Invalid native host path.");
            expectedHost = Path.GetFullPath(expectedHost);
            try
            {
                var running = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, token, 500,
                    managed: true, testPipeName: testPipeName, expectedManagedHost: expectedHost,
                    expectedManagedProfile: profile, packagedManagedRuntime: runtime, preferInstalledManagedRuntime: !explicitRuntime);
                if (running["managed"]?.GetValue<bool>() == true && running["ready"]?.GetValue<bool>() == true &&
                    string.Equals(Path.GetFullPath(running["profile"]!.GetValue<string>()), Path.GetFullPath(profile), StringComparison.OrdinalIgnoreCase))
                {
                    if (CheckedExtensionFile(ExtensionJournal(profile)))
                        throw new InvalidDataException("A running account helper has a pending component recovery.");
                    var currentPid = running["pid"]!.GetValue<int>();
                    if (ownedProcess is null || ownedProcess.Id != currentPid)
                    { ownedProcess?.Dispose(); ownedProcess = Process.GetProcessById(currentPid); }
                    ownedProfile = profile;
                    MailWindows(running, hide: true);
                    failedProfile = null;
                    return;
                }
                throw new InvalidDataException("Unexpected account helper identity.");
            }
            catch (Exception error) when (error is not ManagedPipePeerRejectedException && (error is IOException or TimeoutException)) { }
            if (ownedProcess is not null && !ownedProcess.HasExited && string.Equals(ownedProfile, profile, StringComparison.OrdinalIgnoreCase))
                throw new IOException("The owned account helper is still starting or unavailable; a duplicate helper will not be launched.");
            if (string.Equals(failedProfile, profile, StringComparison.OrdinalIgnoreCase) && DateTimeOffset.UtcNow < nextStartAttempt)
                throw new IOException("The account helper could not start; a retry is temporarily deferred.");
            using var preparation = OpenProfilePreparation(profile);
            // A failed component generation must not be left mixed merely
            // because the next runtime download is unavailable.
            RecoverExtensionSet(profile, Path.Combine(profile, "extensions"));
            diagnostics?.Invoke("profile-preparation-locked");
            var selected = await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, runtime, !explicitRuntime, token).ConfigureAwait(false);
            token.ThrowIfCancellationRequested();
            var xpi = ThunderbirdBridge.InstallHost(managed: true, expectedHost);
            PrepareProfileUnderGate(profile, runtime, xpi, System.Globalization.CultureInfo.CurrentUICulture.Name);
            var start = CreateStartInfo(selected.Executable, profile);
            if (diagnostics is not null) start.Environment["MAGNOLIE_ACCOUNT_PROBE_TRACE"] = profile;
            attemptedProfile = profile;
            ownedProcess?.Dispose();
            // Let Thunderbird acquire its native lock; retain our cross-process
            // preparation gate until readiness (or a failed startup) is known.
            preparation.ReleaseRuntimeLock();
            ownedProcess = Process.Start(start) ?? throw new IOException("Could not start account helper.");
            diagnostics?.Invoke("started-pid=" + ownedProcess.Id.ToString(CultureInfo.InvariantCulture));
            ownedProfile = profile;
            if (diagnostics is not null) ownedProcess.ErrorDataReceived += (_, data) =>
            {
                if (data.Data?.StartsWith("JavaScript error:", StringComparison.Ordinal) == true ||
                    data.Data?.Contains("tbsync", StringComparison.OrdinalIgnoreCase) == true) diagnostics(data.Data!);
            };
            // The account runtime must not inherit the caller's console pipes.
            // Its provider diagnostics may contain account identifiers, so do
            // not relay them into the organizer log or the parent process.
            ownedProcess.BeginOutputReadLine(); ownedProcess.BeginErrorReadLine();
            using var startup = CancellationTokenSource.CreateLinkedTokenSource(token);
            startup.CancelAfter(TimeSpan.FromSeconds(45));
            string? previousReadiness = null;
            while (true)
            {
                startup.Token.ThrowIfCancellationRequested();
                // Mozilla's Windows launcher may successfully hand off to a
                // child process and exit before extension startup completes.
                if (ownedProcess.HasExited && ownedProcess.ExitCode != 0)
                    throw new IOException($"The account helper exited before it was ready (0x{ownedProcess.ExitCode:X8}).");
                try
                {
                    var ready = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, startup.Token, 500,
                        managed: true, testPipeName: testPipeName, expectedManagedHost: expectedHost,
                        expectedManagedProfile: profile, packagedManagedRuntime: runtime, preferInstalledManagedRuntime: !explicitRuntime,
                        expectedBrowserExecutable: selected.Executable);
                    var readiness = $"managed={ready["managed"]}, provider={ready["providerReady"]}";
                    if (readiness != previousReadiness) { diagnostics?.Invoke(readiness); previousReadiness = readiness; }
                    if (ready["managed"]?.GetValue<bool>() != true ||
                        !string.Equals(Path.GetFullPath(ready["profile"]!.GetValue<string>()), Path.GetFullPath(profile), StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException();
                    var runtimePid = ready["pid"]!.GetValue<int>();
                    if (runtimePid != ownedProcess.Id) { ownedProcess.Dispose(); ownedProcess = Process.GetProcessById(runtimePid); }
                    MailWindows(ready, hide: true);
                    if (ready["ready"]?.GetValue<bool>() != true) { await Task.Delay(300, startup.Token).ConfigureAwait(false); continue; }
                    failedProfile = null;
                    return;
                }
                catch (Exception error) when (error is not ManagedPipePeerRejectedException && (error is IOException or TimeoutException))
                { await Task.Delay(300, startup.Token).ConfigureAwait(false); }
            }
        }
        catch
        {
            if (attemptedProfile is not null) { failedProfile = attemptedProfile; nextStartAttempt = DateTimeOffset.UtcNow.AddMinutes(1); }
            throw;
        }
        finally { StartGate.Release(); }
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
        if (!File.Exists(path)) return false;
        try
        {
            using var existing = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            return false;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return true; }
    }

    internal static async Task BeginSignInAsync(string provider, string email, CancellationToken token)
    {
        if (provider is not ("google" or "personal-ms" or "office365")) throw new ArgumentException();
        if (email.Length > 254 || email.Any(char.IsControl) || !email.Contains('@')) throw new ArgumentException();
        await EnsureStartedAsync(token).ConfigureAwait(false);
        await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "login", ["provider"] = provider, ["email"] = email },
            token, managed: true).ConfigureAwait(false);
    }

    internal static async Task StopAsync()
    {
        await ManagedAccountRuntimeUpdater.StopAsync().ConfigureAwait(false);
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        try
        {
            if (ownedProcess is null && !Enabled) return;
            var running = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, deadline.Token, 500, managed: true);
            if (running["managed"]?.GetValue<bool>() != true ||
                !string.Equals(Path.GetFullPath(running["profile"]!.GetValue<string>()), Path.GetFullPath(ownedProfile ?? Profile), StringComparison.OrdinalIgnoreCase)) return;
            var currentPid = running["pid"]!.GetValue<int>();
            if (ownedProcess is null || ownedProcess.Id != currentPid)
            { ownedProcess?.Dispose(); ownedProcess = Process.GetProcessById(currentPid); }
            await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "shutdown" }, deadline.Token, 500, managed: true);
            await ownedProcess.WaitForExitAsync(deadline.Token);
        }
        catch (Exception error) when (error is IOException or TimeoutException or OperationCanceledException or ArgumentException) { }
        finally { ownedProcess?.Dispose(); ownedProcess = null; ownedProfile = null; }
    }
}
