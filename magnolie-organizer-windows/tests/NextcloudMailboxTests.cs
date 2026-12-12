using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class NextcloudMailboxTests
{
    internal static Task FileAccountAuthorityAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-dav-file-account-");
        try
        {
            var settingsPath = Path.Combine(root.FullName, "config.json");
            var passwordPath = Path.Combine(root.FullName, "credential.dat");
            ISecretProtector protector = OperatingSystem.IsWindows() ? new DpapiCurrentUserProtector() : new FakeProtector();
            NextcloudMailboxSettingsStore Open() => new(settingsPath, passwordPath, protector);
            var store = Open();
            var account = new NextcloudMailboxSettings(true, false, "https://cloud.example/base", "fixture");
            const string initialSecret = "synthetic-only";
            store.SaveConfiguration(account, initialSecret, false);
            var revision = store.ReadSnapshot().Revision;
            var first = store.WithDavFileAccount(revision, identity => identity);
            TestAssert.That(first.Length == 64 && Open().WithDavFileAccount(null, identity => identity) == first,
                "The same saved account lost its durable file binding on reload.");

            store.SaveConfiguration(account with { MailboxActive = true }, "", false);
            TestAssert.Throws<InvalidOperationException>(() => store.WithDavFileAccount(revision, _ => true),
                "A replaced GUI account revision reached the grant operation.");
            TestAssert.That(Open().WithDavFileAccount(null, identity => identity) == first,
                "A mailbox-only setting changed the independent file binding.");
            store.SaveConfiguration(account with { DavActive = false }, "", false);
            TestAssert.Throws<UnauthorizedAccessException>(() => store.WithDavFileAccount(null, _ => true),
                "A disabled DAV account still authorized use of a file grant.");
            store.SaveConfiguration(account, "", false);
            TestAssert.That(Open().WithDavFileAccount(null, identity => identity) == first,
                "Temporary disablement changed the retained credential identity.");

            var replacement = OperatingSystem.IsWindows() ? initialSecret : "different-synthetic-secret";
            store.SaveConfiguration(account, replacement, false);
            var rotated = Open().WithDavFileAccount(null, identity => identity);
            TestAssert.That(rotated != first, "A new protected credential retained the earlier file grant identity.");
            var different = account with { AccountType = "generic-dav", ServerBase = "https://dav.example/files" };
            store.SaveConfiguration(different, replacement, false);
            TestAssert.That(Open().WithDavFileAccount(null, identity => identity) != rotated,
                "Another account acquired the earlier DAV file identity.");
            File.WriteAllText(passwordPath, Convert.ToBase64String(new byte[24]));
            TestAssert.That(store.ReadSnapshot().CredentialPresent, "The fixture must exercise an unreadable stored credential.");
            TestAssert.Throws<CryptographicException>(() => store.WithDavFileAccount(null, _ => true),
                "An unauthenticated protected credential reached the grant operation.");
            store.ClearApplicationPassword();
            TestAssert.Throws<UnauthorizedAccessException>(() => store.WithDavFileAccount(null, _ => true),
                "A removed credential retained DAV file authority.");
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static Task FileFolderGrantsAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-dav-file-grants-");
        try
        {
            ISecretProtector protector = OperatingSystem.IsWindows() ? new DpapiCurrentUserProtector() : new FakeProtector();
            var account = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            var settings = new NextcloudMailboxSettings(true, false, "https://cloud.example/base", "fixture");
            account.SaveConfiguration(settings, "synthetic-only", false);
            var revision = account.ReadSnapshot().Revision;
            var folderPath = Path.Combine(root.FullName, "choice");
            Directory.CreateDirectory(folderPath);
            var local = OperatingSystem.IsWindows() ? DavLocalFolder.Select(DavFileDirection.PhotoUpload, folderPath) :
                new DavLocalFolder(@"C:\Fixture\Choice", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture\Choice", new(1, 2, 3), 4);
            var slots = Path.Combine(root.FullName, "slots");
            DavFileFolderStore Open() => new(account, slots, protector);
            var store = Open();
            var directions = Enum.GetValues<DavFileDirection>();
            var grants = new Dictionary<DavFileDirection, DavFileFolderGrant>();
            foreach (var direction in directions)
            {
                var save = store.Save(revision, direction, null, ["Originals", "Köln"], local);
                var reopened = Open().Read(direction);
                TestAssert.That(reopened?.Id == save.Id && reopened.Remote.SequenceEqual(save.Remote) && reopened.Local == local &&
                    !reopened.ApplyDeletions, $"{direction}: durable scope or default skip-deletions was lost.");
                grants.Add(direction, save);
            }
            TestAssert.That(grants.Values.Select(grant => grant.Id).Distinct().Count() == 4, "Distinct file-DAV directions shared a grant ID.");
            var photo = DavFileDirection.PhotoUpload;
            var video = DavFileDirection.VideoUpload;
            var optedIn = store.SetDeletions(revision, video, grants[video].Revision, true);
            TestAssert.That(optedIn.Id == grants[video].Id && optedIn.Revision != grants[video].Revision &&
                Open().Read(video)?.ApplyDeletions == true && Open().Read(photo)?.ApplyDeletions == false,
                "A deletion change did not preserve the source identity or stay in its direction.");
            TestAssert.Throws<InvalidOperationException>(() => store.SetDeletions(revision, video, grants[video].Revision, false),
                "An old deletion choice overrode a newer choice.");
            TestAssert.Throws<InvalidOperationException>(() => store.Save(revision, video, grants[video].Revision, ["Another"], local),
                "A chooser opened before a deletion decision could replace the scope.");
            var same = store.Save(revision, video, optedIn.Revision, ["Originals", "Köln"], local);
            TestAssert.That(same.Id == optedIn.Id && same.Revision == optedIn.Revision && same.ApplyDeletions,
                "An identical folder choice reset confirmed deletion consent.");
            var newFolder = store.Save(revision, video, optedIn.Revision, ["Another"], local);
            TestAssert.That(newFolder.Id != optedIn.Id && !newFolder.ApplyDeletions, "Another folder inherited deletion consent.");
            TestAssert.Throws<InvalidOperationException>(() => store.Revoke(revision, photo, newFolder.Revision),
                "A different direction's revision revoked a photo grant.");
            TestAssert.Throws<InvalidDataException>(() => store.Save(revision, photo, grants[photo].Revision, ["../outside"], local),
                "The grant store accepted a non-component server path.");
            store.Revoke(revision, photo, grants[photo].Revision);
            TestAssert.That(Open().Read(photo) is null && Open().Read(video)?.Id == newFolder.Id,
                "Revocation affected a separate file-DAV grant.");
            TestAssert.Throws<InvalidOperationException>(() => store.Save(revision, photo, grants[photo].Revision, ["Originals"], local),
                "A revoked selection revived its own slot.");
            var replacement = store.Save(revision, photo, null, ["Originals"], local);
            TestAssert.That(replacement.Id != grants[photo].Id, "A re-grant reused a revoked identifier.");
            var photoSlot = Path.Combine(slots, photo + ".dpapi");
            var videoSlot = Path.Combine(slots, video + ".dpapi");
            TestAssert.That(!File.ReadAllText(photoSlot).Contains(local.Path, StringComparison.Ordinal), "A folder path was persisted in the clear.");
            File.Copy(photoSlot, videoSlot, overwrite: true);
            TestAssert.Throws<InvalidDataException>(() => Open().Read(video), "Moving a protected slot to another direction granted access.");
            var status = Open().ReadAll(revision);
            TestAssert.That(status[video].Unavailable && status[video].Grant is null &&
                !status[photo].Unavailable && status[photo].Grant?.Id == replacement.Id,
                "A damaged slot was projected as an empty slot or hid other directions.");
            account.SaveConfiguration(settings, "replacement-synthetic-secret", false);
            TestAssert.That(Open().Read(photo) is null, "A new credential inherited a protected grant from the earlier credential.");
            TestAssert.Throws<InvalidOperationException>(() => store.Save(revision, photo, null, ["Originals"], local),
                "A changed account kept a pending selection alive.");
            if (OperatingSystem.IsWindows())
            {
                using (local.OpenCurrent(photo)) { }
                Directory.Move(folderPath, folderPath + "-old");
                Directory.CreateDirectory(folderPath);
                TestAssert.Throws<InvalidDataException>(() => local.OpenCurrent(photo).Dispose(),
                    "A different Windows directory inherited the old native folder witness.");
            }
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static Task CredentialIdentityGuardAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-dav-identity-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var original = new NextcloudMailboxSettings(true, false, "https://old.example.test/Cloud", "FixtureUser");
            var changes = new[] { original with { ServerBase = "https://new.example.test/Cloud" },
                original with { User = "DifferentUser" }, original with { User = "fixtureuser" },
                original with { ServerBase = "https://old.example.test/cloud" }, original with { AccountType = "generic-dav" } };
            foreach (var changed in changes)
            {
                var settingsPath = Path.Combine(root, "config.json"); var passwordPath = Path.Combine(root, "credential.dat");
                var store = new NextcloudMailboxSettingsStore(settingsPath, passwordPath, new FakeProtector());
                store.SaveConfiguration(original, "synthetic-identity-secret", false);
                var before = store.ReadSnapshot(); var config = File.ReadAllBytes(settingsPath); var credential = File.ReadAllBytes(passwordPath);
                var rejected = false;
                try { store.SaveConfigurationChecked(changed, "", false, before.Revision); }
                catch (ArgumentException) { rejected = true; }
                if (!rejected)
                {
                    var context = store.Context(mailbox: false); // No HTTP client/request is invoked.
                    TestAssert.That(context.Authorization is null,
                        "#439 reproduced: changed account accepted a retained credential in Context without a new password (no HTTP performed).");
                }
                TestAssert.That(rejected && store.ReadSnapshot() == before && File.ReadAllBytes(settingsPath).SequenceEqual(config) &&
                    File.ReadAllBytes(passwordPath).SequenceEqual(credential), "Rejected identity change altered native config, credential or revision.");
                TestAssert.Throws<ArgumentException>(() => store.SaveConfiguration(changed with { DavActive = false }, "", false),
                    "Inactive identity change rebound a retained credential for later activation.");
                var same = store.SaveConfigurationChecked(original with { ServerBase = "https://OLD.example.test/Cloud/", User = " FixtureUser " }, "", false, before.Revision);
                TestAssert.That(same.Settings == original && File.ReadAllBytes(passwordPath).SequenceEqual(credential), "Canonical unchanged identity lost its retained credential.");
                var replaced = store.SaveConfigurationChecked(changed, "synthetic-explicit-replacement", false, same.Revision);
                TestAssert.That(replaced.Settings == changed && replaced.CredentialPresent && store.Context(mailbox: false).Authorization is not null,
                    "Explicit new credentials could not authorize the new account identity.");
                var cleared = store.SaveConfigurationChecked(original with { DavActive = false }, "", true, replaced.Revision);
                TestAssert.That(!cleared.CredentialPresent && !store.HasApplicationPassword, "Explicit disabled-account deletion retained a foreign credential.");
            }
            var orphanConfig = Path.Combine(root, "orphan-config.json"); var orphanSecret = Path.Combine(root, "orphan-credential.dat");
            var orphanStore = new NextcloudMailboxSettingsStore(orphanConfig, orphanSecret, new FakeProtector());
            orphanStore.SetApplicationPassword("synthetic-orphan-secret");
            var orphanBefore = orphanStore.ReadSnapshot(); var orphanBytes = File.ReadAllBytes(orphanSecret);
            TestAssert.Throws<ArgumentException>(() => orphanStore.SaveConfigurationChecked(original, "", false, orphanBefore.Revision),
                "A new active identity adopted an orphan credential.");
            TestAssert.Throws<ArgumentException>(() => orphanStore.SaveConfiguration(original with { DavActive = false }, "", false),
                "A new inactive identity adopted an orphan credential for later activation.");
            TestAssert.That(!File.Exists(orphanConfig) && orphanStore.ReadSnapshot() == orphanBefore && File.ReadAllBytes(orphanSecret).SequenceEqual(orphanBytes),
                "Rejected orphan adoption changed native files or revision.");
            orphanStore.SaveConfiguration(original, "synthetic-known-secret", false);
            var knownBefore = orphanStore.ReadSnapshot(); var knownConfig = File.ReadAllBytes(orphanConfig); var knownSecret = File.ReadAllBytes(orphanSecret);
            TestAssert.Throws<ArgumentException>(() => orphanStore.SaveConfigurationChecked(original, "", true, knownBefore.Revision),
                "Deleting a password activated an account without credentials.");
            TestAssert.Throws<ArgumentException>(() => orphanStore.SaveConfiguration(original, "synthetic-conflicting-secret", true),
                "Conflicting replace/delete intent was accepted by the ordinary native transaction.");
            TestAssert.That(orphanStore.ReadSnapshot() == knownBefore && File.ReadAllBytes(orphanConfig).SequenceEqual(knownConfig) &&
                File.ReadAllBytes(orphanSecret).SequenceEqual(knownSecret), "Rejected deletion/conflict discarded an existing account or credential.");
            orphanStore.SaveConfiguration(original with { DavActive = false }, "", true);
            var noCredential = orphanStore.ReadSnapshot();
            TestAssert.Throws<ArgumentException>(() => orphanStore.SaveConfigurationChecked(original, "", false, noCredential.Revision),
                "An active account without any stored credential was accepted.");
            TestAssert.That(orphanStore.ReadSnapshot() == noCredential, "Missing-password rejection changed the disabled account.");
            return Task.CompletedTask;
        }
        finally { Directory.Delete(root, true); }
    }

    internal static async Task RunAsync()
    {
        TestServerAndSecretStorage();
        await TestAccountSnapshotAsync();
        await TestOrphanCredentialBindingAsync();
        await TestCheckedAccountSaveAsync();
        await TestCheckedMailboxProbeAsync();
        TestAuthenticatedDocuments();
        await TestWebDavAsync();
        await TestWebDavFailuresAsync();
        await TestDamagedSettingsStatusAsync();
        TestReservedCounterRecovery();
    }

    private static async Task TestCheckedMailboxProbeAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-mailbox-probe-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var store = new NextcloudMailboxSettingsStore(Path.Combine(root, "cfg.json"), Path.Combine(root, "pw.dat"), new FakeProtector());
            store.SaveConfiguration(new(false, true, "https://owned.example.test", "owned-user"), "owned-probe-secret", false);
            var revision = store.ReadSnapshot().Revision;
            var calls = new List<RequestRecord>();
            var mode = "ok";
            using var http = new HttpClient(new RecordingHandler(async request =>
            {
                calls.Add(new(request.Method.Method, request.RequestUri!.AbsoluteUri, request.Headers.Authorization!.ToString(),
                    request.Headers.TryGetValues("If-None-Match", out var match) ? match.Single() : "", "", request.Content is null ? "" : await request.Content.ReadAsStringAsync()));
                if (mode == "change")
                {
                    mode = "ok";
                    store.SaveConfiguration(new(false, true, "https://other-owned.example.test", "other-user"), "owned-other-secret", false);
                }
                return new HttpResponseMessage(request.Method.Method switch
                {
                    "PUT" => mode == "put_fail" ? HttpStatusCode.Forbidden : HttpStatusCode.Created,
                    "DELETE" => mode == "delete_fail" ? HttpStatusCode.InsufficientStorage : HttpStatusCode.NoContent,
                    _ => HttpStatusCode.Created
                });
            }));
            using var mailbox = new NextcloudMailbox(store, http);
            var result = await mailbox.TestAccessCheckedAsync("owned-probe", revision, default);
            TestAssert.That(result.Ok && result.Passed && result.Revision == revision && calls.Select(value => value.Method).SequenceEqual(
                new[] { "MKCOL", "MKCOL", "MKCOL", "MKCOL", "MKCOL", "MKCOL", "PUT", "DELETE" }), "Checked probe did not reuse actual GUI MKCOL/PUT/DELETE.");
            TestAssert.That(calls[^2].Uri == calls[^1].Uri && calls[^2].IfNoneMatch == "*" && calls[^2].Body == "{\"format\":\"magnolie-write-test\"}", "Probe lost random URI/conditional PUT/delete binding.");
            foreach (var (failure, code) in new[] { ("put_fail", "http_403"), ("delete_fail", "http_507") })
            {
                calls.Clear(); mode = failure;
                result = await mailbox.TestAccessCheckedAsync("owned-probe", revision, default);
                TestAssert.That(result.Ok && !result.Passed && result.ErrorCode == code && calls[^1].Method == "DELETE", "Failed PUT/DELETE was reported as a passing probe.");
            }
            calls.Clear(); mode = "change";
            result = await mailbox.TestAccessCheckedAsync("owned-probe", revision, default);
            TestAssert.That(!result.Ok && result.Code == "conflict" && calls.Count == 8 && calls.All(value => new Uri(value.Uri).Host == "owned.example.test") && calls.Select(value => value.Authorization).Distinct().Count() == 1,
                "Account change redirected the in-flight mailbox test or escaped its revision check.");
            var count = calls.Count;
            result = await mailbox.TestAccessCheckedAsync("owned-probe", revision, default);
            TestAssert.That(!result.Ok && result.Code == "conflict" && calls.Count == count, "Stale probe wrote remotely.");
        }
        finally { Directory.Delete(root, true); }
    }

    private static async Task TestAccountSnapshotAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-dav-account-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var paths = new WindowsPaths(root);
            var store = new NextcloudMailboxSettingsStore(paths.BaumMailboxSettings, paths.BaumMailboxPassword, new FakeProtector());
            var empty = store.ReadSnapshot();
            TestAssert.That(empty.Settings is null && !empty.CredentialPresent && empty.Revision.Length == 64 && store.ReadSnapshot().Revision == empty.Revision, "Empty account snapshot was not stable.");
            var settings = new NextcloudMailboxSettings(false, false, "https://owned.example.test", "owned-reader");
            store.SaveConfiguration(settings, "owned-secret-alpha", false);
            var first = store.ReadSnapshot();
            var secondStore = new NextcloudMailboxSettingsStore(paths.BaumMailboxSettings, paths.BaumMailboxPassword, new FakeProtector());
            TestAssert.That(first.CredentialPresent && first.Revision != empty.Revision && secondStore.ReadSnapshot().Revision == first.Revision, "Actual config/protected-credential snapshot did not share a stable process revision.");
            var publicConfig = File.ReadAllText(paths.BaumMailboxSettings);
            store.SaveConfiguration(settings, "owned-secret-beta", false);
            var changed = store.ReadSnapshot();
            TestAssert.That(changed.Revision != first.Revision && File.ReadAllText(paths.BaumMailboxSettings) == publicConfig, "Credential replacement was invisible to the account revision.");
            JsonObject? status = null;
            using var coordinator = new MagnolienbaumCoordinator(paths, (_, payload) =>
            {
                status = JsonSerializer.SerializeToNode(payload)!.AsObject(); return Task.CompletedTask;
            });
            await coordinator.ReportMailboxStatusAsync(requestId: "owned-metadata-request");
            TestAssert.That(status?["requestId"]?.GetValue<string>() == "owned-metadata-request" && status?["revision"]?.GetValue<string>() == changed.Revision && status?["kennwortVorhanden"]?.GetValue<bool>() == true, "GUI account status did not correlate the actual protected-store snapshot.");
            var serialized = status!.ToJsonString();
            TestAssert.That(!serialized.Contains("owned-secret-alpha", StringComparison.Ordinal) && !serialized.Contains("owned-secret-beta", StringComparison.Ordinal) && !serialized.Contains(File.ReadAllText(paths.BaumMailboxPassword), StringComparison.Ordinal), "Public account status disclosed a credential or protected blob.");
            TestAssert.That(File.ReadAllText(paths.BaumMailboxSettings) == publicConfig, "Account status changed persisted settings.");
            File.WriteAllText(paths.BaumMailboxSettings, "{damaged");
            await coordinator.ReportMailboxStatusAsync(requestId: "owned-invalid-request");
            TestAssert.That(status?["requestId"]?.GetValue<string>() == "owned-invalid-request" && status?["revision"] is null && !string.IsNullOrEmpty(status?["fehler"]?.GetValue<string>()), "Invalid account settings were reported as a valid revision.");
        }
        finally { Directory.Delete(root, true); }
    }

    private static async Task TestOrphanCredentialBindingAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-dav-orphan-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var paths = new WindowsPaths(root);
            var store = new NextcloudMailboxSettingsStore(paths.BaumMailboxSettings, paths.BaumMailboxPassword, new FakeProtector());
            store.SetApplicationPassword("owned-orphan-credential");
            var originalBlob = File.ReadAllText(paths.BaumMailboxPassword);
            JsonObject? status = null;
            using var coordinator = new MagnolienbaumCoordinator(paths, (_, payload) =>
            {
                status = JsonSerializer.SerializeToNode(payload)!.AsObject(); return Task.CompletedTask;
            });
            await coordinator.SaveMailboxAsync(true, false, "https://new-owned.example.test", "new-owned-user", "", false);
            TestAssert.That(!File.Exists(paths.BaumMailboxSettings) && !string.IsNullOrEmpty(status?["fehler"]?.GetValue<string>()) && File.ReadAllText(paths.BaumMailboxPassword) == originalBlob,
                "A new DAV endpoint accepted an unbound orphan credential without a newly supplied password.");
            await coordinator.SaveMailboxAsync(false, false, "https://new-owned.example.test", "new-owned-user", "", false);
            TestAssert.That(!File.Exists(paths.BaumMailboxSettings) && !string.IsNullOrEmpty(status?["fehler"]?.GetValue<string>()), "An inactive new endpoint silently retained the unbound credential for later activation.");
            await coordinator.SaveMailboxAsync(false, false, "https://new-owned.example.test", "new-owned-user", "", true);
            TestAssert.That(store.Load() is { DavActive: false, MailboxActive: false, User: "new-owned-user" } && !store.HasApplicationPassword && string.IsNullOrEmpty(status?["fehler"]?.GetValue<string>()), "Explicit deletion could not safely clear the orphan credential while saving a disabled account.");
            var known = new NextcloudMailboxSettings(false, false, "https://known-owned.example.test", "known-owned-user");
            store.SaveConfiguration(known, "owned-known-credential", false);
            var knownConfig = File.ReadAllText(paths.BaumMailboxSettings); var knownBlob = File.ReadAllText(paths.BaumMailboxPassword);
            await coordinator.SaveMailboxAsync(true, false, "https://other-owned.example.test", "other-owned-user", "", false);
            TestAssert.That(File.ReadAllText(paths.BaumMailboxSettings) == knownConfig && File.ReadAllText(paths.BaumMailboxPassword) == knownBlob && !string.IsNullOrEmpty(status?["fehler"]?.GetValue<string>()), "Changed configured endpoint reused a previous account credential.");
            await coordinator.SaveMailboxAsync(true, false, known.ServerBase, known.User, "", false);
            TestAssert.That(store.Load() is { DavActive: true, User: "known-owned-user" } && store.HasApplicationPassword && File.ReadAllText(paths.BaumMailboxPassword) == knownBlob && string.IsNullOrEmpty(status?["fehler"]?.GetValue<string>()), "The unchanged known account could not retain its own credential.");
        }
        finally { Directory.Delete(root, true); }
    }

    private static async Task TestCheckedAccountSaveAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-dav-checked-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var paths = new WindowsPaths(root);
            var store = new NextcloudMailboxSettingsStore(paths.BaumMailboxSettings, paths.BaumMailboxPassword, new FakeProtector());
            var target = new NextcloudMailboxSettings(false, false, "https://checked-owned.example.test/", " owned-reader ");
            var first = store.SaveConfigurationChecked(target, "owned-checked-secret", false, store.ReadSnapshot().Revision);
            TestAssert.That(first.Settings is { ServerBase: "https://checked-owned.example.test", User: "owned-reader" } && first.CredentialPresent, "Checked account save did not verify normalized settings/credential.");
            var same = store.SaveConfigurationChecked(target, "owned-checked-secret", false, first.Revision);
            TestAssert.That(same.Revision != first.Revision, "Same credential rewrite exposed a stable value fingerprint instead of a fresh version.");
            var beforeSettings = File.ReadAllText(paths.BaumMailboxSettings); var beforeSecret = File.ReadAllText(paths.BaumMailboxPassword);
            TestAssert.Throws<InvalidOperationException>(() => store.SaveConfigurationChecked(target, "owned-new-secret", false, first.Revision), "Obsolete native revision accepted a credential change.");
            TestAssert.That(File.ReadAllText(paths.BaumMailboxSettings) == beforeSettings && File.ReadAllText(paths.BaumMailboxPassword) == beforeSecret, "Rejected stale write changed native files.");
            var retained = store.SaveConfigurationChecked(target with { DavActive = true }, "", false, same.Revision);
            TestAssert.That(retained.CredentialPresent && File.ReadAllText(paths.BaumMailboxPassword) == beforeSecret, "Checked flag change replaced a retained credential.");
            var cleared = store.SaveConfigurationChecked(target, "", true, retained.Revision);
            TestAssert.That(!cleared.CredentialPresent && !store.HasApplicationPassword, "Checked deletion did not verify actual credential removal.");
            var inconsistent = new NextcloudMailboxSettingsStore(paths.BaumMailboxSettings, paths.BaumMailboxPassword, new WrongReadbackProtector());
            TestAssert.Throws<InvalidOperationException>(() => inconsistent.SaveConfigurationChecked(target, "owned-write-mismatch", false, cleared.Revision), "Incorrect credential readback was accepted as verified.");
            store.ClearApplicationPassword();
            store.SaveConfiguration(target, "owned-existing-secret", false);
            JsonObject? status = null;
            using var coordinator = new MagnolienbaumCoordinator(paths, (_, payload) =>
            {
                status = JsonSerializer.SerializeToNode(payload)!.AsObject(); return Task.CompletedTask;
            });
            var revision = store.ReadSnapshot().Revision;
            await coordinator.SaveMailboxAsync(true, false, "https://checked-owned.example.test", "owned-reader", "", false, "nextcloud", "owned-correlated-save", revision);
            TestAssert.That(status?["requestId"]?.GetValue<string>() == "owned-correlated-save" && status?["ok"]?.GetValue<bool>() == true && status?["persisted"]?.GetValue<bool>() == true && status?["verified"]?.GetValue<bool>() == true && status?["revision"]?.GetValue<string>() == store.ReadSnapshot().Revision,
                "Coordinator did not correlate and verify the actual native save.");
            await coordinator.SaveMailboxAsync(false, false, "https://checked-owned.example.test", "owned-reader", "", false, "nextcloud", "owned-stale-save", revision);
            TestAssert.That(status?["code"]?.GetValue<string>() == "conflict" && status?["persisted"]?.GetValue<bool>() == false && status?["verified"]?.GetValue<bool>() == false, "Coordinator falsely acknowledged stale native changes.");
            TestAssert.That(!status!.ToJsonString().Contains("owned-existing-secret", StringComparison.Ordinal), "Correlated account save returned a secret.");
        }
        finally { Directory.Delete(root, true); }
    }

    private sealed class WrongReadbackProtector : ISecretProtector
    {
        public byte[] Protect(byte[] plain) => new byte[] { 17, 19, 23 };
        public byte[] Unprotect(byte[] encrypted) => Encoding.UTF8.GetBytes("owned-wrong-readback");
    }

    private static void TestServerAndSecretStorage()
    {
        using (var statusCommand = BridgeDispatcherContract.Parse("{\"cmd\":\"baum_briefkasten_status\"}")) { }
        using (var testCommand = BridgeDispatcherContract.Parse("{\"cmd\":\"baum_briefkasten_pruefen\"}")) { }
        using (var saveCommand = BridgeDispatcherContract.Parse("{\"cmd\":\"baum_briefkasten_speichern\",\"davAktiv\":true,\"briefkastenAktiv\":false,\"url\":\"https://cloud.example\",\"benutzer\":\"user\",\"anwendungskennwort\":\"\",\"kennwortLoeschen\":false}")) { }
        using (var genericDavSaveCommand = BridgeDispatcherContract.Parse("{\"cmd\":\"baum_briefkasten_speichern\",\"davAktiv\":true,\"briefkastenAktiv\":false,\"url\":\"https://dav.example\",\"benutzer\":\"user\",\"anwendungskennwort\":\"secret\",\"kennwortLoeschen\":false,\"kontoArt\":\"generic-dav\"}")) { }
        TestAssert.Throws<InvalidDataException>(() => BridgeDispatcherContract.Parse(
            "{\"cmd\":\"baum_briefkasten_speichern\",\"davAktiv\":true,\"briefkastenAktiv\":false,\"url\":\"https://cloud.example\",\"benutzer\":\"user\",\"kennwortLoeschen\":false}"),
            "Der Briefkastenvertrag akzeptierte einen Speicherbefehl ohne Kennwortfeld.");
        foreach (var invalid in new[]
                 {
                     "http://cloud.example", "//cloud.example", "https://user@cloud.example", "https://cloud.example?q=1",
                     "https://cloud.example/#fragment"
                 })
            TestAssert.Throws<ArgumentException>(() => NextcloudMailbox.ValidateServer(invalid), $"Unsichere Serverbasis akzeptiert: {invalid}");

        var root = Path.Combine(Path.GetTempPath(), $"magnolie-webdav-secret-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            var settingsPath = Path.Combine(root, "settings.json");
            var passwordPath = Path.Combine(root, "password.dpapi");
            var store = new NextcloudMailboxSettingsStore(settingsPath, passwordPath, new FakeProtector());
            store.Save(new NextcloudMailboxSettings(true, "https://cloud.example/nextcloud/", "ä user"));
            store.SetApplicationPassword("app-secret-cleartext");
            var loaded = store.Load();
            TestAssert.That(loaded is { DavActive: true, MailboxActive: true, ServerBase: "https://cloud.example/nextcloud", User: "ä user" } && store.HasApplicationPassword,
                "Separate Nextcloud-Einstellungen wurden nicht korrekt gespeichert.");
            File.WriteAllText(settingsPath, "{\"aktiv\":true,\"server\":\"https://cloud.example/nextcloud\",\"benutzer\":\"ä user\"}");
            loaded = store.Load();
            TestAssert.That(loaded is { DavActive: true, MailboxActive: true },
                "Die bisherige Nextcloud-Aktivierung wurde nicht auf DAV und Briefkasten migriert.");
            TestAssert.That(!File.ReadAllText(settingsPath).Contains("secret", StringComparison.Ordinal) &&
                !File.ReadAllText(passwordPath).Contains("app-secret-cleartext", StringComparison.Ordinal),
                "Das Anwendungskennwort wurde im Klartext abgelegt.");
            TestAssert.That(typeof(NextcloudMailboxSettingsStore).GetMethods(
                    System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)
                .Where(method => method.Name.Contains("Password", StringComparison.Ordinal))
                .All(method => method.ReturnType == typeof(void) || method.ReturnType == typeof(bool)),
                "Die Settings-API gibt das Anwendungskennwort zurück.");
            using (var timedMailbox = new NextcloudMailbox(store))
            {
                var mailboxHttp = (HttpClient)typeof(NextcloudMailbox).GetField("http",
                    System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(timedMailbox)!;
                TestAssert.That(mailboxHttp.Timeout == TimeSpan.FromSeconds(12),
                    "Der native WebDAV-Client besitzt kein kurzes Zeitlimit.");
            }
            using (var handler = NextcloudMailbox.CreateHandler())
                TestAssert.That(!handler.AllowAutoRedirect,
                    "Der native WebDAV-Client würde Basic Auth über eine Weiterleitung tragen.");
            var context = store.Context();
            store.Save(new NextcloudMailboxSettings(true, "https://other.example", "other"));
            store.SetApplicationPassword("other-password");
            TestAssert.That(context.Settings.ServerBase == "https://cloud.example/nextcloud" &&
                context.Authorization is not null && Encoding.UTF8.GetString(Convert.FromBase64String(context.Authorization.Parameter!)) == "ä user:app-secret-cleartext",
                "WebDAV-Ziel und Basic Auth stammen nicht aus demselben atomaren Einstellungssnapshot.");
            store.Save(new NextcloudMailboxSettings(true, "https://cloud.example/nextcloud", "ä user"));
            store.SetApplicationPassword("app-secret-cleartext");

            var unsafeStore = new NextcloudMailboxSettingsStore(settingsPath, Path.Combine(root, "unsafe"), new PlaintextProtector());
            TestAssert.Throws<CryptographicException>(() => unsafeStore.SetApplicationPassword("must-not-write"),
                "Ein Protector mit Klartextausgabe wurde akzeptiert.");
            TestAssert.That(!File.Exists(Path.Combine(root, "unsafe")), "Klartext wurde trotz fehlgeschlagenem Schutz geschrieben.");
            var settingsBeforeFailure = File.ReadAllText(settingsPath);
            var passwordBeforeFailure = File.ReadAllText(passwordPath);
            var failingStore = new NextcloudMailboxSettingsStore(settingsPath, passwordPath, new ThrowingProtector());
            TestAssert.Throws<CryptographicException>(() => failingStore.SaveConfiguration(
                new NextcloudMailboxSettings(true, "https://changed.example", "changed"), "new-password", false),
                "Fehlgeschlagener Briefkasten-Commit wurde angenommen.");
            TestAssert.That(File.ReadAllText(settingsPath) == settingsBeforeFailure &&
                File.ReadAllText(passwordPath) == passwordBeforeFailure,
                "Fehlgeschlagener Briefkasten-Commit veränderte die vorherige Konfiguration.");
            store.ClearApplicationPassword();
            TestAssert.That(!store.HasApplicationPassword, "Das geschützte Kennwort konnte nicht entfernt werden.");
        }
        finally { try { Directory.Delete(root, true); } catch (Exception) { } }
    }

    private static void TestAuthenticatedDocuments()
    {
        var id = Enumerable.Range(0, 16).Select(value => (byte)value).ToArray();
        var key = Enumerable.Range(1, 32).Select(value => (byte)value).ToArray();
        TestAssert.That(MagnolienbaumCoordinator.DirectUnavailable(new HttpRequestException("offline")) &&
            MagnolienbaumCoordinator.DirectUnavailable(new TaskCanceledException("timeout")) &&
            !MagnolienbaumCoordinator.DirectUnavailable(new HttpRequestException("antwort", null, HttpStatusCode.ServiceUnavailable)) &&
            !MagnolienbaumCoordinator.DirectUnavailable(new InvalidDataException("Antwort zu groß")),
            "HTTP-Antworten wurden fälschlich als Nichterreichbarkeit für den Briefkasten eingestuft.");
        var document = NextcloudMailboxProtocol.CreateMessage(id, "alpha", "beta", new JsonObject { ["text"] = "Blüte" }, key);
        TestAssert.That(NextcloudMailboxProtocol.ReadSender(document, id, "beta") == "alpha" &&
            NextcloudMailboxProtocol.ReadMessage(document, id, "alpha", "beta", key)["text"]?.GetValue<string>() == "Blüte",
            "Authentisierte WebDAV-Nachricht ließ sich nicht lesen.");
        var tampered = JsonNode.Parse(document)!.AsObject();
        tampered["inhalt"]!["text"] = "verändert";
        TestAssert.Throws<CryptographicException>(() => NextcloudMailboxProtocol.ReadMessage(
            MagnolienbaumCrypto.Canonical(tampered), id, "alpha", "beta", key), "Manipulierte WebDAV-Nachricht wurde akzeptiert.");

        var receipt = NextcloudMailboxProtocol.CreateReceipt(id, "beta", "alpha", key);
        NextcloudMailboxProtocol.VerifyReceipt(receipt, id, "beta", "alpha", key);
        var changedReceipt = JsonNode.Parse(receipt)!.AsObject();
        changedReceipt["transportId"] = MagnolienbaumCrypto.Base64Url(RandomNumberGenerator.GetBytes(16));
        TestAssert.Throws<CryptographicException>(() => NextcloudMailboxProtocol.VerifyReceipt(
            MagnolienbaumCrypto.Canonical(changedReceipt), id, "beta", "alpha", key), "Manipulierte WebDAV-Quittung wurde akzeptiert.");
        TestAssert.That(NextcloudMailboxProtocol.StableId(id) == "000102030405060708090a0b0c0d0e0f",
            "Der stabile WebDAV-Dateiname ist nicht deterministisch.");
    }

    private static async Task TestWebDavAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-webdav-http-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            var store = new NextcloudMailboxSettingsStore(Path.Combine(root, "settings.json"), Path.Combine(root, "password.dpapi"), new FakeProtector());
            store.Save(new NextcloudMailboxSettings(true, "https://cloud.example/nc", "a b@example.test"));
            store.SetApplicationPassword("application-password");
            var requests = new List<RequestRecord>();
            var putCount = 0;
            var id = Enumerable.Range(0, 16).Select(value => (byte)value).ToArray();
            var listedId = Enumerable.Range(16, 16).Select(value => (byte)value).ToArray();
            using var http = new HttpClient(new RecordingHandler(async request =>
            {
                requests.Add(new RequestRecord(request.Method.Method, request.RequestUri!.AbsoluteUri,
                    request.Headers.Authorization?.ToString() ?? "",
                    request.Headers.TryGetValues("If-None-Match", out var match) ? match.Single() : "",
                    request.Headers.TryGetValues("Depth", out var depth) ? depth.Single() : "",
                    request.Content is null ? "" : await request.Content.ReadAsStringAsync()));
                if (request.Method.Method == "MKCOL") return new HttpResponseMessage(HttpStatusCode.Created);
                if (request.Method == HttpMethod.Put) return new HttpResponseMessage(++putCount == 1 ? HttpStatusCode.Created : HttpStatusCode.PreconditionFailed);
                if (request.Method.Method == "PROPFIND") return Xml(HttpStatusCode.MultiStatus,
                    $"<?xml version=\"1.0\"?><d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>/nc/remote.php/dav/files/user/Magnolie/baum-1/nachrichten/beta/</d:href><d:status>HTTP/1.1 200 OK</d:status></d:response><d:response><d:href>/nc/remote.php/dav/files/user/Magnolie/baum-1/nachrichten/beta/{NextcloudMailboxProtocol.StableId(listedId)}.json</d:href><d:status>HTTP/1.1 200 OK</d:status></d:response><d:response><d:href>/nc/remote.php/dav/files/user/Magnolie/baum-1/nachrichten/beta/not-a-message.txt</d:href><d:status>HTTP/1.1 200 OK</d:status></d:response></d:multistatus>");
                return new HttpResponseMessage(HttpStatusCode.NotFound);
            }));
            using var mailbox = new NextcloudMailbox(store, http);
            await mailbox.EnsureHierarchyAsync("beta", CancellationToken.None);
            var first = await mailbox.UploadAsync(id, "alpha", "beta", new JsonObject { ["x"] = 1 }, new byte[32], CancellationToken.None);
            var duplicate = await mailbox.UploadAsync(id, "alpha", "beta", new JsonObject { ["x"] = 1 }, new byte[32], CancellationToken.None);
            var listed = await mailbox.ListIncomingAsync("beta", CancellationToken.None);

            var expectedBasic = "Basic " + Convert.ToBase64String(Encoding.UTF8.GetBytes("a b@example.test:application-password"));
            TestAssert.That(requests.All(value => value.Authorization == expectedBasic), "Basic Auth wurde nicht ausschließlich/konsistent im Header gesetzt.");
            TestAssert.That(requests.All(value => !value.Uri.Contains("application-password", StringComparison.Ordinal)) &&
                requests[0].Uri == "https://cloud.example/nc/remote.php/dav/files/a%20b%40example.test/Magnolie/" &&
                requests[5].Uri.EndsWith("/Magnolie/baum-1/quittungen/beta/", StringComparison.Ordinal),
                "WebDAV-Basis, Benutzer-Escaping oder MKCOL-Hierarchie ist falsch.");
            TestAssert.That(first && !duplicate && requests.Where(value => value.Method == "PUT").All(value => value.IfNoneMatch == "*"),
                "PUT If-None-Match oder idempotentes HTTP 412 ist falsch.");
            TestAssert.That(requests.Single(value => value.Method == "PROPFIND").Depth == "1" && listed.Count == 1 && listed[0].SequenceEqual(listedId),
                "PROPFIND Depth 1 wurde nicht sicher ausgewertet.");

            using var hostileHttp = new HttpClient(new RecordingHandler(_ => Task.FromResult(Xml(HttpStatusCode.MultiStatus,
                "<?xml version=\"1.0\"?><!DOCTYPE x [<!ENTITY e SYSTEM \"file:///etc/passwd\">]><d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>&e;</d:href></d:response></d:multistatus>"))));
            using var hostileMailbox = new NextcloudMailbox(store, hostileHttp);
            await TestAssert.ThrowsAsync<System.Xml.XmlException>(() => hostileMailbox.ListIncomingAsync("beta", CancellationToken.None),
                "PROPFIND erlaubte eine DTD bzw. einen externen Resolver.");
        }
        finally { try { Directory.Delete(root, true); } catch (Exception) { } }
    }

    private static async Task TestWebDavFailuresAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-webdav-errors-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            var store = new NextcloudMailboxSettingsStore(Path.Combine(root, "settings.json"),
                Path.Combine(root, "password.dpapi"), new FakeProtector());
            store.Save(new NextcloudMailboxSettings(true, "https://cloud.example", "user"));
            store.SetApplicationPassword("application-password");

            foreach (var status in new[] { HttpStatusCode.Unauthorized, HttpStatusCode.Forbidden,
                         HttpStatusCode.NotFound, HttpStatusCode.InsufficientStorage, HttpStatusCode.MovedPermanently,
                         HttpStatusCode.Redirect })
            {
                var calls = 0;
                using var http = new HttpClient(new RecordingHandler(_ =>
                { calls++; return Task.FromResult(new HttpResponseMessage(status)); }));
                using var mailbox = new NextcloudMailbox(store, http);
                try
                {
                    await mailbox.EnsureHierarchyAsync("beta", CancellationToken.None);
                    throw new InvalidOperationException($"WebDAV-Status {(int)status} wurde akzeptiert.");
                }
                catch (HttpRequestException error)
                {
                    TestAssert.That(error.StatusCode == status && calls == 1,
                        $"WebDAV-Status {(int)status} wurde nicht unverändert und ohne Redirect gemeldet.");
                }
            }

            using (var existingHttp = new HttpClient(new RecordingHandler(_ =>
                       Task.FromResult(new HttpResponseMessage(HttpStatusCode.MethodNotAllowed)))))
            using (var existingMailbox = new NextcloudMailbox(store, existingHttp))
                await existingMailbox.EnsureHierarchyAsync("beta", CancellationToken.None);

            using (var timeoutHttp = new HttpClient(new RecordingHandler(_ =>
                       Task.FromException<HttpResponseMessage>(new TaskCanceledException("Frist abgelaufen")))))
            using (var timeoutMailbox = new NextcloudMailbox(store, timeoutHttp))
                await TestAssert.ThrowsAsync<TaskCanceledException>(() =>
                    timeoutMailbox.EnsureHierarchyAsync("beta", CancellationToken.None),
                    "Eine WebDAV-Zeitüberschreitung wurde verschluckt.");

            using (var brokenHttp = new HttpClient(new RecordingHandler(_ => Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                   { Content = new BrokenContent() }))))
            using (var brokenMailbox = new NextcloudMailbox(store, brokenHttp))
                await TestAssert.ThrowsAsync<HttpRequestException>(() => brokenMailbox.GetIncomingDocumentAsync("beta", new byte[16], CancellationToken.None),
                    "Ein Übertragungsabbruch mitten im WebDAV-Dokument wurde akzeptiert.");
        }
        finally { try { Directory.Delete(root, true); } catch (Exception) { } }
    }

    private static async Task TestDamagedSettingsStatusAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-webdav-status-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            var paths = new WindowsPaths(root);
            File.WriteAllText(paths.BaumMailboxSettings, "{kaputt");
            JsonObject? status = null;
            using var coordinator = new MagnolienbaumCoordinator(paths, (_, payload) =>
            {
                status = JsonSerializer.SerializeToNode(payload)!.AsObject();
                return Task.CompletedTask;
            });
            await coordinator.ReportMailboxStatusAsync();
            TestAssert.That(status?["zustand"]?.GetValue<string>() == "unvollstaendig" &&
                !string.IsNullOrWhiteSpace(status?["fehler"]?.GetValue<string>()),
                "Eine beschädigte Briefkastenkonfiguration verhinderte die Statusantwort.");
        }
        finally { try { Directory.Delete(root, true); } catch (Exception) { } }
    }

    private static void TestReservedCounterRecovery()
    {
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-webdav-counter-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            var paths = new WindowsPaths(root);
            var store = new MagnolienbaumStore(paths);
            var state = store.LoadOrCreate();
            state["partner"]!.AsArray().Add(new JsonObject { ["kennung"] = "beta", ["name"] = "Beta",
                ["oeffentlich"] = Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)), ["zaehler_raus"] = 2 });
            store.SaveState(state);
            store.SaveOutbox(new JsonArray(new JsonObject { ["an"] = "beta", ["briefZaehler"] = 7,
                ["briefUmschlag"] = new JsonObject { ["magnolie"] = "baum-1" } }));
            using var coordinator = new MagnolienbaumCoordinator(paths, (_, _) => Task.CompletedTask);
            var recovered = store.LoadOrCreate()["partner"]!.AsArray()[0]!["zaehler_raus"]!.GetValue<long>();
            TestAssert.That(recovered == 7,
                "Ein vor dem Absturz reservierter Briefkastenzähler wurde beim Neustart nicht rekonstruiert.");
        }
        finally { try { Directory.Delete(root, true); } catch (Exception) { } }
    }

    private static HttpResponseMessage Xml(HttpStatusCode status, string xml) => new(status)
    {
        Content = new StringContent(xml, Encoding.UTF8, "application/xml")
    };

    private sealed record RequestRecord(string Method, string Uri, string Authorization, string IfNoneMatch, string Depth, string Body);

    private sealed class RecordingHandler(Func<HttpRequestMessage, Task<HttpResponseMessage>> response) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) => response(request);
    }

    private sealed class BrokenContent : HttpContent
    {
        protected override Task SerializeToStreamAsync(Stream stream, TransportContext? context) =>
            Task.FromException(new IOException("Verbindung während der Übertragung abgebrochen."));
        protected override bool TryComputeLength(out long length) { length = 0; return false; }
    }

    private sealed class FakeProtector : ISecretProtector
    {
        public byte[] Protect(byte[] plain) => new byte[] { 0x44, 0x50, 0x41, 0x50, 0x49 }.Concat(plain.Reverse()).ToArray();
        public byte[] Unprotect(byte[] protectedData)
        {
            if (!protectedData.AsSpan(0, 5).SequenceEqual(new byte[] { 0x44, 0x50, 0x41, 0x50, 0x49 })) throw new CryptographicException();
            return protectedData[5..].Reverse().ToArray();
        }
    }

    private sealed class PlaintextProtector : ISecretProtector
    {
        public byte[] Protect(byte[] plain) => plain.ToArray();
        public byte[] Unprotect(byte[] protectedData) => protectedData.ToArray();
    }

    private sealed class ThrowingProtector : ISecretProtector
    {
        public byte[] Protect(byte[] plain) => throw new CryptographicException("simulierter Schutzfehler");
        public byte[] Unprotect(byte[] protectedData) => throw new CryptographicException();
    }
}
