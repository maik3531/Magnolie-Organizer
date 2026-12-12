using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class NextcloudDavTests
{
    internal static async Task FileOnlyAccountReachabilityAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-");
        try
        {
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), new Protector());
            foreach (var provider in new[] { "nextcloud", "generic-dav" })
            {
                var account = new NextcloudMailboxSettings(true, false, "https://cloud.example/nested", "fixture name")
                    { AccountType = provider };
                settings.SaveConfiguration(account, "synthetic-only", false);
                var folder = provider == "nextcloud" ? "/nested/remote.php/dav/files/fixture%20name/" : "/nested/";
                var userdav = "Basic " + Convert.ToBase64String(Encoding.UTF8.GetBytes("fixture name:synthetic-only"));
                foreach (var scenario in new[] { "folder", "sibling", "other_origin", "plain_file", "extra_row", "wrong_status", "redirect", "changed_account" })
                {
                    var fileRequests = 0;
                    using var http = new HttpClient(new Handler(async request =>
                    {
                        TestAssert.That(request.RequestUri!.Host == "cloud.example" && request.Method.Method == "PROPFIND" &&
                            request.Headers.Authorization?.ToString() == userdav, "The account check escaped its HTTPS account or performed a mutation.");
                        var body = await request.Content!.ReadAsStringAsync();
                        // The file-only server has no calendar or address book discovery.
                        if (body.Contains("home-set", StringComparison.Ordinal) || request.RequestUri.AbsolutePath != folder)
                            return new HttpResponseMessage(HttpStatusCode.NotFound);
                        fileRequests++;
                        TestAssert.That(request.Headers.GetValues("Depth").Single() == "0" &&
                            body.Contains("<d:resourcetype/>", StringComparison.Ordinal), "File DAV tested more than the root resource type.");
                        if (scenario == "redirect")
                            return new HttpResponseMessage(HttpStatusCode.TemporaryRedirect)
                                { Headers = { Location = new Uri("https://elsewhere.example/files/") } };
                        if (scenario == "changed_account") settings.Save(account);
                        var href = scenario switch
                        {
                            "sibling" => "/elsewhere/",
                            "other_origin" => "https://elsewhere.example" + folder,
                            _ => folder
                        };
                        var kind = scenario == "plain_file" ? "" : "<d:collection/>";
                        var row = $"<d:response><d:href>{href}</d:href>" +
                            $"<d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype></d:prop>" +
                            "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>";
                        if (scenario == "extra_row") row += row;
                        var response = Xml($"<d:multistatus xmlns:d=\"DAV:\">{row}</d:multistatus>");
                        if (scenario == "wrong_status") response.StatusCode = HttpStatusCode.OK;
                        return response;
                    }));
                    using var client = new NextcloudDavClient(settings, http);
                    var result = await client.TestConnectionAsync(settings.ReadSnapshot().Revision, default);
                    TestAssert.That(fileRequests == 1, $"{provider}/{scenario}: expected one exact file-root query.");
                    if (scenario == "changed_account")
                        TestAssert.That(!result.Ok && result.Code == "conflict", "A replaced account kept a positive DAV result.");
                    else
                        TestAssert.That(result.Ok && result.Reachable == (scenario == "folder") && result.Calendars == 0 &&
                            result.AddressBooks == 0, $"{provider}/{scenario}: file DAV reachability was not tied to the exact collection.");
                }
            }
        }
        finally { root.Delete(true); }
    }

    internal static async Task SelectedFileCollectionAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-folder-");
        try
        {
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), new Protector());
            using (BridgeDispatcherContract.Parse("""
                {"cmd":"dav_originale_ordner_pruefen","requestId":"one","expectedRevision":"saved","remote":["Photos","Köln"]}
                """)) { }
            TestAssert.Throws<InvalidDataException>(() => BridgeDispatcherContract.Parse("""
                {"cmd":"dav_originale_ordner_pruefen","requestId":"one","expectedRevision":"saved","remote":[],"url":"https://elsewhere.test"}
                """), "The selected-folder bridge admitted a supplied endpoint.");
            foreach (var provider in new[] { "nextcloud", "generic-dav" })
            {
                var account = new NextcloudMailboxSettings(true, false, "https://cloud.example/nested", "fixture name")
                    { AccountType = provider };
                settings.SaveConfiguration(account, "synthetic-only", false);
                var revision = settings.ReadSnapshot().Revision;
                var folder = (provider == "nextcloud" ? "/nested/remote.php/dav/files/fixture%20name/" : "/nested/") +
                    "Photos/K%C3%B6ln%20%231/";
                var authorization = "Basic " + Convert.ToBase64String(Encoding.UTF8.GetBytes("fixture name:synthetic-only"));
                foreach (var scenario in new[] { "folder", "absolute", "parent", "alias", "empty", "wrong_origin", "redirect", "changed_account" })
                {
                    var requests = 0;
                    using var http = new HttpClient(new Handler(request =>
                    {
                        requests++;
                        TestAssert.That(request.RequestUri!.AbsoluteUri == "https://cloud.example" + folder &&
                            request.Method.Method == "PROPFIND" && request.Headers.GetValues("Depth").Single() == "0" &&
                            request.Headers.Authorization?.ToString() == authorization,
                            "A folder request used a different target, credential or method.");
                        if (scenario == "redirect")
                            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.TemporaryRedirect)
                                { Headers = { Location = new Uri("https://elsewhere.example/files/") } });
                        if (scenario == "changed_account") settings.Save(account);
                        var href = scenario switch
                        {
                            "absolute" => "https://cloud.example" + folder[..^1],
                            "parent" => folder[..folder.LastIndexOf("K%C3", StringComparison.Ordinal)],
                            "alias" => folder + "child/../",
                            "empty" => "",
                            "wrong_origin" => "https://elsewhere.example" + folder,
                            _ => folder
                        };
                        return Task.FromResult(Xml($"""
                            <d:multistatus xmlns:d="DAV:"><d:response><d:href>{href}</d:href>
                              <d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop>
                              <d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>
                            """));
                    }));
                    using var client = new NextcloudDavClient(settings, http);
                    foreach (var invalid in new[] { ".", "..", "", "sub/child", "sub\\child", ".magnolie-upload-x",
                        "bad\u0000name", new string('ä', 800) })
                    {
                        var rejected = await client.TestFileCollectionAsync(revision, [invalid], default);
                        TestAssert.That(!rejected.Ok && rejected.Code == "invalid_file_folder", $"{invalid.Length}: invalid folder accepted.");
                    }
                    var stale = await client.TestFileCollectionAsync("old", ["Photos"], default);
                    TestAssert.That(!stale.Ok && stale.Code == "conflict" && requests == 0, "A stale account reached the network.");
                    var checkedFolder = await client.TestFileCollectionAsync(revision, ["Photos", "Köln #1"], default);
                    var verified = scenario is "folder" or "absolute";
                    TestAssert.That(requests == 1 && checkedFolder.Reachable == verified && checkedFolder.Ok == verified,
                        $"{provider}/{scenario}: the response did not follow the exact folder proof.");
                    if (scenario == "changed_account")
                        TestAssert.That(checkedFolder.Code == "conflict", "A modified account kept its folder proof.");
                }
            }
        }
        finally { root.Delete(true); }
    }

    internal static async Task DownloadFolderInventoryAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-inventory-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            var local = new DavLocalFolder(@"C:\Fixture\Choice", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture\Choice",
                new(1, 2, 3), 4);
            var direction = DavFileDirection.PhotoDownload;
            foreach (var provider in new[] { "nextcloud", "generic-dav" })
            {
                settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = provider },
                    "synthetic-only", false);
                var revision = settings.ReadSnapshot().Revision;
                var store = new DavFileFolderStore(settings, Path.Combine(root.FullName, provider), protector);
                var grant = store.Save(revision, direction, null, ["Photos"], local);
                var folder = provider == "nextcloud" ? "/nested/remote.php/dav/files/fixture/Photos/" : "/nested/Photos/";
                var longestLeaf = new string('a', 251) + ".jpg";
                var body = "valid";
                var requests = 0;
                static string Row(string href, string kind, string properties = "") => $"""
                    <d:response><d:href>{href}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype>
                    {properties}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>
                    """;
                using var http = new HttpClient(new Handler(request =>
                {
                    requests++;
                    TestAssert.That(request.RequestUri!.AbsoluteUri == "https://cloud.example" + folder &&
                        request.Method.Method == "PROPFIND" && request.Headers.GetValues("Depth").Single() == "1",
                        "Download enumeration escaped the selected collection or used a mutation.");
                    var rows = Row(folder, "<d:collection/>") +
                        Row(folder + "K%C3%B6ln.jpg", "", "<d:getcontentlength>4294967297</d:getcontentlength><d:getetag>\"photo\"</d:getetag>") +
                        Row(folder + "weak.png", "", "<d:getcontentlength>19</d:getcontentlength><d:getetag>W/\"weak\"</d:getetag>") +
                        Row(folder + longestLeaf, "", "<d:getcontentlength>17</d:getcontentlength>") +
                        Row(folder + new string('b', 252) + ".jpg", "", "<d:getcontentlength>18</d:getcontentlength>") +
                        Row(folder + "Ko%CC%88ln.jpg", "", "<d:getcontentlength>20</d:getcontentlength>") +
                        Row(folder + "Movies.mp4", "", "<d:getcontentlength>21</d:getcontentlength>") +
                        Row(folder + "Subfolder/", "<d:collection/>") +
                        Row(folder + ".magnolie-upload-temp.jpg", "", "<d:getcontentlength>12</d:getcontentlength>");
                    rows += body switch
                    {
                        "sibling" => Row(folder + "../Other/outside.jpg", ""),
                        "child" => Row(folder + "Subfolder/nested.jpg", ""),
                        "origin" => Row("https://elsewhere.test" + folder + "foreign.jpg", ""),
                        "duplicate" => Row(folder + "Weak.PNG", "", "<d:getcontentlength>19</d:getcontentlength>"),
                        _ => ""
                    };
                    if (body == "revoked") store.Revoke(revision, direction, grant.Revision);
                    return Task.FromResult(Xml($"<d:multistatus xmlns:d=\"DAV:\">{rows}</d:multistatus>"));
                }));
                using var client = new NextcloudDavClient(settings, http);
                async Task<IReadOnlyList<DavFileOriginal>> List(string current) =>
                    await client.ListDownloadOriginalsAsync(store, revision, direction, current, default);
                await TestAssert.ThrowsAsync<InvalidOperationException>(() => List("stale"), "Stale grant listed a server folder.");
                TestAssert.That(requests == 0, "Stale grant reached the network.");
                var originals = await List(grant.Revision);
                TestAssert.That(originals.Count == 3 && originals[0].Name == "Köln.jpg" && originals[0].Size == 4294967297L &&
                    originals[0].StrongETag == "\"photo\"" && originals[1].Name == "weak.png" && originals[1].StrongETag is null,
                    "The typed list admitted a name the Windows receiver cannot publish, or lost a supported original.");
                TestAssert.That(originals[2].Name == longestLeaf, "The longest supported leaf did not survive unchanged.");
                foreach (var invalid in new[] { "sibling", "child", "origin", "duplicate" })
                {
                    body = invalid;
                    await TestAssert.ThrowsAsync<InvalidDataException>(() => List(grant.Revision),
                        $"A {invalid} reply produced a positive download inventory.");
                }
                body = "revoked";
                await TestAssert.ThrowsAsync<InvalidOperationException>(() => List(grant.Revision),
                    "A revoked grant kept a previously started inventory alive.");
            }
        }
        finally { root.Delete(true); }
    }

    internal static async Task DownloadOriginalStreamingAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-download-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            var bytes = Enumerable.Range(0, 256).Select(value => (byte)value).ToArray();
            const string tag = "\"version-a\"";
            const int offset = 37;
            static string Sha(byte[] value) => Convert.ToHexString(SHA256.HashData(value)).ToLowerInvariant();
            var prefix = new DavFileDownloadPrefix(offset, tag, Sha(bytes[..offset]));
            var direction = DavFileDirection.PhotoDownload;
            var local = new DavLocalFolder(@"C:\Fixture\Choice", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture\Choice",
                new(1, 2, 3), 4);
            foreach (var provider in new[] { "nextcloud", "generic-dav" })
            {
                var server = provider == "nextcloud" ? "https://cloud.example/nested/remote.php/dav/files/fixture/" : "https://cloud.example/nested/";
                var original = new DavFileOriginal("Köln.jpg", new Uri(server + "Photos/K%C3%B6ln.jpg"), bytes.Length, tag);
                settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = provider },
                    "synthetic-only", false);
                var revision = settings.ReadSnapshot().Revision;
                var store = new DavFileFolderStore(settings, Path.Combine(root.FullName, provider), protector);
                var grant = store.Save(revision, direction, null, ["Photos"], local);
                var events = new List<string>();
                string[] invalidLeaves = [new string('b', 252) + ".jpg", "Ko\u0308ln.jpg"];
                var invalidUris = invalidLeaves.Select(name => new Uri(server + "Photos/" + Uri.EscapeDataString(name))).ToArray();
                var mode = "full";
                using var http = new HttpClient(new Handler(request =>
                {
                    var requested = request.RequestUri?.AbsoluteUri;
                    TestAssert.That((requested == original.Href.AbsoluteUri || invalidUris.Any(uri => uri.AbsoluteUri == requested)) &&
                        request.Headers.AcceptEncoding.Single().Value == "identity", "Download was not bound to the exact original bytes.");
                    events.Add(request.Method.Method);
                    TestAssert.That(request.Headers.IfMatch.SingleOrDefault()?.Tag == (mode == "weak" ? null : tag),
                        "A weak or mismatched tag acquired conditional read authority.");
                    if (request.Method == HttpMethod.Head)
                    {
                        var head = new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent([]) };
                        head.Headers.ETag = new(mode == "stale-head" ? "\"version-b\"" : tag);
                        head.Content.Headers.ContentLength = bytes.Length;
                        return Task.FromResult(head);
                    }
                    TestAssert.That(request.Method == HttpMethod.Get, "Download used a mutation.");
                    var partial = request.Headers.Range is not null;
                    if (partial)
                        TestAssert.That(request.Headers.Range!.Ranges.Single().From == offset &&
                            request.Headers.Range.Ranges.Single().To == bytes.Length - 1 && request.Headers.IfRange?.EntityTag?.Tag == tag,
                            "Resume did not request the exact missing range under the strong ETag.");
                    var body = partial && mode != "fallback" ? bytes[offset..] : bytes;
                    var reply = new HttpResponseMessage(partial && mode != "fallback" ? HttpStatusCode.PartialContent : HttpStatusCode.OK)
                    {
                        Content = new ByteArrayContent(body)
                    };
                    reply.Headers.ETag = new(tag, mode == "weak");
                    if (partial && mode != "fallback")
                        reply.Content.Headers.ContentRange = new(offset + (mode == "wrong-range" ? 1 : 0), bytes.Length - 1, bytes.Length);
                    if (mode == "encoded") reply.Content.Headers.ContentEncoding.Add("gzip");
                    return Task.FromResult(reply);
                }));
                using var client = new NextcloudDavClient(settings, http);
                Task<DavFileDownloadResult> Read(DavFileOriginal source, MemoryStream target, DavFileDownloadPrefix? resume = null,
                    Action<long>? progress = null, string? currentGrant = null) =>
                    client.ReadDownloadOriginalAsync(store, revision, direction, currentGrant ?? grant.Revision, source, target, resume, progress, default);
                for (var index = 0; index < invalidLeaves.Length; index++)
                {
                    using var stage = new MemoryStream();
                    var invalid = original with { Name = invalidLeaves[index], Href = invalidUris[index] };
                    await TestAssert.ThrowsAsync<InvalidDataException>(() => Read(invalid, stage),
                        "A leaf the Windows receiver cannot publish started a download.");
                    TestAssert.That(stage.Length == 0 && events.Count == 0, "An unsupported final name reached the staging stream or server.");
                }
                using (var stage = new MemoryStream())
                {
                    var progress = new List<long>();
                    var result = await Read(original, stage, progress: progress.Add);
                    TestAssert.That(result == new DavFileDownloadResult(bytes.Length, Sha(bytes), tag) &&
                        stage.ToArray().SequenceEqual(bytes) && progress.SequenceEqual([(long)bytes.Length]) && events.SequenceEqual(["GET"]),
                        "Full download did not verify every byte and report actual progress.");
                }
                events.Clear();
                mode = "weak";
                using (var stage = new MemoryStream())
                {
                    var result = await Read(original with { StrongETag = null }, stage);
                    TestAssert.That(result == new DavFileDownloadResult(bytes.Length, Sha(bytes), null) && events.SequenceEqual(["GET"]),
                        "A weak-validator full GET failed or acquired range authority.");
                }
                events.Clear();
                mode = "partial";
                using (var stage = new MemoryStream())
                {
                    stage.Write(bytes[..offset]);
                    var result = await Read(original, stage, prefix);
                    TestAssert.That(result.Sha256 == Sha(bytes) && stage.ToArray().SequenceEqual(bytes) && events.SequenceEqual(["HEAD", "GET"]),
                        "Resume failed to validate the prefix and exact missing original bytes.");
                }
                foreach (var invalid in new[] { "fallback", "wrong-range", "stale-head", "corrupt-prefix", "encoded" })
                {
                    mode = invalid;
                    events.Clear();
                    using var stage = new MemoryStream();
                    var initial = bytes[..offset];
                    if (invalid == "corrupt-prefix") initial[0] ^= 0x80;
                    stage.Write(initial);
                    await TestAssert.ThrowsAsync<InvalidDataException>(() => Read(original, stage, prefix),
                        $"A {invalid} response advanced the download.");
                    TestAssert.That(stage.ToArray().SequenceEqual(initial) &&
                        events.SequenceEqual(invalid is "corrupt-prefix" or "stale-head" ? ["HEAD"] : ["HEAD", "GET"]),
                        $"A {invalid} resume used invalid bytes or made an unexpected request.");
                }
                mode = "full";
                events.Clear();
                using (var stage = new MemoryStream())
                {
                    await TestAssert.ThrowsAsync<InvalidOperationException>(() => Read(original, stage, currentGrant: "stale"),
                        "A stale grant authorized file data.");
                    TestAssert.That(events.Count == 0, "A stale grant reached the network.");
                    await TestAssert.ThrowsAsync<InvalidOperationException>(() =>
                        Read(original, stage, progress: _ => store.Revoke(revision, direction, grant.Revision)),
                        "Revocation during a copy returned a verified receipt.");
                }
            }
        }
        finally { root.Delete(true); }
    }

    internal static Task NativeUploadOriginalAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-upload-source-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture name"), "synthetic-only", false);
            var accountRevision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            using var http = new HttpClient(new Handler(_ => throw new InvalidOperationException("Source inspection made a DAV request.")));
            using var client = new NextcloudDavClient(settings, http);
            DavFileUploadOriginal Inspect(DavFileDirection direction, string revision, string name, Action<long>? progress = null) =>
                client.InspectFileUploadOriginal(folders, accountRevision, direction, revision, name, default, progress);

            TestAssert.Throws<ArgumentOutOfRangeException>(() => Inspect(DavFileDirection.VideoDownload, "foreign", "film.mp4"),
                "A download grant selected a local upload source.");
            foreach (var name in new[] { ".magnolie-upload-file.mp4", "photo.jpg", "../film.mp4", "film.mp4:alternate" })
                TestAssert.Throws<InvalidDataException>(() => Inspect(DavFileDirection.VideoUpload, "foreign", name),
                    "A reserved, wrong-type or non-leaf name reached source admission.");
            TestAssert.Throws<InvalidOperationException>(() => Inspect(DavFileDirection.VideoUpload, "stale", "film.mp4"),
                "An unsaved direction reached native source admission.");
            if (!OperatingSystem.IsWindows()) return Task.CompletedTask;

            var localPath = Directory.CreateDirectory(Path.Combine(root.FullName, "local")).FullName;
            const string leaf = "Köln 2026.mp4";
            var direction = DavFileDirection.VideoUpload;
            var grant = folders.Save(accountRevision, direction, null, ["Videos #"], DavLocalFolder.Select(direction, localPath));
            var path = Path.Combine(localPath, leaf);
            using (var file = File.Create(path))
            {
                file.SetLength(DeviceFileManifest.MaxFileBytes + 3);
                file.Position = file.Length - 1;
                file.WriteByte(0x7d);
            }
            File.WriteAllBytes(Path.Combine(localPath, "photo.jpg"), [1, 2]);
            File.WriteAllBytes(Path.Combine(localPath, ".magnolie-upload-other.mp4"), [1, 2]);
            File.WriteAllBytes(Path.Combine(localPath, "empty.mp4"), []);
            var other = Path.Combine(localPath, "Changed.MP4");
            File.WriteAllBytes(other, [1, 2, 3]);
            var nested = Directory.CreateDirectory(Path.Combine(localPath, "nested.mp4")).FullName;
            File.WriteAllBytes(Path.Combine(nested, "hidden-from-this-grant.mp4"), [1, 2, 3]);
            var candidates = client.ListFileUploadCandidates(folders, accountRevision, direction, grant.Revision, default);
            TestAssert.That(candidates.Select(item => item.Leaf.Name).SequenceEqual(["Changed.MP4", leaf]),
                "The typed native catalog included another type, a private/empty entry or a nested name.");
            var found = candidates[1];
            TestAssert.That(found.Leaf.Bytes == DeviceFileManifest.MaxFileBytes + 3 && found.GrantId == grant.Id &&
                found.GrantRevision == grant.Revision, "The candidate lost its exact native length or grant identity.");
            File.Move(other, other + ".old");
            File.WriteAllBytes(other, [1, 2, 3]);
            var replacedProgress = 0;
            TestAssert.Throws<InvalidDataException>(() =>
                client.InspectFileUploadCandidate(folders, candidates[0], default, _ => replacedProgress++),
                "A replaced entry with the same name and length was opened from an old candidate.");
            TestAssert.That(replacedProgress == 0, "A foreign candidate was read before comparing native identity.");
            TestAssert.Throws<InvalidDataException>(() => Inspect(direction, grant.Revision, leaf.ToUpperInvariant()),
                "A case alias became the remote original name.");
            long progress = 0;
            var original = client.InspectFileUploadCandidate(folders, found, default, count =>
            {
                TestAssert.That(count > progress, "Unchanged local inspection progress was reported.");
                progress = count;
            });
            using (var independentRead = File.OpenRead(path))
            {
                TestAssert.That(original.Source.Size == DeviceFileManifest.MaxFileBytes + 3 &&
                    progress == original.Source.Size && original.GrantId == grant.Id &&
                    original.Sha256 == Convert.ToHexString(SHA256.HashData(independentRead)).ToLowerInvariant() &&
                    original.Href.AbsoluteUri == "https://cloud.example/nested/remote.php/dav/files/fixture%20name/Videos%20%23/K%C3%B6ln%202026.mp4",
                    "Native bytes, the original type or the exact saved DAV target changed.");
            }
            var progressAfterRevocation = 0;
            TestAssert.Throws<InvalidOperationException>(() => Inspect(direction, grant.Revision, leaf, _ =>
            {
                progressAfterRevocation++;
                folders.Revoke(accountRevision, direction, grant.Revision);
            }), "A revoked upload grant still yielded a completed original.");
            TestAssert.That(progressAfterRevocation == 1, "The revoked upload continued reading later blocks.");
            TestAssert.Throws<InvalidOperationException>(() => client.InspectFileUploadCandidate(folders, found, default),
                "A previously discovered candidate outlived its upload grant.");
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static Task FileUploadLayoutAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-upload-layout-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            using var http = new HttpClient(new Handler(_ => throw new InvalidOperationException("Upload routing made a DAV request.")));
            using var client = new NextcloudDavClient(settings, http);
            const string server = "https://cloud.example/nested";
            const string leaf = "Köln #1.mp4";
            const string encodedLeaf = "K%C3%B6ln%20%231.mp4";
            const long size = (4L << 30) + 123;
            var id = Guid.Parse("64b1a836-4c64-492a-b670-e5118b955133");
            var direction = DavFileDirection.VideoUpload;
            var local = new DavLocalFolder(@"C:\Fixture", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture", new(1, 2, 3), 4);
            var witness = new DeviceFileNativeDirectory.CollectionSignature(new(1, 5, 6), size, 7, 8, 9, 0);
            foreach (var provider in new[] { "generic-dav", "nextcloud" })
            {
                settings.SaveConfiguration(new(true, false, server, "fixture name") { AccountType = provider }, "synthetic-only", false);
                var accountRevision = settings.ReadSnapshot().Revision;
                var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, provider), protector);
                var grant = folders.Save(accountRevision, direction, null, ["Filme #"], local);
                var folder = server + (provider == "nextcloud" ? "/remote.php/dav/files/fixture%20name/" : "/") + "Filme%20%23/";
                var original = new DavFileUploadOriginal(leaf, new Uri(folder + encodedLeaf), accountRevision, direction,
                    grant.Id, grant.Revision, witness, new string('a', 64));
                DavFileUploadIntent Plan(DavFileUploadOriginal file) => client.PlanFileUploadOriginal(folders, file, id, default);
                var intent = Plan(original);
                TestAssert.That(intent.Id == id && intent.Original == original, "The plan displaced the scoped local original.");
                if (provider == "nextcloud")
                {
                    var parts = intent.Nextcloud ?? throw new InvalidOperationException("Nextcloud produced a generic plan.");
                    var collection = server + $"/remote.php/dav/uploads/fixture%20name/magnolie-original-{id:D}/";
                    var last = parts.GetPart(513);
                    TestAssert.That(intent.Stage.AbsoluteUri == folder + $".magnolie-upload-{id:D}.stage" &&
                        parts.Collection.AbsoluteUri == collection && parts.AssemblySource.AbsoluteUri == collection + ".file" &&
                        parts.PartCount == 513 && parts.GetPart(1) ==
                            new DavNextcloudUploadParts.Part(new Uri(collection + "00001"), 0, 8 * 1024 * 1024) &&
                        last == new DavNextcloudUploadParts.Part(new Uri(collection + "00513"), 4L << 30, 123),
                        "Nextcloud stage or 64-bit part boundaries changed.");
                    TestAssert.Throws<ArgumentOutOfRangeException>(() => parts.GetPart(0), "Part zero was accepted.");
                    TestAssert.Throws<ArgumentOutOfRangeException>(() => parts.GetPart(514), "A part beyond EOF was accepted.");
                    TestAssert.Throws<InvalidDataException>(() => Plan(original with { Source = witness with { Size = 0 } }),
                        "An empty source produced a Nextcloud chunk assembly.");
                    TestAssert.Throws<InvalidDataException>(() =>
                        Plan(original with { Source = witness with { Size = DavNextcloudUploadParts.MaximumBytes + 1 } }),
                        "An oversized Nextcloud source produced an unbounded part inventory.");
                }
                else
                {
                    TestAssert.That(intent.Nextcloud is null && intent.Stage.AbsoluteUri == folder + $".magnolie-upload-{id:N}.part",
                        "A generic DAV upload acquired a Nextcloud collection or changed its private stage name.");
                    TestAssert.That(Plan(original with { Source = witness with { Size = 0 } }).Nextcloud is null,
                        "An empty generic upload acquired a Nextcloud chunk plan.");
                }
                TestAssert.Throws<InvalidDataException>(() => Plan(original with { Href = new Uri("https://elsewhere.example/" + encodedLeaf) }),
                    "A foreign resource became the final original.");
                TestAssert.Throws<InvalidDataException>(() => Plan(original with { GrantId = new string('b', 32) }),
                    "A different saved grant acquired the original.");
                TestAssert.Throws<InvalidDataException>(() => client.PlanFileUploadOriginal(folders, original, Guid.Empty, default),
                    "An empty attempt ID produced a usable temporary name.");
                folders.Revoke(accountRevision, direction, grant.Revision);
                TestAssert.Throws<InvalidOperationException>(() => Plan(original), "A revoked upload grant still produced usable addresses.");
            }
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static Task GenericUploadJournalAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-generic-put-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var accountRevision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var local = new DavLocalFolder(@"C:\Fixture", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture", new(1, 2, 3), 4);
            var direction = DavFileDirection.PhotoUpload;
            var grant = folders.Save(accountRevision, direction, null, ["Photos"], local);
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "original-uploads")).FullName;
            using var http = new HttpClient(new Handler(_ => throw new InvalidOperationException("The journal made a network request.")));
            using var client = new NextcloudDavClient(settings, http);
            const long size = 8_388_731;
            const string tag = "\"part-created\"";
            var sha = new string('a', 64);
            var witness = new DeviceFileNativeDirectory.CollectionSignature(new(1, 5, 6), size, 7, 8, 9, 0);
            DavFileUploadOriginal Original(string name) => new(name, new Uri("https://cloud.example/nested/Photos/" + name),
                accountRevision, direction, grant.Id, grant.Revision, witness, sha);
            DavFileUploadIntent Plan(DavFileUploadOriginal original) => client.PlanFileUploadOriginal(folders, original, Guid.NewGuid(), default);
            DavFileUploadIntent Resume(DavFileUploadOriginal original) =>
                client.ResumeOrPlanGenericUploadOriginal(folders, original, privateRoot, protector, default);
            DavGenericUploadJournal Open(DavFileUploadIntent intent, AtomicStore? store = null) =>
                client.OpenGenericUploadJournal(folders, intent, privateRoot, protector, default, store);

            var lost = Resume(Original("lost.jpg"));
            TestAssert.That(lost.Id != Guid.Empty && Resume(lost.Original) == lost, "A reserved upload could not be found again by scope.");
            var failCommit = false;
            var disk = new AtomicStore(point =>
            {
                if (failCommit && point == AtomicStore.WriteStage.TemporaryFlushed) throw new IOException("lost PUT acknowledgement commit");
            });
            using (var journal = Open(lost, disk))
            {
                TestAssert.That(journal.ReadStatus().Phase == DavGenericPutPhase.Ready, "A new upload already had write evidence.");
                TestAssert.Throws<IOException>(() => Open(lost).Dispose(), "A second owner opened the same private journal.");
                TestAssert.Throws<IOException>(() => Resume(lost.Original), "Scope reopening bypassed the exclusive owner.");
                journal.RecordPutStarted();
                TestAssert.Throws<InvalidDataException>(() => journal.RecordPutStarted(), "A second PUT was admitted.");
                TestAssert.Throws<InvalidDataException>(() => journal.RecordMissingAfterUnansweredPut(lost.Stage, HttpMethod.Head, HttpStatusCode.NotFound),
                    "The live PUT owner declared its path absent while sending.");
                failCommit = true;
                TestAssert.Throws<IOException>(() => journal.RecordCreated(lost.Stage, HttpMethod.Put, HttpStatusCode.Created, size, sha, tag),
                    "The injected interruption did not reach the protected acknowledgement commit.");
                TestAssert.Throws<InvalidDataException>(() => journal.ReadStatus(), "A failed commit left live write authority.");
            }
            TestAssert.Throws<InvalidDataException>(() => Open(Plan(lost.Original)).Dispose(),
                "A fresh attempt ID bypassed the unresolved end-name journal.");
            TestAssert.Throws<InvalidDataException>(() => Open(Plan(lost.Original with { Sha256 = new string('b', 64) })).Dispose(),
                "Different source bytes bypassed the unresolved end-name journal.");
            TestAssert.Throws<InvalidDataException>(() => Resume(lost.Original with { Sha256 = new string('b', 64) }),
                "Scope reopening accepted different source bytes for an unresolved PUT.");
            TestAssert.That(Resume(lost.Original) == lost, "Scope reopening forgot an uncertain PUT.");
            using (var reopened = Open(lost))
            {
                TestAssert.That(reopened.ReadStatus().Phase == DavGenericPutPhase.Started, "A lost PUT acknowledgement was recovered from inference.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordPutStarted(), "Reopening an uncertain PUT conferred send rights.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordCreated(lost.Stage, HttpMethod.Put, HttpStatusCode.Created, size, sha, tag),
                    "Reopening an uncertain PUT conferred a live acknowledgement right.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordReadback(lost.Stage, HttpMethod.Get, HttpStatusCode.OK, size, sha, tag),
                    "A matching remote stage supplied a missing PUT acknowledgement.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordMissingAfterUnansweredPut(lost.Stage, HttpMethod.Get, HttpStatusCode.NotFound),
                    "A non-HEAD response retired an uncertain upload.");
                reopened.RecordMissingAfterUnansweredPut(lost.Stage, HttpMethod.Head, HttpStatusCode.NotFound);
                TestAssert.That(reopened.ReadStatus().Phase == DavGenericPutPhase.Missing, "Exact HEAD 404 did not retire the attempt.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordPutStarted(), "A terminal attempt could issue another PUT.");
            }
            TestAssert.Throws<InvalidDataException>(() => Open(Plan(lost.Original with { Sha256 = new string('b', 64) })).Dispose(),
                "Proven absence authorized a different original.");
            TestAssert.That(Resume(lost.Original) == lost, "Scope reopening automatically replaced a missing attempt.");
            var restarted = Plan(lost.Original);
            TestAssert.That(restarted.Stage != lost.Stage, "A fresh attempt reused the old temporary address.");
            using (var journal = Open(restarted))
                TestAssert.That(journal.ReadStatus().Phase == DavGenericPutPhase.Ready, "Exact absence did not allow a fresh attempt.");
            TestAssert.That(Resume(lost.Original) == restarted, "Scope reopening did not find the replacement stage.");
            TestAssert.Throws<InvalidDataException>(() => Open(lost).Dispose(), "A retired stage reopened with write authority.");
            var unusedPlan = Plan(lost.Original);
            using (var journal = Open(unusedPlan))
                TestAssert.That(journal.ReadStatus().Phase == DavGenericPutPhase.Ready, "A never-sent successor could not be replaced.");
            TestAssert.Throws<InvalidDataException>(() => Open(lost).Dispose(), "Replacing a never-sent plan forgot the retired ID.");
            var missingHead = Directory.EnumerateFiles(privateRoot, "head.dpapi", SearchOption.AllDirectories).Single();
            File.Delete(missingHead);
            TestAssert.Throws<InvalidDataException>(() => Open(unusedPlan).Dispose(),
                "A missing head under an existing owner was mistaken for a new upload.");
            TestAssert.Throws<InvalidDataException>(() => Resume(lost.Original),
                "Scope reopening allocated a new stage after its protected head vanished.");

            var unused = Plan(Original("unused.jpg"));
            using (var journal = Open(unused))
                TestAssert.That(journal.ReadStatus().Phase == DavGenericPutPhase.Ready, "The unused plan admitted a PUT.");
            var changedUnused = Plan(unused.Original with { Sha256 = new string('b', 64) });
            using (var journal = Open(changedUnused))
                TestAssert.That(journal.ReadStatus().Phase == DavGenericPutPhase.Ready,
                    "A superseded plan with no PUT attempt prevented a new original.");

            var acknowledged = Plan(Original("created.jpg"));
            using (var journal = Open(acknowledged))
            {
                journal.RecordPutStarted();
                TestAssert.Throws<InvalidDataException>(() => journal.RecordCreated(acknowledged.Stage, HttpMethod.Put, HttpStatusCode.NoContent, size, sha, tag),
                    "PUT 204 was accepted as an original stage creation.");
                TestAssert.Throws<InvalidDataException>(() => journal.RecordCreated(acknowledged.Stage, HttpMethod.Put, HttpStatusCode.Created, size - 1, sha, tag),
                    "A truncated local PUT was acknowledged.");
                journal.RecordCreated(acknowledged.Stage, HttpMethod.Put, HttpStatusCode.Created, size, sha, tag);
                TestAssert.That(journal.ReadStatus() == new DavGenericPutStatus(DavGenericPutPhase.Acknowledged, tag),
                    "The actual creation acknowledgement was not recorded separately.");
            }
            using (var reopened = Open(acknowledged))
            {
                TestAssert.Throws<InvalidDataException>(() =>
                    reopened.RecordReadback(acknowledged.Stage, HttpMethod.Get, HttpStatusCode.OK, size, sha, "\"foreign\""),
                    "Readback from a different version confirmed creation.");
                reopened.RecordReadback(acknowledged.Stage, HttpMethod.Get, HttpStatusCode.OK, size, sha, tag);
                TestAssert.That(reopened.ReadStatus() == new DavGenericPutStatus(DavGenericPutPhase.ReadBack, tag, tag),
                    "The separate full stage readback was not recorded.");
                folders.Revoke(accountRevision, direction, grant.Revision);
                TestAssert.Throws<InvalidOperationException>(() => reopened.ReadStatus(), "An open journal ignored current grant revocation.");
            }
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static async Task GenericBookMissingStageAsync()
    {
        if (!OperatingSystem.IsWindows()) return;
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-book-missing-");
        try
        {
            var protector = new DpapiCurrentUserProtector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var revision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var local = Directory.CreateDirectory(Path.Combine(root.FullName, "local")).FullName;
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "uploads")).FullName;
            const DavFileDirection direction = DavFileDirection.PhotoUpload;
            const string name = "original.jpg";
            var grant = folders.Save(revision, direction, null, ["Photos"], DavLocalFolder.Select(direction, local));
            var bytes = RandomNumberGenerator.GetBytes(DeviceFileNativeDirectory.DavOriginalReadBytes + 3);
            File.WriteAllBytes(Path.Combine(local, name), bytes);
            var final = new Uri("https://cloud.example/nested/Photos/original.jpg");
            const string stageTag = "\"stage\"";
            const string finalTag = "\"published\"";
            Uri? oldStage = null;
            Uri? freshStage = null;
            var oldAbsent = false;
            var requests = new List<string>();
            using var http = new HttpClient(new Handler(async request =>
            {
                var target = request.RequestUri!;
                TestAssert.That(request.Headers.Authorization?.Scheme == "Basic" &&
                    target.GetLeftPart(UriPartial.Authority) == final.GetLeftPart(UriPartial.Authority),
                    "A restarted upload escaped the saved HTTPS account.");
                var response = new HttpResponseMessage(HttpStatusCode.OK) { RequestMessage = request };
                if (request.Method == HttpMethod.Put)
                {
                    TestAssert.That(request.Headers.IfNoneMatch.Single().Tag == "*" && request.Content is { } content &&
                        content.Headers.ContentLength == bytes.LongLength && (await content.ReadAsByteArrayAsync()).SequenceEqual(bytes),
                        "A new upload did not send the entire original from byte zero with the name guard.");
                    if (oldStage is null)
                    {
                        oldStage = target;
                        requests.Add("old PUT lost");
                        throw new HttpRequestException("Fixture lost PUT reply after the final byte.");
                    }
                    TestAssert.That(oldAbsent && freshStage is null && target != oldStage,
                        "The retry reused a GUID or ran before the exact missing proof.");
                    freshStage = target;
                    requests.Add("fresh PUT");
                    response.StatusCode = HttpStatusCode.Created;
                    response.Headers.ETag = new(stageTag);
                }
                else if (request.Method == HttpMethod.Head)
                {
                    TestAssert.That(target == oldStage || target == final, "HEAD used an unrelated stage.");
                    requests.Add(target == final ? "final HEAD" : oldAbsent ? "old HEAD404" : "old HEAD200");
                    if (target == final || oldAbsent) response.StatusCode = HttpStatusCode.NotFound;
                }
                else if (request.Method.Method == "MOVE")
                {
                    TestAssert.That(target == freshStage && request.Headers.IfMatch.Single().Tag == stageTag &&
                        request.Headers.GetValues("Destination").Single() == final.AbsoluteUri &&
                        request.Headers.GetValues("Overwrite").Single() == "F", "The new stage lost its no-replace conditions.");
                    requests.Add("fresh MOVE");
                    response.StatusCode = HttpStatusCode.Created;
                    response.Headers.ETag = new(finalTag);
                }
                else
                {
                    TestAssert.That(request.Method == HttpMethod.Get && (target == freshStage || target == final),
                        "Readback reached the retired or unrelated stage.");
                    requests.Add(target == final ? "final GET" : "fresh GET");
                    response.Content = new ByteArrayContent(bytes);
                    response.Headers.ETag = new(target == final ? finalTag : stageTag);
                }
                return response;
            }));
            using var client = new NextcloudDavClient(settings, http);
            var owner = new NativeBookOwnerScope();
            owner.SetReady(true);
            var book = owner.CaptureLifetime(root.FullName, true)!;
            async Task<DavFileUploadOutcome> Run() =>
                (await client.RunSavedBookUploadPassAsync(folders, book, direction, privateRoot, protector, default)).Single().Outcome;
            TestAssert.That(await Run() == DavFileUploadOutcome.AwaitingProof, "A lost PUT acknowledgement conferred authority.");
            var original = client.InspectFileUploadOriginal(folders, revision, direction, grant.Revision, name, default);
            var old = client.ResumeOrPlanGenericUploadOriginal(folders, original, privateRoot, protector, default);
            TestAssert.That(old.Stage == oldStage && await Run() == DavFileUploadOutcome.AwaitingProof &&
                requests.SequenceEqual(["old PUT lost", "old HEAD200"]), "Visible old bytes did not hold the same upload attempt.");
            oldAbsent = true;
            TestAssert.That(await Run() == DavFileUploadOutcome.MissingStage &&
                requests.SequenceEqual(["old PUT lost", "old HEAD200", "old HEAD404"]),
                "Discovery retried in the same pass or inferred absence without an exact HEAD404.");
            var changedHash = (original.Sha256[0] == '0' ? "1" : "0") + original.Sha256[1..];
            TestAssert.Throws<InvalidDataException>(() => client.ReconcileFileUploadOriginal(folders,
                original with { Sha256 = changedHash }, privateRoot, protector, default),
                "The old absence proof authorized different source bytes.");
            TestAssert.That(await Run() == DavFileUploadOutcome.Published &&
                requests.SequenceEqual(["old PUT lost", "old HEAD200", "old HEAD404", "fresh PUT", "fresh GET", "final HEAD", "fresh MOVE", "final GET"]),
                "The next book pass did not publish the exact byte-zero successor once.");
            await TestAssert.ThrowsAsync<InvalidDataException>(() => client.RunPreparedFileUploadAsync(folders, old, privateRoot, protector, default),
                "A retired GUID reopened after its successor.");
            TestAssert.That(await Run() == DavFileUploadOutcome.Published && requests.Count == 9 && requests[^1] == "final GET",
                "The completed successor used another write instead of read-only verification.");
        }
        finally { root.Delete(true); }
    }

    internal static async Task GenericUploadTransportAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-generic-put-web-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var accountRevision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var localPath = Directory.CreateDirectory(Path.Combine(root.FullName, "local")).FullName;
            var direction = DavFileDirection.PhotoUpload;
            var local = OperatingSystem.IsWindows() ? DavLocalFolder.Select(direction, localPath) :
                new DavLocalFolder(@"C:\Fixture", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture", new(1, 2, 3), 4);
            var grant = folders.Save(accountRevision, direction, null, ["Photos"], local);
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "original-uploads")).FullName;
            var bytes = RandomNumberGenerator.GetBytes(DeviceFileNativeDirectory.DavOriginalReadBytes + 3);
            var sha = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            const string tag = "\"private-stage\"";
            var witness = new DeviceFileNativeDirectory.CollectionSignature(new(1, 5, 6), bytes.LongLength, 7, 8, 9, 0);
            DavFileUploadOriginal Original(string name) => new(name, new Uri("https://cloud.example/nested/Photos/" + name),
                accountRevision, direction, grant.Id, grant.Revision, witness, sha);
            var events = new List<string>();
            var scenario = "extra";
            Uri? stage = null;
            using var http = new HttpClient(new Handler(async request =>
            {
                TestAssert.That(request.RequestUri == stage && request.Headers.Authorization?.Scheme == "Basic",
                    "The private request escaped the exact saved HTTPS account.");
                events.Add(request.Method.Method);
                var response = new HttpResponseMessage(HttpStatusCode.OK) { RequestMessage = request };
                if (request.Method == HttpMethod.Head)
                {
                    if (scenario == "absent") response.StatusCode = HttpStatusCode.NotFound;
                    return response;
                }
                if (request.Method == HttpMethod.Put)
                {
                    TestAssert.That(request.Headers.IfNoneMatch.Single().Tag == "*" &&
                        request.Content?.Headers.ContentLength == bytes.LongLength, "PUT lacked exact byte and name guards.");
                    if (scenario != "early")
                    {
                        using var sent = new MemoryStream();
                        await request.Content!.CopyToAsync(sent).ConfigureAwait(false);
                        TestAssert.That(sent.ToArray().SequenceEqual(bytes), "The native original changed during PUT.");
                    }
                    response.StatusCode = HttpStatusCode.Created;
                }
                else
                {
                    var unversionedStage = scenario is "weak-stage" or "strong-stage" or "changed-stage";
                    var exactCondition = unversionedStage ? request.Headers.IfMatch.Count == 0 : request.Headers.IfMatch.Single().Tag == tag;
                    TestAssert.That(request.Method == HttpMethod.Get && exactCondition &&
                        request.Headers.AcceptEncoding.Single().Value == "identity", "Stage readback lost exact If-Match or requested encoding.");
                    response.Content = scenario switch
                    {
                        "extra" => new StreamContent(new UnseekableMemoryStream(bytes.Append((byte)42).ToArray())),
                        "changed-stage" => new ByteArrayContent(bytes.Reverse().ToArray()),
                        _ => new ByteArrayContent(bytes)
                    };
                }
                response.Headers.ETag = new(tag, isWeak: scenario == "weak-stage");
                return response;
            }));
            using var client = new NextcloudDavClient(settings, http);
            DavFileUploadIntent Plan(DavFileUploadOriginal original)
            {
                var intent = client.PlanFileUploadOriginal(folders, original, Guid.NewGuid(), default);
                stage = intent.Stage;
                return intent;
            }
            DavGenericUploadJournal Open(DavFileUploadIntent intent) => client.OpenGenericUploadJournal(folders, intent, privateRoot, protector, default);
            Task<DavGenericPutStatus> Run(DavFileUploadIntent intent) => client.PutAndReadBackGenericOriginalAsync(folders, intent, privateRoot, protector, default);
            Task<DavFileUploadOutcome> RunPrepared(DavFileUploadIntent intent) =>
                client.RunPreparedFileUploadAsync(folders, intent, privateRoot, protector, default);

            var savedAck = Plan(Original("saved-ack.jpg"));
            using (var journal = Open(savedAck))
            {
                journal.RecordPutStarted();
                journal.RecordCreated(savedAck.Stage, HttpMethod.Put, HttpStatusCode.Created, bytes.LongLength, sha, tag);
            }
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(savedAck), "Extra server bytes confirmed the stage.");
            scenario = "matching";
            var recovered = await Run(savedAck);
            TestAssert.That(recovered.Phase == DavGenericPutPhase.ReadBack && events.SequenceEqual(["GET", "GET"]),
                "A saved PUT acknowledgement triggered another PUT or skipped full GET.");

            events.Clear();
            var weakStage = Plan(Original("weak-stage.jpg"));
            using (var journal = Open(weakStage))
            {
                journal.RecordPutStarted();
                journal.RecordCreated(weakStage.Stage, HttpMethod.Put, HttpStatusCode.Created, bytes.LongLength, sha, null);
            }
            scenario = "weak-stage";
            var weak = await Run(weakStage);
            TestAssert.That(weak is { Phase: DavGenericPutPhase.ReadBack, ReadbackETag: null } &&
                await RunPrepared(weakStage) == DavFileUploadOutcome.AwaitingProof,
                "A weak, byte-identical readback acquired a strong tag.");
            scenario = "changed-stage";
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(weakStage), "Changed bytes conferred a stronger stage validator.");
            scenario = "strong-stage";
            var strong = await Run(weakStage);
            TestAssert.That(strong == new DavGenericPutStatus(DavGenericPutPhase.ReadBack, ReadbackETag: tag) &&
                await Run(weakStage) == strong && events.SequenceEqual(["GET", "GET", "GET", "GET"]),
                "The stage did not harden through full GET alone or repeated a verified GET.");

            events.Clear();
            var unknown = Plan(Original("unknown.jpg"));
            using (var journal = Open(unknown)) journal.RecordPutStarted();
            var held = await Run(unknown);
            TestAssert.That(held.Phase == DavGenericPutPhase.Started, "Visible bytes conferred a PUT acknowledgement.");
            scenario = "absent";
            var absent = await Run(unknown);
            TestAssert.That(absent.Phase == DavGenericPutPhase.Missing && events.SequenceEqual(["HEAD", "HEAD"]),
                "An unanswered PUT triggered bytes or an unverified restart.");
            TestAssert.That(await RunPrepared(unknown) == DavFileUploadOutcome.MissingStage && events.SequenceEqual(["HEAD", "HEAD"]),
                "The prepared pass retried a conclusively missing PUT.");
            await TestAssert.ThrowsAsync<InvalidDataException>(() => RunPrepared(Plan(unknown.Original)),
                "A pass on an unreserved intent replaced the previous missing PUT.");
            TestAssert.That(events.SequenceEqual(["HEAD", "HEAD"]), "An unreserved intent reached DAV.");

            if (!OperatingSystem.IsWindows()) return;
            foreach (var name in new[] { "native-early.jpg", "native-original.jpg" })
            {
                File.WriteAllBytes(Path.Combine(localPath, name), bytes);
                var original = client.InspectFileUploadOriginal(folders, accountRevision, direction, grant.Revision, name, default);
                var intent = Plan(original);
                events.Clear();
                if (name == "native-early.jpg")
                {
                    scenario = "early";
                    await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(intent), "An early 201 without the native body was accepted.");
                    scenario = "absent";
                    var missing = await Run(intent);
                    TestAssert.That(missing.Phase == DavGenericPutPhase.Missing && events.SequenceEqual(["PUT", "HEAD"]),
                        "An early 201 permitted a new PUT after reopening.");
                    var retry = Plan(original);
                    TestAssert.That(retry.Stage != intent.Stage, "A fresh PUT reused the abandoned `.part` URL.");
                    scenario = "matching";
                    var recoveredOriginal = await Run(retry);
                    TestAssert.That(recoveredOriginal.Phase == DavGenericPutPhase.ReadBack &&
                        events.SequenceEqual(["PUT", "HEAD", "PUT", "GET"]), "A fresh stage did not submit and verify the full original.");
                    await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(intent), "The abandoned ID reopened after the new upload.");
                }
                else
                {
                    scenario = "matching";
                    var transferred = await Run(intent);
                    TestAssert.That(transferred.Phase == DavGenericPutPhase.ReadBack && events.SequenceEqual(["PUT", "GET"]),
                        "The native original was not read back after a single actual PUT.");
                }
            }
        }
        finally { root.Delete(true); }
    }

    internal static async Task GenericUploadPublicationAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-generic-move-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var accountRevision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var localPath = Directory.CreateDirectory(Path.Combine(root.FullName, "local")).FullName;
            var direction = DavFileDirection.PhotoUpload;
            var local = OperatingSystem.IsWindows() ? DavLocalFolder.Select(direction, localPath) :
                new DavLocalFolder(@"C:\Fixture", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture", new(1, 2, 3), 4);
            var grant = folders.Save(accountRevision, direction, null, ["Photos"], local);
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "original-uploads")).FullName;
            var bytes = RandomNumberGenerator.GetBytes(1_025);
            var sha = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            const string stageTag = "\"private-stage\"";
            const string finalTag = "\"final-version\"";
            const string successorTag = "\"successor-version\"";
            var revisedBytes = (byte[])bytes.Clone();
            revisedBytes[0] ^= 0x01;
            var replacing = false;
            var replacementMoved = false;
            var witness = new DeviceFileNativeDirectory.CollectionSignature(new(1, 5, 6), bytes.LongLength, 7, 8, 9, 0);
            var events = new List<string>();
            var scenario = "lost";
            DavFileUploadIntent? activeIntent = null;
            using var http = new HttpClient(new Handler(request =>
            {
                var intent = activeIntent ?? throw new InvalidOperationException("No expected upload intent.");
                var final = intent.Original.Href;
                events.Add(request.Method.Method);
                TestAssert.That(request.RequestUri == (request.Method.Method == "MOVE" ? intent.Stage : final) &&
                    request.Headers.Authorization?.Scheme == "Basic", "Publication left the exact saved account and URL.");
                var response = new HttpResponseMessage(HttpStatusCode.OK) { RequestMessage = request };
                if (request.Method == HttpMethod.Head)
                    response.StatusCode = scenario == "occupied" ? HttpStatusCode.OK : HttpStatusCode.NotFound;
                else if (request.Method.Method == "MOVE")
                {
                    TestAssert.That(request.Headers.GetValues("Destination").Single() == final.AbsoluteUri &&
                        request.Headers.GetValues("Overwrite").Single() == (replacing ? "T" : "F") && request.Headers.IfMatch.Single().Tag == stageTag,
                        "MOVE lacked exact no-replace and source version requirements.");
                    if (replacing)
                    {
                        var tagged = $"<{intent.Stage.AbsoluteUri}> ([{stageTag}]) <{final.AbsoluteUri}> ([{finalTag}])";
                        TestAssert.That(request.Headers.GetValues("If").Single() == tagged, "Replacement did not constrain both resources.");
                        response.StatusCode = HttpStatusCode.NoContent;
                        response.Headers.ETag = new(successorTag);
                        replacementMoved = true;
                    }
                    else
                    {
                        response.StatusCode = scenario == "late" ? HttpStatusCode.PreconditionFailed : HttpStatusCode.Created;
                        if (scenario is "strong" or "different-tag") response.Headers.ETag = new(finalTag);
                    }
                }
                else
                {
                    TestAssert.That(request.Method == HttpMethod.Get && request.Headers.AcceptEncoding.Single().Value == "identity",
                        "Final readback was not an independent full GET.");
                    if (replacing)
                        TestAssert.That(replacementMoved ? request.Headers.IfMatch.Count == 0 : request.Headers.IfMatch.Single().Tag == finalTag,
                            "Predecessor and successor readbacks shared or dropped the wrong validator.");
                    response.Content = scenario == "extra"
                        ? new StreamContent(new UnseekableMemoryStream(bytes.Append((byte)42).ToArray()))
                        : new ByteArrayContent(replacementMoved ? revisedBytes : bytes);
                    response.Headers.ETag = new(replacementMoved ? successorTag : scenario == "different-tag" ? "\"independent-version\"" : finalTag);
                }
                return Task.FromResult(response);
            }));
            using var client = new NextcloudDavClient(settings, http);
            DavGenericUploadJournal Open(DavFileUploadIntent intent) => client.OpenGenericUploadJournal(folders, intent, privateRoot, protector, default);
            Task<DavGenericMoveStatus> Run(DavFileUploadIntent intent) => client.PublishGenericOriginalAsync(folders, intent, privateRoot, protector, default);
            DavFileUploadIntent Plan(string name, bool native = false)
            {
                var original = native
                    ? client.InspectFileUploadOriginal(folders, accountRevision, direction, grant.Revision, name, default)
                    : new DavFileUploadOriginal(name, new Uri("https://cloud.example/nested/Photos/" + name),
                        accountRevision, direction, grant.Id, grant.Revision, witness, sha);
                var intent = client.PlanFileUploadOriginal(folders, original, Guid.NewGuid(), default);
                using var journal = Open(intent);
                journal.RecordPutStarted();
                journal.RecordCreated(intent.Stage, HttpMethod.Put, HttpStatusCode.Created, bytes.LongLength, sha, stageTag);
                journal.RecordReadback(intent.Stage, HttpMethod.Get, HttpStatusCode.OK, bytes.LongLength, sha, stageTag);
                activeIntent = intent;
                events.Clear();
                return intent;
            }

            var lost = Plan("lost-move.jpg");
            using (var journal = Open(lost)) journal.RecordMoveStarted(lost.Stage, lost.Original.Href, stageTag);
            var matched = await Run(lost);
            TestAssert.That(matched.Phase == DavGenericMovePhase.Matched && matched.OwnETag is null && events.SequenceEqual(["GET"]),
                "A lost MOVE was resent or acquired the final ETag from equality.");

            var savedAck = Plan("saved-move-ack.jpg");
            using (var journal = Open(savedAck))
            {
                journal.RecordMoveStarted(savedAck.Stage, savedAck.Original.Href, stageTag);
                journal.RecordMoveResponse(savedAck.Stage, savedAck.Original.Href, new HttpMethod("MOVE"), HttpStatusCode.Created, finalTag);
            }
            scenario = "extra";
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(savedAck), "Extra final bytes acquired a version receipt.");
            scenario = "strong";
            var verified = await Run(savedAck);
            TestAssert.That(verified.Phase == DavGenericMovePhase.Verified && verified.OwnETag == finalTag && events.SequenceEqual(["GET", "GET"]),
                "A durable MOVE 201 did not require a separate exact final readback.");

            events.Clear();
            DavFileUploadOriginal Edited(DavFileUploadOriginal original) => original with { Sha256 = new string('b', 64) };
            DavFileUploadIntent Replace(DavFileUploadOriginal original) =>
                client.PrepareGenericUploadReplacement(folders, original, privateRoot, protector, default);
            DavFileUploadIntent Reconcile(DavFileUploadOriginal original) =>
                client.ReconcileFileUploadOriginal(folders, original, privateRoot, protector, default);
            TestAssert.Throws<InvalidDataException>(() => Replace(Edited(lost.Original)), "A matching foreign target became an own predecessor.");
            TestAssert.That(Reconcile(lost.Original) == lost, "An unchanged read-only match acquired another attempt.");
            TestAssert.Throws<InvalidDataException>(() => Reconcile(Edited(lost.Original)), "An automatic pass replaced a read-only match.");
            TestAssert.Throws<InvalidDataException>(() => Replace(savedAck.Original), "Unchanged local bytes prepared a replacement.");
            var revised = Edited(savedAck.Original);
            var replacement = Reconcile(revised);
            TestAssert.That(replacement.Id != savedAck.Id && replacement.Stage != savedAck.Stage &&
                client.ResumeOrPlanGenericUploadOriginal(folders, revised, privateRoot, protector, default) == replacement,
                "The pending replacement lost its new stage on reopening.");
            TestAssert.That(Reconcile(revised) == replacement, "Automatic reconciliation replaced a pending identical update.");
            TestAssert.Throws<InvalidDataException>(() => Replace(revised), "A second pending replacement bypassed the first.");
            TestAssert.Throws<InvalidDataException>(() => Open(savedAck).Dispose(), "The spent predecessor attempt gained new send rights.");
            using (var journal = Open(replacement))
            {
                var previous = new DavGenericUploadPredecessor(savedAck.Id, finalTag, bytes.LongLength, sha);
                TestAssert.That(journal.ReadPredecessor() == previous, "The protected exact predecessor was lost.");
                journal.RecordPutStarted();
                journal.RecordCreated(replacement.Stage, HttpMethod.Put, HttpStatusCode.Created, bytes.LongLength, revised.Sha256, stageTag);
                journal.RecordReadback(replacement.Stage, HttpMethod.Get, HttpStatusCode.OK, bytes.LongLength, revised.Sha256, stageTag);
                TestAssert.That(journal.ReadPredecessor() == previous, "Preparing the new stage consumed ownership of the old version.");
                TestAssert.Throws<InvalidDataException>(() => journal.RecordMoveStarted(replacement.Stage, revised.Href, stageTag),
                    "A prepared replacement acquired ordinary new-name publication authority.");
            }
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(replacement), "A replacement fell back to free-name publication.");
            TestAssert.That(events.Count == 0, "Replacement preparation or a rejected ordinary publication reached the server.");

            if (!OperatingSystem.IsWindows()) return;
            foreach (var mode in new[] { "occupied", "late", "strong", "untagged", "different-tag" })
            {
                scenario = mode;
                var name = mode + ".jpg";
                File.WriteAllBytes(Path.Combine(localPath, name), bytes);
                var intent = Plan(name, native: true);
                var result = await Run(intent);
                string[] expected = mode switch { "occupied" => ["HEAD"], "late" => ["HEAD", "MOVE"], _ => ["HEAD", "MOVE", "GET"] };
                TestAssert.That(events.SequenceEqual(expected), "An occupied or late-colliding name received publication or repeated requests.");
                if (mode is "occupied" or "late")
                {
                    TestAssert.That(result.Phase == DavGenericMovePhase.Conflict && result.OwnETag is null,
                        "A collision produced an ownership receipt.");
                    await Run(intent);
                    TestAssert.That(events.SequenceEqual(expected), "A protected conflict was retried.");
                }
                else if (mode == "different-tag")
                    TestAssert.That(result.Phase == DavGenericMovePhase.Matched && result.OwnETag is null,
                        "Equal target bytes under a different validator acquired ownership.");
                else
                    TestAssert.That(result.Phase == DavGenericMovePhase.Verified && result.OwnETag == (mode == "strong" ? finalTag : null),
                        "A strong receipt was lost or a MOVE without a strong ETag acquired ownership.");
            }

            var editedPath = Path.Combine(localPath, "locally-edited.jpg");
            File.WriteAllBytes(editedPath, bytes);
            var edited = Plan("locally-edited.jpg", native: true);
            var originalWriteTime = File.GetLastWriteTimeUtc(editedPath);
            var altered = (byte[])bytes.Clone();
            altered[0] ^= 0x80;
            File.WriteAllBytes(editedPath, altered);
            File.SetLastWriteTimeUtc(editedPath, originalWriteTime);
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(edited),
                "A same-length local edit kept its permission to publish the old staged original.");
            TestAssert.That(events.Count == 0, "A changed local original reached the destination server.");

            const string replaceName = "native-replacement.jpg";
            var replacePath = Path.Combine(localPath, replaceName);
            File.WriteAllBytes(replacePath, bytes);
            scenario = "strong";
            var owned = Plan(replaceName, native: true);
            TestAssert.That((await Run(owned)).OwnETag == finalTag, "The original native version lacked its own receipt.");
            File.WriteAllBytes(replacePath, revisedBytes);
            var revisedNative = client.InspectFileUploadOriginal(folders, accountRevision, direction, grant.Revision, replaceName, default);
            var nextNative = Replace(revisedNative);
            using (var journal = Open(nextNative))
            {
                journal.RecordPutStarted();
                journal.RecordCreated(nextNative.Stage, HttpMethod.Put, HttpStatusCode.Created, revisedBytes.LongLength, revisedNative.Sha256, stageTag);
                journal.RecordReadback(nextNative.Stage, HttpMethod.Get, HttpStatusCode.OK, revisedBytes.LongLength, revisedNative.Sha256, stageTag);
            }
            activeIntent = nextNative;
            replacing = true;
            events.Clear();
            var updated = await client.PublishGenericReplacementAsync(folders, nextNative, privateRoot, protector, default);
            TestAssert.That(updated.Phase == DavGenericMovePhase.Verified && updated.OwnETag == successorTag &&
                events.SequenceEqual(["GET", "MOVE", "GET"]), "The native replacement was not fully verified around one conditional MOVE.");
        }
        finally { root.Delete(true); }
    }

    internal static async Task GenericUploadDeletionAsync()
    {
        if (!OperatingSystem.IsWindows()) return;
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-generic-delete-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var accountRevision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var localPath = Directory.CreateDirectory(Path.Combine(root.FullName, "local")).FullName;
            var direction = DavFileDirection.PhotoUpload;
            var grant = folders.Save(accountRevision, direction, null, ["Photos"], DavLocalFolder.Select(direction, localPath));
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "original-uploads")).FullName;
            const string name = "owned.jpg";
            var native = Path.Combine(localPath, name);
            var bytes = RandomNumberGenerator.GetBytes(1_025);
            File.WriteAllBytes(native, bytes);
            const string ownTag = "\"own-version\"";
            const string stageTag = "\"private-stage\"";
            var final = new Uri("https://cloud.example/nested/Photos/owned.jpg");
            var events = new List<string>();
            var readding = false;
            using var http = new HttpClient(new Handler(request =>
            {
                events.Add(request.Method.Method);
                TestAssert.That(request.RequestUri == final && request.Headers.Authorization?.Scheme == "Basic",
                    "The deletion request escaped the exact saved account and target.");
                var response = new HttpResponseMessage(HttpStatusCode.OK) { RequestMessage = request };
                if (request.Method == HttpMethod.Head)
                {
                    TestAssert.That(request.Headers.IfMatch.Count == 0, "The absence proof was not an independent HEAD.");
                    response.StatusCode = readding ? HttpStatusCode.OK : HttpStatusCode.NotFound;
                }
                else
                {
                    TestAssert.That(request.Headers.IfMatch.Single().Tag == ownTag, "The old version was not tested conditionally.");
                    if (request.Method == HttpMethod.Delete) response.StatusCode = HttpStatusCode.NoContent;
                    else
                    {
                        TestAssert.That(request.Method == HttpMethod.Get, "The upload deletion changed HTTP verbs.");
                        response.Content = new ByteArrayContent(bytes);
                        response.Headers.ETag = new(ownTag);
                    }
                }
                return Task.FromResult(response);
            }));
            using var client = new NextcloudDavClient(settings, http);
            var original = client.InspectFileUploadOriginal(folders, accountRevision, direction, grant.Revision, name, default);
            var intent = client.PlanFileUploadOriginal(folders, original, Guid.NewGuid(), default);
            using (var journal = client.OpenGenericUploadJournal(folders, intent, privateRoot, protector, default))
            {
                journal.RecordPutStarted();
                journal.RecordCreated(intent.Stage, HttpMethod.Put, HttpStatusCode.Created, bytes.LongLength, original.Sha256, stageTag);
                journal.RecordReadback(intent.Stage, HttpMethod.Get, HttpStatusCode.OK, bytes.LongLength, original.Sha256, stageTag);
                journal.RecordMoveStarted(intent.Stage, final, stageTag);
                journal.RecordMoveResponse(intent.Stage, final, new HttpMethod("MOVE"), HttpStatusCode.Created, ownTag);
                journal.RecordFinalReadback(final, HttpMethod.Get, HttpStatusCode.OK, bytes.LongLength, original.Sha256, ownTag);
            }
            Task<DavGenericDeletePhase> Delete(string grantRevision) => client.DeleteGenericUploadOriginalAsync(folders,
                accountRevision, direction, grantRevision, name, privateRoot, protector, default);
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => Delete(grant.Revision), "An unset deletion switch allowed DELETE.");
            var deletionGrant = folders.SetDeletions(accountRevision, direction, grant.Revision, true);
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Delete(deletionGrant.Revision), "An existing local original lost its remote counterpart.");
            TestAssert.That(events.Count == 0, "An unapproved or locally present original reached the server.");
            File.Delete(native);
            var confirmed = await Delete(deletionGrant.Revision);
            TestAssert.That(confirmed == DavGenericDeletePhase.Confirmed && events.SequenceEqual(["GET", "DELETE", "HEAD"]),
                "An explicit native absence did not keep DELETE and HEAD evidence separate.");
            TestAssert.That(await Delete(deletionGrant.Revision) == DavGenericDeletePhase.Confirmed &&
                events.SequenceEqual(["GET", "DELETE", "HEAD"]), "Reopening reran a confirmed deletion.");

            File.WriteAllBytes(native, bytes);
            var restored = client.InspectFileUploadOriginal(folders, accountRevision, direction, deletionGrant.Revision, name, default);
            TestAssert.Throws<InvalidDataException>(() =>
                client.ReconcileFileUploadOriginal(folders, restored, privateRoot, protector, default),
                "Automatic reconciliation readded an explicitly deleted generic version.");
            TestAssert.Throws<InvalidDataException>(() =>
                client.ResumeOrPlanGenericUploadOriginal(folders, restored, privateRoot, protector, default),
                "A regular scan could replace a confirmed deletion with an upload.");
            var readd = client.PrepareGenericUploadReaddition(folders, restored, privateRoot, protector, default);
            TestAssert.That(readd.Id != intent.Id && readd.Stage != intent.Stage, "Readdition reused the deleted attempt or its private address.");
            using (var journal = client.OpenGenericUploadJournal(folders, readd, privateRoot, protector, default))
            {
                TestAssert.That(journal.ReadPredecessor() is null, "Readdition acquired conditional replacement rights.");
                journal.RecordPutStarted();
                journal.RecordCreated(readd.Stage, HttpMethod.Put, HttpStatusCode.Created, bytes.LongLength, restored.Sha256, stageTag);
                journal.RecordReadback(readd.Stage, HttpMethod.Get, HttpStatusCode.OK, bytes.LongLength, restored.Sha256, stageTag);
            }
            readding = true;
            events.Clear();
            var occupied = await client.PublishGenericOriginalAsync(folders, readd, privateRoot, protector, default);
            TestAssert.That(occupied.Phase == DavGenericMovePhase.Conflict && events.SequenceEqual(["HEAD"]),
                "A restored local original replaced a name occupied after deletion.");
        }
        finally { root.Delete(true); }
    }

    internal static Task NextcloudUploadJournalAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-nextcloud-journal-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture"), "synthetic-only", false);
            var revision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var local = new DavLocalFolder(@"C:\Fixture", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture", new(1, 2, 3), 4);
            var direction = DavFileDirection.VideoUpload;
            var grant = folders.Save(revision, direction, null, ["Videos"], local);
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "original-uploads")).FullName;
            using var http = new HttpClient(new Handler(_ => throw new InvalidOperationException("The journal made a network request.")));
            using var client = new NextcloudDavClient(settings, http);
            const long size = 2L * DavNextcloudUploadParts.PartBytes + 123;
            var witness = new DeviceFileNativeDirectory.CollectionSignature(new(1, 5, 6), size, 7, 8, 9, 0);
            var digest = new string('a', 64);
            var partSha = new string('b', 64);
            const string firstTag = "\"nextcloud-part-1\"";
            const string secondTag = "\"nextcloud-part-2\"";
            var mkcol = new HttpMethod("MKCOL");
            var propfind = new HttpMethod("PROPFIND");
            DavFileUploadOriginal Original(string name) => new(name,
                new Uri("https://cloud.example/nested/remote.php/dav/files/fixture/Videos/" + name),
                revision, direction, grant.Id, grant.Revision, witness, digest);
            DavFileUploadIntent Plan(DavFileUploadOriginal original) => client.PlanFileUploadOriginal(folders, original, Guid.NewGuid(), default);
            DavFileUploadIntent Resume(DavFileUploadOriginal original) =>
                client.ResumeOrPlanNextcloudUploadOriginal(folders, original, privateRoot, protector, default);
            DavNextcloudUploadJournal Open(DavFileUploadIntent intent) => client.OpenNextcloudUploadJournal(folders, intent, privateRoot, protector, default);

            var lost = Resume(Original("lost-collection.mp4"));
            using (var journal = Open(lost)) journal.RecordCollectionStarted(lost.Nextcloud!.Collection);
            var held = Resume(lost.Original);
            TestAssert.That(held == lost, "Scope recovery chose another collection after a lost MKCOL.");
            using (var reopened = Open(held))
            {
                TestAssert.That(reopened.ReadCollection() == DavNextcloudCollectionPhase.Started, "Opening inferred a lost MKCOL acknowledgement.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordCollectionStarted(lost.Nextcloud!.Collection),
                    "A second MKCOL was admitted.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordCollectionCreated(lost.Nextcloud!.Collection, mkcol, HttpStatusCode.Created),
                    "A reopened collection acquired a write acknowledgement.");
                TestAssert.Throws<InvalidDataException>(() => reopened.ReadPart(1), "An unconfirmed collection admitted parts.");
            }
            TestAssert.Throws<InvalidDataException>(() => Open(Plan(lost.Original)).Dispose(), "A new collection bypassed an unresolved end-name upload.");
            TestAssert.Throws<InvalidDataException>(() => Resume(lost.Original with { Sha256 = new string('c', 64) }),
                "A different original reopened the unresolved collection.");

            var intent = Plan(Original("original.mp4"));
            var parts = intent.Nextcloud!;
            var first = parts.GetPart(1);
            var second = parts.GetPart(2);
            var last = parts.GetPart(3);
            using (var journal = Open(intent))
            {
                TestAssert.Throws<IOException>(() => Open(intent).Dispose(), "Two journals owned the same Nextcloud upload.");
                TestAssert.Throws<IOException>(() => Resume(intent.Original), "Scope recovery bypassed the existing collection owner.");
                journal.RecordCollectionStarted(parts.Collection);
                journal.RecordCollectionCreated(parts.Collection, mkcol, HttpStatusCode.Created);
                TestAssert.Throws<InvalidDataException>(() => journal.RecordPartStarted(1, first.Href, HttpMethod.Head, HttpStatusCode.NotFound),
                    "HEAD was taken for a Nextcloud PROPFIND absence proof.");
                journal.RecordPartStarted(1, first.Href, propfind, HttpStatusCode.NotFound);
                TestAssert.Throws<InvalidDataException>(() => journal.RecordPartStarted(2, second.Href, propfind, HttpStatusCode.NotFound),
                    "Another part began while the first PUT was live.");
                journal.RecordPartCreated(1, first.Href, HttpMethod.Put, HttpStatusCode.Created, first.Bytes, partSha, firstTag);
                TestAssert.That(journal.ReadPart(1)?.Phase == DavNextcloudPartPhase.Acknowledged, "PUT ACK was treated as a part receipt.");
                TestAssert.Throws<InvalidDataException>(() => journal.RecordPartReadback(1, first.Href, propfind, HttpStatusCode.MultiStatus, first.Bytes, secondTag),
                    "A different part validator was accepted.");
                journal.RecordPartReadback(1, first.Href, propfind, HttpStatusCode.MultiStatus, first.Bytes, firstTag);
                journal.RecordPartStarted(2, second.Href, propfind, HttpStatusCode.NotFound);
            }

            var resumed = Resume(intent.Original);
            TestAssert.That(resumed == intent, "Scope recovery substituted another collection for existing parts.");
            using (var reopened = Open(resumed))
            {
                TestAssert.That(reopened.ReadPart(1) == new DavNextcloudPartStatus(DavNextcloudPartPhase.Verified, partSha, firstTag, firstTag),
                    "The first part's full proof was lost.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordPartReadback(2, second.Href, propfind, HttpStatusCode.MultiStatus, second.Bytes, secondTag),
                    "A visible part supplied a lost PUT acknowledgement.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordPartStarted(1, first.Href, propfind, HttpStatusCode.MultiStatus),
                    "An available part was authorized to send again.");
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordPartStarted(2, first.Href, propfind, HttpStatusCode.NotFound),
                    "Absence at a different URI allowed a retry.");
                reopened.RecordPartStarted(2, second.Href, propfind, HttpStatusCode.NotFound);
                reopened.RecordPartCreated(2, second.Href, HttpMethod.Put, HttpStatusCode.Created, second.Bytes, partSha, null);
                reopened.RecordPartReadback(2, second.Href, propfind, HttpStatusCode.MultiStatus, second.Bytes, secondTag);
                reopened.RecordPartStarted(3, last.Href, propfind, HttpStatusCode.NotFound);
                TestAssert.Throws<InvalidDataException>(() => reopened.RecordPartCreated(3, last.Href, HttpMethod.Put, HttpStatusCode.Created, 122, partSha, null),
                    "A short final part advanced the journal.");
                reopened.RecordPartCreated(3, last.Href, HttpMethod.Put, HttpStatusCode.Created, 123, partSha, null);
                reopened.RecordPartReadback(3, last.Href, propfind, HttpStatusCode.MultiStatus, 123, "\"last\"");
                TestAssert.That(reopened.ReadPart(1)?.ReadbackETag == firstTag && reopened.ReadPart(2)?.ReadbackETag == secondTag,
                    "Retrying a missing part changed another part.");
                folders.Revoke(revision, direction, grant.Revision);
                TestAssert.Throws<InvalidOperationException>(() => reopened.ReadPart(3), "A reopened Nextcloud journal ignored revocation.");
            }
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static async Task NextcloudUploadPartTransportAsync()
    {
        if (!OperatingSystem.IsWindows()) return;
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-nextcloud-transfer-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture"), "synthetic-only", false);
            var revision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var localPath = Directory.CreateDirectory(Path.Combine(root.FullName, "local")).FullName;
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "uploads")).FullName;
            var direction = DavFileDirection.VideoUpload;
            var grant = folders.Save(revision, direction, null, ["Videos"], DavLocalFolder.Select(direction, localPath));
            const string leaf = "original.mp4";
            var bytes = RandomNumberGenerator.GetBytes(DavNextcloudUploadParts.PartBytes + 123);
            File.WriteAllBytes(Path.Combine(localPath, leaf), bytes);
            var received = new Dictionary<int, byte[]>();
            var puts = new List<int>();
            var mkcolCount = 0;
            var assemblyMoves = 0;
            var finalMoves = 0;
            var finalReads = 0;
            var finalDeletes = 0;
            var confirmedAbsences = 0;
            var stagePresent = false;
            byte[]? finalBytes = null;
            var fail = true;
            DavFileUploadIntent? active = null;
            const string assemblyTag = "\"nextcloud-stage\"";
            const string finalTag = "\"nextcloud-final\"";
            const string updatedTag = "\"nextcloud-updated\"";
            const string readdedTag = "\"nextcloud-readded\"";
            XNamespace dav = "DAV:";
            string Tag(int part) => $"\"part-{part}\"";
            XElement Row(Uri uri, int? number) => new(dav + "response", new XElement(dav + "href", uri.AbsolutePath),
                new XElement(dav + "propstat", new XElement(dav + "prop",
                    new XElement(dav + "resourcetype", number is null ? new XElement(dav + "collection") : null),
                    number is int index ? new XElement(dav + "getcontentlength", received[index].Length) : null,
                    number is int tagPart ? new XElement(dav + "getetag", Tag(tagPart)) : null),
                    new XElement(dav + "status", "HTTP/1.1 200 OK")));
            using var http = new HttpClient(new Handler(async request =>
            {
                var intent = active ?? throw new InvalidOperationException("No expected upload.");
                var parts = intent.Nextcloud!;
                var resource = request.RequestUri!;
                if (resource == intent.Original.Href)
                {
                    if (request.Method == HttpMethod.Head)
                    {
                        if (finalDeletes != 0 && finalBytes is null) confirmedAbsences++;
                        return new HttpResponseMessage(finalBytes is null ? HttpStatusCode.NotFound : HttpStatusCode.OK) { RequestMessage = request };
                    }
                    if (request.Method == HttpMethod.Delete)
                    {
                        TestAssert.That(finalMoves == 2 && finalBytes is not null && request.Headers.IfMatch.Single().Tag == updatedTag,
                            "DELETE was not constrained to the exact acknowledged replacement.");
                        finalDeletes++;
                        finalBytes = null;
                        return new HttpResponseMessage(HttpStatusCode.NoContent) { RequestMessage = request };
                    }
                    TestAssert.That(request.Method == HttpMethod.Get && finalBytes is not null, "The final GET did not follow an actual MOVE.");
                    finalReads++;
                    var readback = new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(finalBytes!), RequestMessage = request };
                    readback.Headers.ETag = new(finalMoves == 1 ? finalTag : finalMoves == 2 ? updatedTag : readdedTag);
                    return readback;
                }
                if (resource == intent.Stage)
                {
                    if (request.Method.Method == "MOVE")
                    {
                        var replacing = finalMoves == 1;
                        TestAssert.That(finalMoves < 3 && stagePresent && (finalBytes is not null) == replacing &&
                            request.Headers.GetValues("Destination").Single() == intent.Original.Href.AbsoluteUri &&
                            request.Headers.GetValues("Overwrite").Single() == (replacing ? "T" : "F") &&
                            request.Headers.IfMatch.Single().Tag == assemblyTag,
                            "The final MOVE lacked conditional admission or used the wrong name.");
                        if (replacing)
                            TestAssert.That(request.Headers.GetValues("If").Single() ==
                                $"<{intent.Stage.AbsoluteUri}> ([{assemblyTag}]) <{intent.Original.Href.AbsoluteUri}> ([{finalTag}])",
                                "The replacement did not bind both resource tags.");
                        finalMoves++;
                        stagePresent = false;
                        finalBytes = bytes.ToArray();
                        var finalMove = new HttpResponseMessage(replacing ? HttpStatusCode.NoContent : HttpStatusCode.Created) { RequestMessage = request };
                        finalMove.Headers.ETag = new(replacing ? updatedTag : finalMoves == 3 ? readdedTag : finalTag);
                        return finalMove;
                    }
                    if (request.Method == HttpMethod.Head)
                        return new HttpResponseMessage(stagePresent ? HttpStatusCode.OK : HttpStatusCode.NotFound) { RequestMessage = request };
                    TestAssert.That(request.Method == HttpMethod.Get && stagePresent && request.Headers.IfMatch.Single().Tag == assemblyTag,
                        "Assembly did not use an independent validator-bound stage readback.");
                    var readback = new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(bytes), RequestMessage = request };
                    readback.Headers.ETag = new(assemblyTag);
                    return readback;
                }
                if (resource == parts.AssemblySource)
                {
                    TestAssert.That(request.Method.Method == "MOVE" && request.Headers.GetValues("Overwrite").Single() == "F" &&
                        request.Headers.GetValues("Destination").Single() == intent.Stage.AbsoluteUri &&
                        request.Headers.GetValues("OC-Total-Length").Single() == bytes.Length.ToString(System.Globalization.CultureInfo.InvariantCulture),
                        "Assembly targeted the wrong resource or could overwrite a stage.");
                    assemblyMoves++;
                    stagePresent = true;
                    var assemblyMove = new HttpResponseMessage(HttpStatusCode.Created) { RequestMessage = request };
                    assemblyMove.Headers.ETag = new(assemblyTag);
                    return assemblyMove;
                }
                var collection = resource == parts.Collection;
                var number = collection ? 0 : int.Parse(resource.Segments[^1], System.Globalization.CultureInfo.InvariantCulture);
                TestAssert.That(request.Headers.Authorization?.Scheme == "Basic" &&
                    request.Headers.GetValues("Destination").Single() == intent.Stage.AbsoluteUri &&
                    request.Headers.GetValues("OC-Total-Length").Single() == bytes.Length.ToString(System.Globalization.CultureInfo.InvariantCulture) &&
                    (collection || resource == parts.GetPart(number).Href), "The upload request escaped the scoped Nextcloud resources.");
                var response = new HttpResponseMessage(HttpStatusCode.OK) { RequestMessage = request };
                if (request.Method.Method == "MKCOL")
                {
                    mkcolCount++;
                    response.StatusCode = HttpStatusCode.Created;
                    return response;
                }
                if (request.Method == HttpMethod.Put)
                {
                    puts.Add(number);
                    var part = parts.GetPart(number);
                    TestAssert.That(request.Headers.IfNoneMatch.Single().Tag == "*" && request.Content?.Headers.ContentLength == part.Bytes,
                        "A chunk PUT lacked exact conditional admission.");
                    using var output = new MemoryStream();
                    await request.Content!.CopyToAsync(output).ConfigureAwait(false);
                    var sent = output.ToArray();
                    TestAssert.That(sent.AsSpan().SequenceEqual(bytes.AsSpan((int)part.Offset, part.Bytes)), "The native chunk offset or exact bytes changed.");
                    if (number == 2 && fail)
                    {
                        fail = false;
                        throw new HttpRequestException("Test lost second part before receipt.");
                    }
                    received.Add(number, sent);
                    response.StatusCode = HttpStatusCode.Created;
                    response.Headers.ETag = new(Tag(number));
                    return response;
                }
                TestAssert.That(request.Method.Method == "PROPFIND" && request.Headers.GetValues("Depth").Single() == (collection ? "1" : "0"),
                    "The collection and part proof were not distinguished.");
                if (!collection && !received.ContainsKey(number))
                {
                    response.StatusCode = HttpStatusCode.NotFound;
                    return response;
                }
                response.StatusCode = HttpStatusCode.MultiStatus;
                var xml = collection
                    ? new XElement(dav + "multistatus", Row(parts.Collection, null), received.Keys.Select(index => Row(parts.GetPart(index).Href, index)))
                    : new XElement(dav + "multistatus", Row(parts.GetPart(number).Href, number));
                response.Content = new StringContent(xml.ToString());
                return response;
            }));
            using var client = new NextcloudDavClient(settings, http);
            var original = client.InspectFileUploadOriginal(folders, revision, direction, grant.Revision, leaf, default);
            var intent = client.ReconcileFileUploadOriginal(folders, original, privateRoot, protector, default);
            active = intent;
            Task<int> Transfer(DavFileUploadIntent plan) => client.TransferNextcloudUploadPartsAsync(folders, plan, privateRoot, protector, default);
            await TestAssert.ThrowsAsync<HttpRequestException>(() => Transfer(intent), "The injected interruption did not reach the second PUT.");
            var resumed = client.ResumeOrPlanNextcloudUploadOriginal(folders, original, privateRoot, protector, default);
            var count = await Transfer(resumed);
            TestAssert.That(resumed == intent && count == 2 && mkcolCount == 1 && puts.SequenceEqual([1, 2, 2]) &&
                received.OrderBy(part => part.Key).SelectMany(part => part.Value).SequenceEqual(bytes),
                "Nextcloud did not resume only the missing part or original readback differed.");
            var assembled = await client.AssembleNextcloudUploadAsync(folders, resumed, privateRoot, protector, default);
            TestAssert.That(assembled == new DavNextcloudAssemblyStatus(DavNextcloudAssemblyPhase.Verified, assemblyTag, assemblyTag) &&
                assemblyMoves == 1, "The complete verified parts did not produce one independently read stage.");
            TestAssert.That(await client.AssembleNextcloudUploadAsync(folders, resumed, privateRoot, protector, default) == assembled &&
                assemblyMoves == 1, "Reopening an assembled stage attempted a second MOVE.");
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Transfer(resumed), "A spent assembly allowed more part PUTs.");
            var published = await client.PublishNextcloudOriginalAsync(folders, resumed, privateRoot, protector, default);
            TestAssert.That(published == new DavNextcloudPublicationStatus(DavNextcloudPublicationPhase.Verified, finalTag) &&
                finalMoves == 1 && finalReads == 1, "A final MOVE alone conferred ownership, or full readback failed.");
            TestAssert.That(await client.RunPreparedFileUploadAsync(folders, resumed, privateRoot, protector, default) ==
                DavFileUploadOutcome.Published &&
                finalMoves == 1 && finalReads == 2, "A completed final reopened the publication instead of checking it.");
            TestAssert.Throws<InvalidDataException>(() => client.PrepareNextcloudUploadReplacement(folders, original, privateRoot, protector, default),
                "Unchanged bytes reserved a replacement.");
            bytes[0] ^= 0x80;
            File.WriteAllBytes(Path.Combine(localPath, leaf), bytes);
            var changed = client.InspectFileUploadOriginal(folders, revision, direction, grant.Revision, leaf, default);
            var replacement = client.ReconcileFileUploadOriginal(folders, changed, privateRoot, protector, default);
            TestAssert.That(replacement.Id != resumed.Id && replacement.Stage != resumed.Stage &&
                replacement.Nextcloud!.Collection != resumed.Nextcloud!.Collection &&
                client.ReconcileFileUploadOriginal(folders, changed, privateRoot, protector, default) == replacement,
                "The changed original reused the old resources or failed to reopen its pending collection.");
            using (var journal = client.OpenNextcloudUploadJournal(folders, replacement, privateRoot, protector, default))
            {
                TestAssert.That(journal.ReadPredecessor() == new DavNextcloudUploadPredecessor(resumed.Id, finalTag, original.Source.Size, original.Sha256) &&
                    journal.ReadCollection() == DavNextcloudCollectionPhase.Ready && journal.ReadAssembly() is null,
                    "The replacement lost its own prior version or inherited old transfer progress.");
            }
            await TestAssert.ThrowsAsync<InvalidDataException>(
                () => client.PublishNextcloudOriginalAsync(folders, replacement, privateRoot, protector, default),
                "A successor could use the ordinary new-name publication path.");
            received.Clear();
            active = replacement;
            var updated = await client.RunPreparedFileUploadAsync(folders, replacement, privateRoot, protector, default);
            TestAssert.That(updated == DavFileUploadOutcome.Published &&
                finalMoves == 2 && finalReads == 4 && assemblyMoves == 2,
                "The own predecessor was not independently verified before one attempted update and full final readback.");
            Task<DavNextcloudDeletePhase> Delete(string grantRevision) => client.DeleteNextcloudUploadOriginalAsync(folders,
                revision, direction, grantRevision, leaf, privateRoot, protector, default);
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => Delete(grant.Revision), "An unset deletion switch allowed DELETE.");
            var deletionGrant = folders.SetDeletions(revision, direction, grant.Revision, true);
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Delete(deletionGrant.Revision), "An existing local original lost its remote counterpart.");
            TestAssert.That(finalReads == 4 && finalDeletes == 0, "A denied deletion reached DAV.");
            File.Delete(Path.Combine(localPath, leaf));
            TestAssert.That(await Delete(deletionGrant.Revision) == DavNextcloudDeletePhase.Confirmed &&
                finalReads == 5 && finalDeletes == 1 && confirmedAbsences == 1,
                "The explicit deletion did not independently verify the old bytes, DELETE and absence.");
            TestAssert.That(await Delete(deletionGrant.Revision) == DavNextcloudDeletePhase.Confirmed &&
                finalReads == 5 && finalDeletes == 1 && confirmedAbsences == 1, "Reopening reran a confirmed deletion.");
            File.WriteAllBytes(Path.Combine(localPath, leaf), bytes);
            var restored = client.InspectFileUploadOriginal(folders, revision, direction, deletionGrant.Revision, leaf, default);
            TestAssert.Throws<InvalidDataException>(() =>
                client.ReconcileFileUploadOriginal(folders, restored, privateRoot, protector, default),
                "Automatic reconciliation readded an explicitly deleted Nextcloud version.");
            TestAssert.Throws<InvalidDataException>(() =>
                client.ResumeOrPlanNextcloudUploadOriginal(folders, restored, privateRoot, protector, default),
                "A regular scan could replace a confirmed deletion with an upload.");
            var readded = client.PrepareNextcloudUploadReaddition(folders, restored, privateRoot, protector, default);
            TestAssert.That(readded.Id != replacement.Id && readded.Stage != replacement.Stage &&
                client.PrepareNextcloudUploadReaddition(folders, restored, privateRoot, protector, default) == readded,
                "The explicitly readded original reused the deleted ID or created several pending jobs.");
            received.Clear();
            active = readded;
            TestAssert.That(await Transfer(readded) == 2 &&
                (await client.AssembleNextcloudUploadAsync(folders, readded, privateRoot, protector, default)).Phase ==
                DavNextcloudAssemblyPhase.Verified, "A readded original inherited retired part receipts.");
            TestAssert.That(await client.PublishNextcloudOriginalAsync(folders, readded, privateRoot, protector, default) ==
                new DavNextcloudPublicationStatus(DavNextcloudPublicationPhase.Verified, readdedTag) &&
                finalMoves == 3 && finalReads == 6 && finalDeletes == 1,
                "Readdition was not a new no-replace MOVE with independent readback.");
        }
        finally { root.Delete(true); }
    }

    internal static async Task OpenBookUploadPassAsync()
    {
        if (!OperatingSystem.IsWindows()) return;
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-book-upload-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var revision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var local = Directory.CreateDirectory(Path.Combine(root.FullName, "originals")).FullName;
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "uploads")).FullName;
            foreach (var name in new[] { "a-holds.mp4", "b-closes.mp4", "c-untouched.mp4" })
                File.WriteAllBytes(Path.Combine(local, name), [1, 2, 3]);
            const DavFileDirection direction = DavFileDirection.VideoUpload;
            var owner = new NativeBookOwnerScope();
            owner.SetReady(true);
            var book = owner.CaptureLifetime(root.FullName, true)!;
            var requests = new List<Uri>();
            using var http = new HttpClient(new Handler(request =>
            {
                TestAssert.That(request.Method == HttpMethod.Put, "A held upload pass touched an unrelated remote operation.");
                requests.Add(request.RequestUri!);
                if (requests.Count == 2) owner.Invalidate();
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Conflict) { RequestMessage = request });
            }));
            using var client = new NextcloudDavClient(settings, http);
            Task<IReadOnlyList<DavBookUploadResult>> Run() =>
                client.RunSavedBookUploadPassAsync(folders, book, direction, privateRoot, protector, default);
            TestAssert.That((await Run()).Count == 0 && requests.Count == 0, "A book ran a file direction without a saved grant.");
            folders.Save(revision, direction, null, ["Videos"], DavLocalFolder.Select(direction, local));
            await TestAssert.ThrowsAsync<OperationCanceledException>(() => Run(), "The file pass crossed a native restore fence.");
            TestAssert.That(requests.Count == 2 && requests.Distinct().Count() == 2 && book.Cancellation.IsCancellationRequested,
                "One held file blocked another, or a stale book touched a third original.");
        }
        finally { root.Delete(true); }
    }

    internal static async Task BookOriginalScheduleAsync()
    {
        var owner = new NativeBookOwnerScope();
        owner.SetReady(true);
        var book = owner.CaptureLifetime("native", true)!;
        var downloadStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var downloadFinished = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var waiting = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var waitFinished = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var passes = 0;
        var delays = 0;
        var directions = new List<DavFileDirection>();
        var task = DavBookOriginalSchedule.RunAsync(token =>
        {
            passes++;
            return DavBookOriginalSchedule.RunDirectionsAsync(async direction =>
            {
                directions.Add(direction);
                if (passes == 2) owner.Invalidate();
                if (direction == DavFileDirection.PhotoDownload)
                {
                    downloadStarted.SetResult();
                    await downloadFinished.Task.WaitAsync(token);
                }
            }, token);
        }, book.Cancellation, async (interval, token) =>
        {
            TestAssert.That(interval == TimeSpan.FromMinutes(5) && ++delays == 1, "The scheduler changed or duplicated its retry interval.");
            waiting.SetResult();
            await waitFinished.Task.WaitAsync(token);
        });
        await downloadStarted.Task.WaitAsync(TimeSpan.FromSeconds(5));
        TestAssert.That(delays == 0 && passes == 1 && directions.SequenceEqual([
            DavFileDirection.PhotoUpload, DavFileDirection.VideoUpload, DavFileDirection.PhotoDownload
        ]), "A running download overlapped the next slot or started the retry delay.");
        downloadFinished.SetResult();
        await waiting.Task.WaitAsync(TimeSpan.FromSeconds(5));
        TestAssert.That(delays == 1 && passes == 1 && directions.Count == 4 && directions[^1] == DavFileDirection.VideoDownload,
            "The unified book pass did not finish all four slots before waiting.");
        waitFinished.SetResult();
        await TestAssert.ThrowsAsync<OperationCanceledException>(() => task.WaitAsync(TimeSpan.FromSeconds(5)),
            "The scheduler outlived its native book.");
        TestAssert.That(delays == 1 && passes == 2 && directions.Count == 5 && directions[^1] == DavFileDirection.PhotoUpload,
            "Book cancellation allowed another timer or slot.");
    }

    internal static async Task OpenBookDownloadAsync()
    {
        if (!OperatingSystem.IsWindows()) return;
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-book-download-");
        try
        {
            var protector = new DpapiCurrentUserProtector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = "generic-dav" },
                "synthetic-only", false);
            var revision = settings.ReadSnapshot().Revision;
            var folders = new DavFileFolderStore(settings, Path.Combine(root.FullName, "grants"), protector);
            var target = Directory.CreateDirectory(Path.Combine(root.FullName, "target")).FullName;
            var privateRoot = Directory.CreateDirectory(Path.Combine(root.FullName, "downloads")).FullName;
            const DavFileDirection direction = DavFileDirection.VideoDownload;
            const string serverPath = "/nested/Videos/";
            const string tag = "\"saved-version\"";
            var owner = new NativeBookOwnerScope();
            owner.SetReady(true);
            var book = owner.CaptureLifetime(root.FullName, true)!;
            var requests = new List<string>();
            var original = new byte[] { 4, 3, 2, 1 };
            string Row(string path, string kind, string properties) =>
                $"<d:response><d:href>{path}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype>{properties}</d:prop>" +
                "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>";
            string FileRow(string name) =>
                Row(serverPath + name, "", $"<d:getcontentlength>4</d:getcontentlength><d:getetag>{tag}</d:getetag>");
            var includeNewOriginal = false;
            string Listing() => "<d:multistatus xmlns:d=\"DAV:\">" +
                Row(serverPath, "<d:collection/>", "") +
                FileRow("a-conflict.mp4") + FileRow("b-verified.mp4") +
                (includeNewOriginal ? FileRow("c-new.mp4") : "") +
                "</d:multistatus>";
            using var http = new HttpClient(new Handler(request =>
            {
                var name = request.RequestUri!.Segments[^1];
                requests.Add(request.Method.Method + " " + name);
                var response = new HttpResponseMessage(HttpStatusCode.OK) { RequestMessage = request };
                if (request.Method.Method == "PROPFIND")
                {
                    TestAssert.That(request.RequestUri.AbsolutePath == serverPath && request.Headers.GetValues("Depth").Single() == "1",
                        "A book download escaped the exact saved collection.");
                    response.StatusCode = HttpStatusCode.MultiStatus;
                    response.Content = new StringContent(Listing());
                }
                else if (name == "a-conflict.mp4") response.StatusCode = HttpStatusCode.PreconditionFailed;
                else
                {
                    TestAssert.That(name is ("b-verified.mp4" or "c-new.mp4") && request.Headers.IfMatch.Single().Tag == tag,
                        "The protected download omitted the exact advertised version.");
                    response.Headers.ETag = new(tag);
                    response.Content = request.Method == HttpMethod.Head ? new ByteArrayContent([]) : new ByteArrayContent(original);
                    response.Content.Headers.ContentLength = original.Length;
                }
                return Task.FromResult(response);
            }));
            using var client = new NextcloudDavClient(settings, http);
            Task<IReadOnlyList<DavBookDownloadItem<DavFileDownloadResult>>> Prepare() =>
                client.PrepareSavedBookDownloadPassAsync(folders, book, direction, privateRoot, protector, default);
            Task<IReadOnlyList<DavBookDownloadItem<DavFileDeliveryResult>>> Deliver() =>
                client.RunSavedBookDownloadPassAsync(folders, book, direction, privateRoot, protector, default);
            TestAssert.That((await Prepare()).Count == 0 && (await Deliver()).Count == 0 && requests.Count == 0,
                "A book listed DAV files without a saved download grant.");
            folders.Save(revision, direction, null, ["Videos"], DavLocalFolder.Select(direction, target));
            var prepared = await Prepare();
            var proof = new DavFileDownloadResult(original.Length, Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant(), tag);
            TestAssert.That(prepared.SequenceEqual([
                new("a-conflict.mp4", null),
                new("b-verified.mp4", proof)
            ]) && requests.SequenceEqual(["PROPFIND Videos/", "GET a-conflict.mp4", "GET b-verified.mp4"]),
                "One conflicting remote item blocked the other or produced a stage proof.");
            requests.Clear();
            TestAssert.That((await Prepare()).SequenceEqual(prepared) &&
                requests.SequenceEqual(["PROPFIND Videos/", "GET a-conflict.mp4", "HEAD b-verified.mp4"]),
                "A prepared strong version did not resume by independent HEAD only.");
            TestAssert.That(!Directory.EnumerateFileSystemEntries(target).Any(), "Preparation created a visible local destination.");

            var matchedName = Path.Combine(target, "b-verified.mp4");
            var publishedName = Path.Combine(target, "c-new.mp4");
            File.WriteAllBytes(matchedName, original);
            includeNewOriginal = true;
            requests.Clear();
            var delivered = await Deliver();
            TestAssert.That(delivered.SequenceEqual([
                new("a-conflict.mp4", null),
                new("b-verified.mp4", new(proof, DavFileDeliveryKind.Matched)),
                new("c-new.mp4", new(proof, DavFileDeliveryKind.Published))
            ]) && requests.SequenceEqual(["PROPFIND Videos/", "GET a-conflict.mp4", "HEAD b-verified.mp4", "GET c-new.mp4"]) &&
                File.ReadAllBytes(matchedName).SequenceEqual(original) && File.ReadAllBytes(publishedName).SequenceEqual(original),
                "The typed book pass did not preserve the match and publish the next original byte for byte.");
            File.Delete(matchedName);
            requests.Clear();
            var resumed = await Deliver();
            TestAssert.That(resumed.SequenceEqual([delivered[0], new("b-verified.mp4", null), delivered[2]]) &&
                requests.SequenceEqual(["PROPFIND Videos/", "GET a-conflict.mp4", "HEAD b-verified.mp4"]) &&
                !File.Exists(matchedName) && File.ReadAllBytes(publishedName).SequenceEqual(original),
                "A removed match was recreated or blocked native readback of the next item.");
            File.Delete(publishedName);
            var removed = await Deliver();
            TestAssert.That(removed.All(item => item.Result is null) && !File.Exists(matchedName) && !File.Exists(publishedName),
                "A removed publication was recreated by the book pass.");

            owner.SetReady(false);
            await TestAssert.ThrowsAsync<OperationCanceledException>(() => Deliver(), "A locked book still delivered remote originals.");
        }
        finally { root.Delete(true); }
    }

    internal static async Task ProtectedDownloadStreamingAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-protected-stream-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            var bytes = new byte[DavFileDownloadStage.BlockBytes + 3];
            RandomNumberGenerator.Fill(bytes);
            var sha = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            const string tag = "\"protected-version\"";
            var direction = DavFileDirection.PhotoDownload;
            var local = new DavLocalFolder(@"C:\Fixture", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture", new(1, 2, 3), 4);
            foreach (var provider in new[] { "nextcloud", "generic-dav" })
            {
                var server = provider == "nextcloud" ? "https://cloud.example/nested/remote.php/dav/files/fixture/" : "https://cloud.example/nested/";
                var original = new DavFileOriginal("image.jpg", new Uri(server + "Photos/image.jpg"), bytes.Length, tag);
                settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = provider },
                    "synthetic-only", false);
                var revision = settings.ReadSnapshot().Revision;
                var account = settings.WithDavFileAccount(revision, fingerprint => fingerprint);
                var store = new DavFileFolderStore(settings, Path.Combine(root.FullName, provider), protector);
                var grant = store.Save(revision, direction, null, ["Photos"], local);
                var stageRoot = Directory.CreateDirectory(Path.Combine(root.FullName, provider + "-protected")).FullName;
                var scope = new DavFileDownloadStageScope(account, grant.Id, direction, original.Href.AbsoluteUri, bytes.Length, tag);
                var events = new List<string>();
                var changedVersion = false;
                using var http = new HttpClient(new Handler(request =>
                {
                    events.Add(request.Method.Method);
                    TestAssert.That(request.RequestUri!.AbsoluteUri == original.Href.AbsoluteUri, "The protected stream changed its URL.");
                    HttpResponseMessage response;
                    if (request.Method == HttpMethod.Head)
                    {
                        response = new(HttpStatusCode.OK) { Content = new ByteArrayContent([]) };
                        response.Content.Headers.ContentLength = bytes.Length;
                    }
                    else if (request.Headers.Range is not null)
                    {
                        var offset = DavFileDownloadStage.BlockBytes;
                        TestAssert.That(request.Headers.Range.Ranges.Single().From == offset, "The retry skipped an uncommitted block.");
                        response = new(HttpStatusCode.PartialContent) { Content = new ByteArrayContent(bytes[offset..]) };
                        response.Content.Headers.ContentRange = new(offset, bytes.Length - 1, bytes.Length);
                    }
                    else
                    {
                        // With no advertised length, only the actual EOF
                        // check can catch this extra byte after the last block.
                        response = new(HttpStatusCode.OK) { Content = new StreamContent(new UnseekableMemoryStream(bytes.Append((byte)42).ToArray())) };
                    }
                    response.Headers.ETag = new(changedVersion ? "\"changed\"" : tag);
                    return Task.FromResult(response);
                }));
                using var client = new NextcloudDavClient(settings, http);
                Task<DavFileDownloadResult> Prepare(NextcloudDavClient current) => current.PrepareProtectedDownloadOriginalAsync(store, revision,
                    direction, grant.Revision, original, stageRoot, null, protector, null, default);
                await TestAssert.ThrowsAsync<InvalidDataException>(() => Prepare(client), "Extra bytes were accepted as a completed protected original.");
                TestAssert.That(events.SequenceEqual(["GET"]), "The initial protected copy resumed without a head.");
                var stageDirectory = Directory.EnumerateDirectories(stageRoot).Single();
                TestAssert.That(!File.Exists(Path.Combine(stageDirectory, "block-1.dpapi")),
                    "The final block persisted before authentic EOF.");
                using (var stage = new DavFileDownloadStage(stageRoot, null, scope, protector, () => { }))
                {
                    TestAssert.That(stage.ReadPrefix()?.Bytes == DavFileDownloadStage.BlockBytes, "The interrupted download exposed more than the durable prefix.");
                    TestAssert.Throws<IOException>(() => new DavFileDownloadStage(stageRoot, null, scope, protector, () => { }).Dispose(),
                        "A concurrent caller opened the same automatic stage for writing.");
                }
                using var resumed = new NextcloudDavClient(settings, http);
                 var verified = await Prepare(resumed);
                 TestAssert.That(verified == new DavFileDownloadResult(bytes.Length, sha, tag) && events.SequenceEqual(["GET", "HEAD", "GET"]),
                     "The protected retry did not authenticate the complete missing tail exactly once.");
                 TestAssert.That(await Prepare(resumed) == verified && events.SequenceEqual(["GET", "HEAD", "GET", "HEAD"]),
                     "A verified strong download was fetched again instead of rechecking its version.");
                Task<DavFileDeliveryResult> Publish() => resumed.DownloadAndPublishOriginalAsync(store, revision, direction,
                    grant.Revision, original, stageRoot, null, protector, null, default);
                 changedVersion = true;
                 await TestAssert.ThrowsAsync<InvalidDataException>(() => Publish(), "A changed server version reached native target creation.");
                 TestAssert.That(events.SequenceEqual(["GET", "HEAD", "GET", "HEAD", "HEAD"]), "A stale complete stage restarted or skipped its version admission.");
                 var nameDirectory = Directory.EnumerateDirectories(stageRoot, "name-*").Single();
                 TestAssert.That(!File.Exists(Path.Combine(nameDirectory, "head.dpapi")),
                     "A stale listing durably reserved the end name before version verification.");
                using (var stage = new DavFileDownloadStage(stageRoot, null, scope, protector, () => { }))
                {
                    TestAssert.That(stage.ReadVerifiedOriginal() == verified, "A reopened stage did not authenticate the completed original.");
                    stage.PlanTarget(local, verified);
                }
                await TestAssert.ThrowsAsync<InvalidOperationException>(() => Publish(), "An uncertain native plan was treated as retry authority.");
                TestAssert.That(events.Count == 5, "An uncertain native preparation restarted a remote transfer.");
                TestAssert.That(Directory.EnumerateDirectories(stageRoot).Order().SequenceEqual(new[] { stageDirectory, nameDirectory }.Order()),
                    "The same original acquired another protected stage.");
                Task<DavFileDeliveryResult> PublishVersion(DavFileOriginal version, string? id = null) =>
                    resumed.DownloadAndPublishOriginalAsync(store, revision, direction, grant.Revision, version, stageRoot, id, protector, null, default);
                await TestAssert.ThrowsAsync<InvalidDataException>(() => PublishVersion(original with { StrongETag = "\"new\"" }),
                    "A different server version bypassed the original end-name publication history.");
                await TestAssert.ThrowsAsync<InvalidDataException>(() => PublishVersion(original, Guid.NewGuid().ToString("N")),
                    "Another explicit stage ID bypassed the end-name history.");
                using (var reserved = new DavFileDownloadNameReservation(stageRoot, scope, null, protector, () => { }))
                    TestAssert.Throws<IOException>(() => new DavFileDownloadNameReservation(stageRoot, scope, null, protector, () => { }).Dispose(),
                        "A second writer acquired the end-name reservation concurrently.");
                var alias = new Uri(original.Href, original.Name.ToUpperInvariant());
                await TestAssert.ThrowsAsync<InvalidDataException>(() => PublishVersion(original with { Name = original.Name.ToUpperInvariant(), Href = alias }),
                    "A case alias bypassed the Windows end-name publication history.");
                File.Delete(Path.Combine(nameDirectory, "head.dpapi"));
                await TestAssert.ThrowsAsync<InvalidDataException>(() => Publish(), "A missing protected name head was treated as a fresh reservation.");
                TestAssert.That(events.Count == 5, "A rejected name reservation reached DAV.");
                DavFileDownloadStageScope[] otherScopes = [
                    scope with { StrongETag = "\"changed\"" },
                    scope with { Grant = Guid.NewGuid().ToString("N") },
                    scope with { Account = new string(scope.Account[0] == '0' ? '1' : '0', 64) }
                ];
                foreach (var otherScope in otherScopes)
                {
                    using var other = new DavFileDownloadStage(stageRoot, null, otherScope, protector, () => { });
                    TestAssert.That(other.DurableBytes == 0 && other.ReadVerifiedOriginal() is null && other.ReadTargetPreparation() is null,
                        "A different account, grant or original version inherited protected bytes or native target authority.");
                }
            }
        }
        finally { root.Delete(true); }
    }

    private sealed class UnseekableMemoryStream(byte[] bytes) : MemoryStream(bytes)
    {
        public override bool CanSeek => false;
    }

    internal static async Task UnversionedOriginalDownloadRestartsAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-unversioned-");
        try
        {
            var protector = new Protector();
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root.FullName, "config.json"),
                Path.Combine(root.FullName, "credential.dat"), protector);
            var bytes = new byte[DavFileDownloadStage.BlockBytes + 3];
            var newer = Enumerable.Repeat((byte)79, bytes.Length).ToArray();
            var direction = DavFileDirection.VideoDownload;
            var local = new DavLocalFolder(@"C:\Fixture\Choice", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture\Choice",
                new(1, 2, 3), 4);
            foreach (var provider in new[] { "nextcloud", "generic-dav" })
            {
                var server = provider == "nextcloud" ? "https://cloud.example/nested/remote.php/dav/files/fixture/" : "https://cloud.example/nested/";
                var original = new DavFileOriginal("original.mp4", new Uri(server + "Videos/original.mp4"), bytes.Length, null);
                settings.SaveConfiguration(new(true, false, "https://cloud.example/nested", "fixture") { AccountType = provider },
                    "synthetic-only", false);
                var revision = settings.ReadSnapshot().Revision;
                var store = new DavFileFolderStore(settings, Path.Combine(root.FullName, provider), protector);
                var grant = store.Save(revision, direction, null, ["Videos"], local);
                var account = settings.WithDavFileAccount(revision, value => value);
                var scope = new DavFileDownloadStageScope(account, grant.Id, direction, original.Href.AbsoluteUri, bytes.Length, null);
                var stageId = Guid.NewGuid().ToString("N");
                var requests = 0;
                using var http = new HttpClient(new Handler(request =>
                {
                    TestAssert.That(request.RequestUri!.AbsoluteUri == original.Href.AbsoluteUri && request.Method == HttpMethod.Get &&
                        request.Headers.Range is null && request.Headers.IfRange is null && request.Headers.IfMatch.Count == 0,
                        "A weak or missing validator was treated as append authority.");
                    var body = ++requests == 1 ? bytes : newer;
                    var response = new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(body) };
                    if (provider == "generic-dav") response.Headers.ETag = new("\"weak\"", isWeak: true);
                    return Task.FromResult(response);
                }));
                using var client = new NextcloudDavClient(settings, http);
                Task<DavFileDownloadResult> Read(Action<long>? progress) => client.PrepareProtectedDownloadOriginalAsync(store, revision,
                    direction, grant.Revision, original, root.FullName, stageId, protector, progress, default);
                await TestAssert.ThrowsAsync<OperationCanceledException>(() => Read(count =>
                {
                    if (count >= DavFileDownloadStage.BlockBytes) throw new OperationCanceledException("injected first disconnect");
                }), "The first unversioned download did not stop after one protected block.");
                using (var stage = new DavFileDownloadStage(root.FullName, stageId, scope, protector, () => { }))
                    TestAssert.That(stage.DurableBytes == DavFileDownloadStage.BlockBytes && stage.ReadVerifiedOriginal() is null,
                        "The interrupted unversioned original did not leave exactly one incomplete block.");
                var previousBlock = Path.Combine(root.FullName, stageId, "block-0.dpapi");
                using (var stage = new DavFileDownloadStage(root.FullName, stageId, scope, protector, () =>
                {
                    if (!File.Exists(previousBlock)) throw new OperationCanceledException("interrupted private restart");
                }))
                    TestAssert.Throws<OperationCanceledException>(stage.RestartUnversionedDownload,
                        "Reset interruption did not leave the private restart pending.");
                using (var stage = new DavFileDownloadStage(root.FullName, stageId, scope, protector, () => { }))
                {
                    TestAssert.That(requests == 1 && stage.DurableBytes == 0 && !File.Exists(previousBlock),
                        "A pending restart reported old progress or opened the server.");
                    TestAssert.Throws<InvalidOperationException>(() => stage.OpenStream().Dispose(),
                        "A pending restart allowed a new writer before committing the empty stage.");
                }
                var completed = await Read(null);
                var sha = Convert.ToHexString(SHA256.HashData(newer)).ToLowerInvariant();
                TestAssert.That(requests == 2 && completed == new DavFileDownloadResult(newer.Length, sha, null),
                    "The restarted original reused stale bytes or failed to start at byte zero.");
                using (var stage = new DavFileDownloadStage(root.FullName, stageId, scope, protector, () => { }))
                {
                    TestAssert.That(stage.ReadVerifiedOriginal() == completed, "The new exact original was not durable after EOF.");
                    stage.PlanTarget(local, completed);
                }
                await TestAssert.ThrowsAsync<InvalidOperationException>(() => Read(null), "A target plan allowed discarding its source.");
                TestAssert.That(requests == 2, "A reserved native target allowed another server request.");
            }
        }
        finally { root.Delete(true); }
    }

    internal static async Task WildcardVersionBindingAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-dav-wildcard-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root, "config.json"), Path.Combine(root, "credential.dat"), new Protector());
            settings.SaveConfiguration(new NextcloudMailboxSettings(true, false, "https://cloud.example/nc", "fixture"), "synthetic-only", false);
            var calls = new List<(string Method, string? Match, string? NoneMatch)>(); var mutationCallbacks = 0;
            using var http = new HttpClient(new Handler(request =>
            {
                string? Raw(string name) => request.Headers.NonValidated.TryGetValues(name, out var values) ? values.Single() : null;
                calls.Add((request.Method.Method, Raw("If-Match"), Raw("If-None-Match")));
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"fixture-v2\"") } });
            }));
            using var client = new NextcloudDavClient(settings, http);
            client.BeforeMutation = () => { mutationCallbacks++; return Task.CompletedTask; };
            var href = new Uri("https://cloud.example/nc/cal/item.ics");
            const string text = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n";
            var rejected = 0;
            var stars = new[] { "*", " * ", "* ", " *", "\t*\t", "   *   ", " \t * \t ", "\u00a0*\u00a0" };
            foreach (var etag in stars)
                foreach (var method in new[] { "PUT", "DELETE" })
                {
                    try
                    {
                        if (method == "PUT") await client.UpdateAsync(href, etag, "text/calendar", text, default);
                        else await client.DeleteAsync(href, etag, default);
                    }
                    catch (InvalidOperationException) { rejected++; }
                }
            TestAssert.That(rejected == stars.Length * 2 && calls.Count == 0 && mutationCallbacks == 0,
                "#443 reproduced: an observed wildcard ETag reached the actual mutation handler instead of binding a version (no HTTP).");
            foreach (var etag in new[] { "\"fixture-v1\"", "\"*\"", " \"*\" ", "W/\"fixture-v1\"", "legacy-unquoted", " \t\"fixture-v1\"\t " })
            {
                await client.UpdateAsync(href, etag, "text/calendar", text, default);
                TestAssert.That(calls[^1] == ("PUT", etag, null), "Update changed an existing non-wildcard ETag header.");
                await client.DeleteAsync(href, etag, default);
                TestAssert.That(calls[^1] == ("DELETE", etag, null), "Delete changed an existing non-wildcard ETag header.");
            }
            var source = new NextcloudDavSource("nextcloud-calendar:" + new string('d', 64), "Fixture", "calendar", new Uri("https://cloud.example/nc/cal/"));
            await client.CreateAsync(source, "synthetic-create", ".ics", "text/calendar", text, default);
            TestAssert.That(calls[^1] == ("PUT", null, "*"), "Explicit CREATE lost If-None-Match: *.");
            TestAssert.That(calls.Count == 13 && mutationCallbacks == 13, "Valid version-bound mutations or explicit CREATE were suppressed or repeated.");
        }
        finally { Directory.Delete(root, true); }
    }

    private static async Task TestBirthdayRepair(NextcloudMailboxSettingsStore settings)
    {
        var calendar = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" +
            "BEGIN:VEVENT\r\nUID:first\r\nDTSTART;VALUE=DATE:16040403\r\nRRULE:FREQ=YEARLY\r\nX-MAGNOLIE-TYPE-ID:birthday\r\nSUMMARY:First\r\nEND:VEVENT\r\n" +
            "BEGIN:VEVENT\r\nUID:second\r\nDTSTART;VALUE=DATE:16040229\r\nRRULE:FREQ=YEARLY\r\nX-MAGNOLIE-TYPE-ID:birthday\r\nSUMMARY:Second\r\nEND:VEVENT\r\n" +
            "BEGIN:VEVENT\r\nUID:other\r\nDTSTART;VALUE=DATE:20260924\r\nSUMMARY:Keep\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        var originalCalendar = calendar;
        var writes = 0; var etag = "\"v1\"";
        using var http = new HttpClient(new Handler(async request =>
        {
            if (request.Method.Method == "REPORT") return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendars/test/birthdays.ics</d:href><d:propstat><d:prop><d:getetag>" +
                System.Security.SecurityElement.Escape(etag) + "</d:getetag><c:calendar-data>" + System.Security.SecurityElement.Escape(calendar) +
                "</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
            TestAssert.That(request.Method == HttpMethod.Put && request.Headers.IfMatch.Single().Tag == etag,
                "Birthday repair lost the current ETag of a shared calendar resource.");
            calendar = await request.Content!.ReadAsStringAsync();
            writes++; etag = "\"v" + (writes + 1) + "\"";
            return new HttpResponseMessage(HttpStatusCode.NoContent) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue(etag) } };
        }));
        using var client = new NextcloudDavClient(settings, http);
        var source = new NextcloudDavSource("nextcloud-calendar:" + new string('d', 64), "Birthdays", "calendar",
            new Uri("https://cloud.example/nc/calendars/test/"), false);
        var engine = new NextcloudCalendarSync(client);
        var additive = await engine.SyncAsync(source, [], [], [], 0, true, CancellationToken.None);
        TestAssert.That(writes == 0 && additive.Jahrestage.Count == 2 && additive.Jahrestage.OfType<JsonObject>().All(item =>
            ContactFields.Text(item, "datum").StartsWith("--", StringComparison.Ordinal)), "Additive birthday import wrote to its source or leaked 1604.");
        var imported = await engine.SyncAsync(source, [], [], [], 0, false, CancellationToken.None);
        TestAssert.That(writes == 2 && !calendar.Contains("1604", StringComparison.Ordinal) && calendar.Contains("UID:other", StringComparison.Ordinal),
            "First CalDAV import did not repair both birthdays while preserving the adjacent event.");
        var again = await engine.SyncAsync(source, imported.Termine, imported.Jahrestage, imported.Tombstones, 0, false, CancellationToken.None);
        TestAssert.That(writes == 2 && again.Jahrestage.Count == 2 && again.Termine.Count == 1 && again.Conflicts == 0,
            "Repeated CalDAV birthday synchronization rewrote or duplicated corrected events.");
        calendar = originalCalendar; etag = "\"reset\""; writes = 0;
        var repairedAgain = await engine.SyncAsync(source, again.Termine, again.Jahrestage, again.Tombstones, 0, false, CancellationToken.None);
        TestAssert.That(writes == 2 && repairedAgain.Conflicts == 0 && repairedAgain.Jahrestage.Count == 2 &&
            !calendar.Contains("1604", StringComparison.Ordinal),
            "An already mapped source reintroducing 1604 was not repaired or created conflict copies.");
    }

    private static async Task<NextcloudCalendarResult> TestReadOnlyCalendar(NextcloudMailboxSettingsStore settings)
    {
        var calendar = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" +
            "BEGIN:VEVENT\r\nUID:halloween\r\nDTSTART;VALUE=DATE:20261031\r\nSUMMARY:Halloween\r\nEND:VEVENT\r\n" +
            "BEGIN:VEVENT\r\nUID:all-saints\r\nDTSTART;VALUE=DATE:20261101\r\nSUMMARY:Allerheiligen\r\nEND:VEVENT\r\n" +
            "BEGIN:VEVENT\r\nUID:feed-birthday\r\nDTSTART;VALUE=DATE:16040403\r\nRRULE:FREQ=YEARLY\r\nX-MAGNOLIE-TYPE-ID:birthday\r\nSUMMARY:Read-only birthday\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        var etag = "\"r1\""; var reads = 0;
        using var http = new HttpClient(new Handler(request =>
        {
            TestAssert.That(request.Method.Method == "REPORT", "Read-only calendar attempted a provider mutation or repair.");
            reads++;
            return Task.FromResult(Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendars/test/holidays.ics</d:href><d:propstat><d:prop><d:getetag>" +
                System.Security.SecurityElement.Escape(etag) + "</d:getetag><c:calendar-data>" + System.Security.SecurityElement.Escape(calendar) +
                "</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
        }));
        using var client = new NextcloudDavClient(settings, http);
        var source = new NextcloudDavSource("thunderbird-calendar:profile:holidays", "Holidays", "calendar",
            new Uri("https://cloud.example/nc/calendars/test/"), false, ReadOnly: true);
        TestAssert.That(NextcloudDavSelection.DefaultTaskCalendar([source]) == "", "Read-only feed became a default task target.");
        var engine = new NextcloudCalendarSync(client);
        var first = await engine.SyncAsync(source, [], [], [], 0, false, default);
        TestAssert.That(first.Termine.Count == 2 && first.Jahrestage.Count == 1 && first.Exported == 0 && first.Imported == 3,
            "Read-only holidays/birthday were omitted or exported on first import.");
        var personal = new JsonObject { ["id"] = "personal", ["uid"] = "personal", ["titel"] = "Keep local", ["datum"] = "2026-11-02", ["sync"] = false };
        var terms = first.Termine.DeepClone().AsArray(); terms.Add(personal.DeepClone());
        var repeated = await engine.SyncAsync(source, terms, first.Jahrestage, first.Tombstones, 1, false, default);
        TestAssert.That(repeated.Termine.Count == 3 && repeated.Imported == 0 && repeated.Exported == 0 && repeated.Conflicts == 0,
            "Repeated read-only import duplicated a feed event or uploaded a personal item.");
        calendar = calendar.Replace("SUMMARY:Halloween", "SUMMARY:Halloween updated", StringComparison.Ordinal); etag = "\"r2\"";
        var changed = await engine.SyncAsync(source, repeated.Termine, repeated.Jahrestage, repeated.Tombstones, 2, false, default);
        TestAssert.That(changed.Termine.OfType<JsonObject>().Single(value => ContactFields.Text(value, "uid") == "halloween")["titel"]!.GetValue<string>() == "Halloween updated" && changed.Conflicts == 0,
            "Read-only provider change was hidden by the local import timestamp.");
        var localEdit = changed.Termine.DeepClone().AsArray();
        localEdit.OfType<JsonObject>().Single(value => ContactFields.Text(value, "uid") == "all-saints")["titel"] = "Deliberate local wording";
        var preserved = await engine.SyncAsync(source, localEdit, changed.Jahrestage, changed.Tombstones, 3, false, default);
        TestAssert.That(preserved.Conflicts == 1 && preserved.Termine.OfType<JsonObject>().Count(value => ContactFields.Text(value, "titel") == "Deliberate local wording") == 1 &&
            preserved.Termine.OfType<JsonObject>().Single(value => ContactFields.Text(value, "uid") == "all-saints")["titel"]!.GetValue<string>() == "Allerheiligen",
            "Read-only import discarded a deliberate local edit or lost the actual feed event.");
        var shadow = preserved.Termine.OfType<JsonObject>().Single(value => ContactFields.Text(value, "titel") == "Deliberate local wording");
        TestAssert.That(shadow["sync"]!.GetValue<bool>() == false && ContactFields.Source(shadow, source.Uid) is null &&
            ContactFields.Text(shadow, "syncKalenderUid") == source.Uid, "A read-only local edit was rebound to another account/default calendar.");
        var again = await engine.SyncAsync(source, preserved.Termine, preserved.Jahrestage, preserved.Tombstones, 4, false, default);
        TestAssert.That(again.Conflicts == 0 && again.Termine.Count == preserved.Termine.Count, "A retained local-only shadow duplicated on replay.");
        var hidden = again.Termine.OfType<JsonObject>().Single(value => ContactFields.Text(value, "uid") == "halloween").DeepClone().AsObject();
        var visible = new JsonArray(again.Termine.OfType<JsonObject>().Where(value => ContactFields.Text(value, "uid") != "halloween").Select(value => (JsonNode)value.DeepClone()).ToArray());
        var hideResult = await engine.SyncAsync(source, visible, again.Jahrestage, new JsonArray(hidden), 5, false, default);
        TestAssert.That(hideResult.Tombstones.Count == 1 && hideResult.Termine.OfType<JsonObject>().All(value => ContactFields.Text(value, "uid") != "halloween"),
            "A local hide wrote to the read-only provider or immediately resurrected its event.");
        calendar = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n"; etag = "\"r3\"";
        var removed = await engine.SyncAsync(source, hideResult.Termine, hideResult.Jahrestage, hideResult.Tombstones, 6, false, default);
        TestAssert.That(removed.Termine.Count == 2 && removed.Jahrestage.Count == 0 && removed.Exported == 0 && removed.Tombstones.Count == 1 &&
            removed.Termine.OfType<JsonObject>().Any(value => ContactFields.Text(value, "titel") == "Deliberate local wording") && reads == 7,
            "Read-only remote removal discarded personal/local edits or attempted writeback.");
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => client.CreateAsync(source, "new", ".ics", "text/calendar", calendar, default),
            "Read-only source accepted a direct native create.");
        return first;
    }

    internal static async Task<int> ReadOnlyCalendarFixtureAsync(string output)
    {
        output = Path.GetFullPath(output);
        if (Path.GetFileName(output) != "calendar291-native-fixture.json" || File.Exists(output))
            throw new InvalidOperationException("A new explicit readonly-calendar fixture output is required.");
        var root = Path.Combine(Path.GetTempPath(), "magnolie-readonly-calendar-fixture-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root, "settings.json"), Path.Combine(root, "password.dpapi"), new Protector());
            settings.Save(new NextcloudMailboxSettings(true, "https://cloud.example/nc", "a user"));
            settings.SetApplicationPassword("synthetic-fixture-only");
            var result = await TestReadOnlyCalendar(settings);
            var proof = new JsonObject { ["ok"] = true, ["scope"] = "Synthetic readonly CalDAV provider; actual native sync engine, not personal account data",
                ["termine"] = result.Termine.DeepClone(), ["jahrestage"] = result.Jahrestage.DeepClone(),
                ["sourceReadOnly"] = true, ["providerWrites"] = 0, ["validatedReports"] = 7 };
            File.WriteAllText(output, proof.ToJsonString());
            Console.WriteLine("Readonly calendar fixture: native engine import/replay/update/local-edit/hide/removal passed; 7 REPORTs, no provider writes.");
            return 0;
        }
        finally { Directory.Delete(root, true); }
    }

    internal static async Task RunAsync()
    {
        await CalendarAccentSyncTests.RunAsync();
        foreach (var (fields, display, first, last) in new[] {
            ("N:Mustermann;Erika;;;", "Erika Mustermann", "Erika", "Mustermann"),
            ("N:Van Dame;;;;", "Van Dame", "", "Van Dame"),
            ("N:;Anna Maria;;;", "Anna Maria", "Anna Maria", ""),
            ("N:Van Dame;;;;\r\nFN:", "", "", "Van Dame"),
            ("N:;;;;\r\nTEL;TYPE=CELL:+493012345678", "+493012345678", "", "") })
        {
            var parsed = ExchangeCodec.ParseVCard("BEGIN:VCARD\r\nVERSION:3.0\r\nUID:sparse\r\n" + fields + "\r\nEND:VCARD\r\n");
            TestAssert.That(parsed.Kontakte.Count == 1, "Sparse contact was discarded.");
            using var document = JsonDocument.Parse(parsed.Kontakte.ToJsonString());
            var card = ExchangeCodec.WriteVCard(document.RootElement);
            TestAssert.That(card.Count == 1 && card.Text.Contains("\r\nFN:" + display + "\r\n", StringComparison.Ordinal),
                "Missing FN was not formatted, or an explicitly empty FN was overwritten.");
            TestAssert.That(parsed.Kontakte[0]!["anzeigename"]!.ToString() == "", "Export mutated the stored display name.");
            foreach (var result in new[] { ExchangeCodec.ParseVCard(card.Text),
                ExchangeCodec.ParseLdif(ExchangeCodec.WriteLdif(document.RootElement).Text) })
                TestAssert.That(result.Kontakte.Count == 1 && result.Kontakte[0]!["uid"]!.ToString() == "sparse" &&
                    result.Kontakte[0]!["vorname"]!.ToString() == first && result.Kontakte[0]!["nachname"]!.ToString() == last,
                    "Sparse contact roundtrip invented name components or lost its identity.");
        }
        var calendar = "nextcloud-calendar:" + new string('a', 64);
        var addressBook = "nextcloud-addressbook:" + new string('b', 64);
        TestAssert.That(NextcloudDavSelection.IsSupported("", [calendar]),
            "Reiner Nextcloud-Kalendersync mit leerer Adressbuch-UID wird abgewiesen.");
        TestAssert.That(NextcloudDavSelection.IsSupported(addressBook, []),
            "Reiner Nextcloud-Kontaktsync wird abgewiesen.");
        TestAssert.That(NextcloudDavSelection.IsSupported(addressBook, [calendar]),
            "Kombinierter Nextcloud-Kalender-/Kontaktsync wird abgewiesen.");
        var partition = NextcloudDavSelection.SplitCalendarItems(new JsonArray
        {
            new JsonObject { ["id"] = "local" },
            new JsonObject { ["id"] = "work", ["syncKalenderUid"] = calendar },
            new JsonObject { ["id"] = "private", ["syncKalenderUid"] = "other" }
        }, calendar, true);
        TestAssert.That(partition.Selected.Count == 2 && partition.Remaining.Count == 1 &&
            partition.Selected.OfType<JsonObject>().All(item =>
                item["syncKalenderUid"]?.GetValue<string>() == calendar) &&
            partition.Remaining[0]?["id"]?.GetValue<string>() == "private",
            "Kalenderpartition vermischt Einträge verschiedener CalDAV-Kalender.");
        var secondCalendar = "nextcloud-calendar:" + new string('c', 64);
        var mixedCalendars = new[] {
            new NextcloudDavSource(calendar, "Events only", "calendar", new Uri("https://example.org/events/"), false),
            new NextcloudDavSource(secondCalendar, "Tasks", "calendar", new Uri("https://example.org/tasks/"), true)
        };
        var taskDefault = NextcloudDavSelection.DefaultTaskCalendar(mixedCalendars);
        TestAssert.That(taskDefault == secondCalendar, "An event-only calendar became the default task destination.");
        var localTasks = new JsonArray(new JsonObject { ["id"] = "unbound" },
            new JsonObject { ["id"] = "bound", ["syncKalenderUid"] = calendar });
        var originalTasks = localTasks.ToJsonString();
        var unsupportedTasks = NextcloudDavSelection.SplitCalendarItems(localTasks, calendar, calendar == taskDefault);
        TestAssert.That(unsupportedTasks.Selected.Count == 1 && unsupportedTasks.Selected[0]!["id"]!.GetValue<string>() == "bound" &&
            unsupportedTasks.Remaining[0]!["syncKalenderUid"] is null, "Unbound task was claimed by an unsupported source.");
        var supportedTasks = NextcloudDavSelection.SplitCalendarItems(unsupportedTasks.Remaining, secondCalendar, secondCalendar == taskDefault);
        TestAssert.That(supportedTasks.Selected.Count == 1 && supportedTasks.Selected[0]!["syncKalenderUid"]!.GetValue<string>() == secondCalendar &&
            localTasks.ToJsonString() == originalTasks, "Task selection lost source ownership or mutated the input.");
        TestAssert.That(NextcloudDavSelection.DefaultTaskCalendar([mixedCalendars[0]]) == "" &&
            NextcloudDavSelection.DefaultTaskCalendar([]) == "", "Missing VTODO support invented a task destination.");
        var unboundDeletion = new JsonArray(new JsonObject { ["uid"] = "deleted" });
        var unsupportedDeletes = NextcloudDavSelection.SplitCalendarTombstones(unboundDeletion, calendar, calendar == taskDefault);
        var supportedDeletes = NextcloudDavSelection.SplitCalendarTombstones(unsupportedDeletes.Remaining, secondCalendar, secondCalendar == taskDefault);
        TestAssert.That(unsupportedDeletes.Selected.Count == 0 && supportedDeletes.Selected.Count == 1,
            "Task deletions used the appointment default instead of the supported task source.");
        var tombstonePartition = NextcloudDavSelection.SplitCalendarTombstones(new JsonArray(new JsonObject
        {
            ["syncKalenderUid"] = calendar,
            ["syncQuellen"] = new JsonObject { [calendar] = new JsonObject(), [secondCalendar] = new JsonObject() }
        }), secondCalendar, false);
        TestAssert.That(tombstonePartition.Selected.Count == 1 && tombstonePartition.Remaining.Count == 0 &&
            tombstonePartition.Selected[0]?["syncKalenderUid"]?.GetValue<string>() == secondCalendar,
            "Kalenderpartition übersprang eine sekundäre CalDAV-Löschzuordnung.");
        var root = Path.Combine(Path.GetTempPath(), "magnolie-dav-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root, "settings.json"), Path.Combine(root, "password.dpapi"), new Protector());
            settings.Save(new NextcloudMailboxSettings(true, "https://cloud.example/nc", "a user")); settings.SetApplicationPassword("app-secret");
            var requests = new List<Request>();
            using var http = new HttpClient(new Handler(async request =>
            {
                requests.Add(new Request(request.Method.Method, request.RequestUri!.AbsoluteUri,
                    request.Headers.Authorization?.ToString() ?? "", request.Headers.TryGetValues("Depth", out var depth) ? depth.Single() : "",
                    request.Headers.TryGetValues("If-Match", out var match) ? match.Single() : "", request.Content is null ? "" : await request.Content.ReadAsStringAsync()));
                var path = request.RequestUri.AbsolutePath;
                if (path.EndsWith("/.well-known/caldav", StringComparison.Ordinal)) return Xml("<d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>/nc/.well-known/caldav</d:href><d:propstat><d:prop><d:current-user-principal><d:href>/nc/principals/users/a%20user/</d:href></d:current-user-principal></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
                if (path.EndsWith("/.well-known/carddav", StringComparison.Ordinal)) return Xml("<d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>/nc/.well-known/carddav</d:href><d:propstat><d:prop><d:current-user-principal><d:href>/nc/principals/users/a%20user/</d:href></d:current-user-principal></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
                if (path.EndsWith("/principals/users/a%20user/", StringComparison.Ordinal)) return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\" xmlns:card=\"urn:ietf:params:xml:ns:carddav\"><d:response><d:href>/nc/principals/users/a%20user/</d:href><d:propstat><d:prop><c:calendar-home-set><d:href>/nc/calendars/a%20user/</d:href></c:calendar-home-set><card:addressbook-home-set><d:href>/nc/addressbooks/a%20user/</d:href></card:addressbook-home-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
                if (request.Method.Method == "PROPFIND" && path.EndsWith("/calendars/a%20user/", StringComparison.Ordinal)) return Xml(Collections("calendar", "urn:ietf:params:xml:ns:caldav", "/nc/calendars/a%20user/work/", "Arbeit"));
                if (request.Method.Method == "PROPFIND" && path.EndsWith("/addressbooks/a%20user/", StringComparison.Ordinal)) return Xml(Collections("addressbook", "urn:ietf:params:xml:ns:carddav", "/nc/addressbooks/a%20user/contacts/", "Kontakte"));
                if (request.Method.Method == "REPORT" && path.EndsWith("/work/", StringComparison.Ordinal)) return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendars/a%20user/work/series.ics</d:href><d:propstat><d:prop><d:getetag>&quot;c1&quot;</d:getetag><c:calendar-data>BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:series\r\nDTSTART;VALUE=DATE:20260817\r\nSUMMARY:Serie\r\nRRULE:FREQ=MONTHLY;BYDAY=-1MO\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
                if (request.Method.Method == "REPORT" && path.EndsWith("/contacts/", StringComparison.Ordinal)) return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:card=\"urn:ietf:params:xml:ns:carddav\"><d:response><d:href>/nc/addressbooks/a%20user/contacts/a.vcf</d:href><d:propstat><d:prop><d:getetag>&quot;v1&quot;</d:getetag><card:address-data>BEGIN:VCARD\r\nVERSION:3.0\r\nUID:u1\r\nN:Probe;Änne;;;\r\nFN:Änne Probe\r\nTEL;TYPE=CELL:+49123\r\nEMAIL:a@example.test\r\nEND:VCARD\r\n</card:address-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
                return new HttpResponseMessage(HttpStatusCode.Created) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"v2\"") } };
            }));
            using var client = new NextcloudDavClient(settings, http);
            var sources = await client.ListSourcesAsync(CancellationToken.None);
            TestAssert.That(sources.Calendars.Count == 1 && sources.AddressBooks.Count == 1 && sources.Calendars[0].Uid.StartsWith("nextcloud-calendar:", StringComparison.Ordinal) && sources.AddressBooks[0].Uid.StartsWith("nextcloud-addressbook:", StringComparison.Ordinal), "DAV-Discovery lieferte keine stabilen Quellen-IDs.");
            var contacts = await new NextcloudCardDavRemote(client, sources.AddressBooks[0]).ReadAsync(CancellationToken.None);
            var contactQuery = System.Xml.Linq.XDocument.Parse(requests.Last(request => request.Method == "REPORT").Body);
            var contactFilters = contactQuery.Root!.Elements(System.Xml.Linq.XName.Get("filter", "urn:ietf:params:xml:ns:carddav")).ToArray();
            TestAssert.That(contactFilters.Length == 1 && !contactFilters[0].Elements().Any(),
                "CardDAV must request the complete address book, including cards without FN.");
            var calendarObjects = await client.ReadCalendarAsync(sources.Calendars[0], CancellationToken.None);
            TestAssert.That(contacts.Count == 1 && contacts[0].ETag == "\"v1\"" && contacts[0].Data["mobil"]?.GetValue<string>() == "+49123", "CardDAV REPORT verlor ETag oder Mehrfachwerte.");
            TestAssert.That(calendarObjects.Count == 1 && calendarObjects[0].ETag == "\"c1\"" && calendarObjects[0].Text.Contains("BYDAY=-1MO", StringComparison.Ordinal), "CalDAV REPORT verlor ETag oder ordinale Monatsregel.");
            var outgoingContact = contacts[0].Data.DeepClone().AsObject(); outgoingContact["uid"] = "local-cross-provider-id";
            var changed = await new NextcloudCardDavRemote(client, sources.AddressBooks[0]).UpdateAsync(contacts[0], "local-cross-provider-id", outgoingContact, CancellationToken.None);
            TestAssert.That(requests.Last().Body.Contains("UID:u1\r\n", StringComparison.Ordinal) &&
                !requests.Last().Body.Contains("local-cross-provider-id", StringComparison.Ordinal) &&
                ContactFields.Text(changed.Data, "uid") == "local-cross-provider-id",
                "CardDAV source matching replaced the provider UID or the local contact identity.");
            TestAssert.That(changed.ETag == "\"v2\"" && requests.Last().IfMatch == "\"v1\"" && requests.All(value => value.Authorization == Basic("a user", "app-secret")) && requests.All(value => !value.Uri.Contains("app-secret", StringComparison.Ordinal)), "CardDAV-Update verlor If-Match oder sichere Basic Auth.");
            TestAssert.That(requests.Where(value => value.Method == "PROPFIND").Any(value => value.Depth == "1") && requests.Any(value => value.Method == "REPORT" && value.Depth == "1"), "DAV-Quellenliste/REPORT verwendete keine begrenzte Tiefe.");
            var unprotected = contacts[0] with { ETag = "" };
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => new NextcloudCardDavRemote(client, sources.AddressBooks[0]).UpdateAsync(
                unprotected, "u1", unprotected.Data, CancellationToken.None), "CardDAV-Update ohne ETag wurde ungeschützt gesendet.");
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => new NextcloudCardDavRemote(client, sources.AddressBooks[0]).DeleteAsync(
                unprotected, "u1", CancellationToken.None), "CardDAV-Löschung ohne ETag wurde ungeschützt gesendet.");

            await TestHostileServers(settings);
            await TestBirthdayRepair(settings);
            await TestReadOnlyCalendar(settings);
            await TestGenericBaikalDiscovery(root);
            await TestGenericConfiguredBaseDiscovery(root);
            await TestSingleServiceDiscovery(root);
            await TestContactUpdateCapabilities(settings);
            await TestMissingUpdateEtags(settings);
            await TestSafeFirstRunsAndConflictIdentity(settings);
            await TestPersistedConflicts(settings, root);
            await TestLostCreateResponse(settings, root);
            await TestTaskTwoRunSafety(settings);
            await TestCrossResourceTaskHierarchy(settings);
            await TestNextcloudAnniversaries(settings, root);
            TestRoundtrips();
            TestDispatcherTaskStateAndBudget();
            await TestProgressingRequestBudgets(settings);
            TestSyncJournal(root);
        }
        finally { try { Directory.Delete(root, true); } catch (Exception) { } }
    }

    private static async Task TestContactUpdateCapabilities(NextcloudMailboxSettingsStore settings)
    {
        foreach (var (grant, expected) in new (string? Grant, bool? Expected)[] {
            (null, null), ("", false), ("<d:privilege><d:read/></d:privilege>", false),
            ("<d:privilege><d:write-properties/></d:privilege>", false), ("<d:privilege><d:bind/></d:privilege>", false),
            ("<d:privilege><d:write-content/></d:privilege>", true), ("<d:privilege><d:write/></d:privilege>", true),
            ("<d:privilege><d:all/></d:privilege>", true),
            ("<d:privilege><x:write xmlns:x=\"urn:foreign\"/></d:privilege>", false),
            ("<d:other><d:privilege><d:write/></d:privilege></d:other>", false) })
        {
            var current = grant; var discoveries = 0;
            using var http = new HttpClient(new Handler(async request => {
                TestAssert.That(request.Method.Method == "PROPFIND", "Contact capability discovery attempted a provider mutation");
                var body = await request.Content!.ReadAsStringAsync();
                if (!request.Headers.TryGetValues("Depth", out var depth) || depth.Single() != "1")
                    return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:carddav\"><d:response><d:href>/nc/</d:href><d:propstat><d:prop><c:addressbook-home-set><d:href>/nc/books/</d:href></c:addressbook-home-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>");
                discoveries++;
                TestAssert.That(body.Contains("current-user-privilege-set", StringComparison.Ordinal), "Actual current-user privileges were not requested");
                var response = Collections("addressbook", "urn:ietf:params:xml:ns:carddav", "/nc/books/original/", "Original");
                if (current is not null) response = response.Replace("</d:prop>", "<d:current-user-privilege-set>" + current + "</d:current-user-privilege-set></d:prop>", StringComparison.Ordinal);
                return Xml(response);
            }));
            using var client = new NextcloudDavClient(settings, http);
            var first = (await client.ListSourcesAsync(default, calendars: false)).AddressBooks.Single();
            TestAssert.That(first.CanUpdate == expected, "Connected source fabricated contact update permission or discarded actual current-user grant");
            current = null;
            var again = (await client.ListSourcesAsync(default, calendars: false)).AddressBooks.Single();
            TestAssert.That(again.CanUpdate is null && first.Uid == again.Uid && discoveries == 2,
                "Removed/unknown DAV update privilege reused an old write capability or changed source identity");
        }
    }

    private static async Task TestMissingUpdateEtags(NextcloudMailboxSettingsStore settings)
    {
        var calls = 0;
        using var http = new HttpClient(new Handler(_ =>
        {
            calls++; return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent));
        }));
        using var client = new NextcloudDavClient(settings, http);
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => client.UpdateAsync(
            new Uri("https://cloud.example/nc/calendar/a.ics"), " ", "text/calendar",
            "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", CancellationToken.None),
            "CalDAV-Update ohne ETag erreichte das Netzwerk.");
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => client.UpdateAsync(
            new Uri("https://cloud.example/nc/tasks/a.ics"), "", "text/calendar",
            "BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nUID:a\r\nEND:VTODO\r\nEND:VCALENDAR\r\n", CancellationToken.None),
            "Aufgaben-Update ohne ETag erreichte das Netzwerk.");
        TestAssert.That(calls == 0, "Ein DAV-Update ohne ETag wurde vor der Validierung gesendet.");
    }

    private static async Task TestPersistedConflicts(NextcloudMailboxSettingsStore settings, string root)
    {
        foreach (var task in new[] { false, true })
        {
            using var handler = new MemoryDavHandler(); using var http = new HttpClient(handler);
            var source = new NextcloudDavSource("nextcloud-calendar:conflict", "conflict", "calendar", new Uri("https://cloud.example/nc/conflict/"));
            var originalHref = source.Href.AbsoluteUri + "original.ics";
            string Ics(string title) => "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:" + (task ? "VTODO" : "VEVENT") +
                "\r\nUID:original\r\nDTSTART;VALUE=DATE:20260907\r\nSUMMARY:" + title + "\r\nEND:" + (task ? "VTODO" : "VEVENT") + "\r\nEND:VCALENDAR\r\n";
            handler.Seed(originalHref, Ics("BASE"));
            var cursor = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            JsonArray values;
            using (var client = new NextcloudDavClient(settings, http))
            {
                values = task ? (await new NextcloudTaskSync(client).SyncAsync(source, [], [], 0, true, default)).Tasks
                    : (await new NextcloudCalendarSync(client).SyncAsync(source, [], [], [], 0, true, default)).Termine;
                values[0]!["titel"] = "LOCAL"; values[0]!["geaendert"] = cursor + 1;
                handler.Seed(originalHref, Ics("REMOTE"));
                values = task ? (await new NextcloudTaskSync(client).SyncAsync(source, values, [], cursor, false, default)).Tasks
                    : (await new NextcloudCalendarSync(client).SyncAsync(source, values, [], [], cursor, false, default)).Termine;
            }
            TestAssert.That(values.Count == 2 && values.OfType<JsonObject>().Single(item => ContactFields.Text(item, "titel") == "LOCAL")["sync"]?.GetValue<bool>() == false,
                "The LOCAL conflict copy was not detached from the remote object.");
            var file = Path.Combine(root, task ? "task-conflict.json" : "event-conflict.json");
            for (var followup = 0; followup < 2; followup++)
            {
                new AtomicStore().WriteRecoverableJson(file, new JsonObject { ["items"] = values.DeepClone(), ["cursor"] = cursor + 1000 + followup }.ToJsonString());
                var persisted = JsonNode.Parse(new AtomicStore().ReadRecoverableJson(file)!)!.AsObject();
                using var restarted = new NextcloudDavClient(settings, http);
                values = task ? (await new NextcloudTaskSync(restarted).SyncAsync(source, persisted["items"]!.AsArray(), [], persisted["cursor"]!.GetValue<long>(), false, default)).Tasks
                    : (await new NextcloudCalendarSync(restarted).SyncAsync(source, persisted["items"]!.AsArray(), [], [], persisted["cursor"]!.GetValue<long>(), false, default)).Termine;
                var items = values.OfType<JsonObject>().ToArray();
                TestAssert.That(items.Length == 2 && items.Select(item => ContactFields.Text(item, "titel")).Order().SequenceEqual(new[] { "LOCAL", "REMOTE" }) &&
                    items.Select(item => ContactFields.Text(item, "uid")).Distinct().Count() == 2 &&
                    items.Select(item => ContactFields.Source(item, source.Uid)?["id"]?.GetValue<string>()).Distinct().Count() == 2 &&
                    ContactFields.Text(items.Single(item => ContactFields.Text(item, "uid") == "original"), "titel") == "REMOTE",
                    "A persisted conflict lost LOCAL content or shared its remote mapping on a follow-up sync.");
                TestAssert.That(items.All(item =>
                {
                    var mapping = ContactFields.Source(item, source.Uid)!;
                    return handler.Resources[mapping["id"]!.GetValue<string>().Split('#')[0]].ETag == mapping["etag"]!.GetValue<string>();
                }), "Conflict follow-up stored a stale ETag for a preserved version.");
            }
            TestAssert.That(handler.Puts == 1, "Conflict follow-up repeatedly uploaded unchanged copies.");
        }
    }

    private static async Task TestLostCreateResponse(NextcloudMailboxSettingsStore settings, string root)
    {
        foreach (var task in new[] { false, true })
        {
            using var handler = new MemoryDavHandler { LoseNextPutResponse = true }; using var http = new HttpClient(handler);
            var source = new NextcloudDavSource("nextcloud-calendar:resume", "resume", "calendar", new Uri("https://cloud.example/nc/resume/"));
            var path = Path.Combine(root, task ? "task-resume" : "event-resume"); var id = new string('e', 64);
            var journal = new NextcloudSyncJournal(path, new Protector());
            var values = new JsonArray(new JsonObject { ["id"] = "local", ["uid"] = "new", ["titel"] = "LOCAL", ["datum"] = "2026-09-07", ["geaendert"] = 20L });
            async Task<JsonArray> Sync(NextcloudDavClient client) => task
                ? (await new NextcloudTaskSync(client).SyncAsync(source, values, [], 10, false, default)).Tasks
                : (await new NextcloudCalendarSync(client).SyncAsync(source, values, [], [], 10, false, default)).Termine;
            using (var client = new NextcloudDavClient(settings, http, journal, id))
                await TestAssert.ThrowsAsync<HttpRequestException>(async () => { _ = await Sync(client); }, "Lost successful create response was not simulated.");
            var original = handler.Resources.Single().Value.Text;
            TestAssert.That(File.Exists(path + ".creates") && !File.ReadAllText(path + ".creates").Contains("LOCAL", StringComparison.Ordinal), "Create payload was not protected before sending.");
            await Task.Delay(1100);
            using var current = JsonDocument.Parse(values.ToJsonString());
            TestAssert.That(ExchangeCodec.WriteIcs(task ? "ics-aufgaben" : "ics-termine", current.RootElement).Text != original,
                "The retry test did not cross a real DTSTAMP change.");
            using (var restarted = new NextcloudDavClient(settings, http, new NextcloudSyncJournal(path, new Protector()), id))
                TestAssert.That((await Sync(restarted)).Count == 1, "Recovered create was duplicated locally.");
            TestAssert.That(handler.LastPut == original && handler.Resources.Count == 1 && handler.Gets == 1,
                "Response-loss recovery did not replay the exact durable payload with conditional verification.");
            var href = handler.Resources.Single().Key;
            var putsBeforeChangedDraft = handler.Puts;
            values[0]!["titel"] = "NEW LOCAL EDIT";
            using (var restarted = new NextcloudDavClient(settings, http, new NextcloudSyncJournal(path, new Protector()), id))
                await TestAssert.ThrowsAsync<InvalidOperationException>(async () => { _ = await Sync(restarted); }, "An obsolete pending payload was acknowledged as a changed local draft.");
            TestAssert.That(handler.Puts == putsBeforeChangedDraft, "Changed local content reused a stale transaction payload.");
            values[0]!["titel"] = "LOCAL";
            handler.Seed(href, original.Replace("SUMMARY:LOCAL", "SUMMARY:FOREIGN", StringComparison.Ordinal));
            using (var restarted = new NextcloudDavClient(settings, http, new NextcloudSyncJournal(path, new Protector()), id))
                await TestAssert.ThrowsAsync<InvalidOperationException>(async () => { _ = await Sync(restarted); }, "A foreign edit was accepted as a recovered 412.");
            TestAssert.That(handler.Resources[href].Text.Contains("SUMMARY:FOREIGN", StringComparison.Ordinal), "Recovery overwrote a foreign edit.");
            journal.Save(id, "calendar:" + source.Uid, new JsonObject()); journal.Commit(id);
            TestAssert.That(!File.Exists(path + ".creates"), "Committed creates retained stale replay payloads.");
        }
    }

    private sealed class MemoryDavHandler : HttpMessageHandler
    {
        internal readonly Dictionary<string, (string ETag, string Text)> Resources = new(StringComparer.Ordinal);
        internal bool LoseNextPutResponse;
        internal int Puts, Gets;
        internal string LastPut = "";
        private int revision;
        internal void Seed(string href, string text) => Resources[href] = ($"\"v{++revision}\"", text);
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            var href = request.RequestUri!.AbsoluteUri;
            if (request.Method.Method == "REPORT")
                return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\">" + string.Concat(Resources.Select(item =>
                    $"<d:response><d:href>{System.Security.SecurityElement.Escape(item.Key)}</d:href><d:propstat><d:prop><d:getetag>{System.Security.SecurityElement.Escape(item.Value.ETag)}</d:getetag><c:calendar-data>{System.Security.SecurityElement.Escape(item.Value.Text)}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>")) + "</d:multistatus>");
            if (request.Method == HttpMethod.Get)
            {
                Gets++;
                return Resources.TryGetValue(href, out var item) ? new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(item.Text), Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue(item.ETag) } } : new HttpResponseMessage(HttpStatusCode.NotFound);
            }
            if (request.Method == HttpMethod.Put)
            {
                Puts++; LastPut = await request.Content!.ReadAsStringAsync(cancellationToken);
                if (Resources.TryGetValue(href, out var old) && (request.Headers.Contains("If-None-Match") ||
                    !request.Headers.TryGetValues("If-Match", out var matches) || matches.Single() != old.ETag)) return new HttpResponseMessage(HttpStatusCode.PreconditionFailed);
                Seed(href, LastPut);
                if (LoseNextPutResponse) { LoseNextPutResponse = false; throw new HttpRequestException("synthetic lost PUT response"); }
                return new HttpResponseMessage(HttpStatusCode.Created) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue(Resources[href].ETag) } };
            }
            throw new InvalidOperationException("Unexpected method: " + request.Method);
        }
    }

    private static async Task TestSafeFirstRunsAndConflictIdentity(NextcloudMailboxSettingsStore settings)
    {
        const string remoteIcs = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:same\r\nDTSTART;VALUE=DATE:20260817\r\nLAST-MODIFIED:20260817T100000Z\r\nSUMMARY:Remote\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        var writes = 0;
        using var http = new HttpClient(new Handler(request =>
        {
            if (request.Method == HttpMethod.Put || request.Method == HttpMethod.Delete) writes++;
            return Task.FromResult(Xml($"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendar/remote.ics</d:href><d:propstat><d:prop><d:getetag>&quot;new&quot;</d:getetag><c:calendar-data>{remoteIcs}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
        }));
        using var client = new NextcloudDavClient(settings, http);
        var source = new NextcloudDavSource("nextcloud-calendar:first", "first", "calendar",
            new Uri("https://cloud.example/nc/calendar/"));
        var first = await new NextcloudCalendarSync(client).SyncAsync(source,
            new JsonArray(new JsonObject { ["id"] = "local", ["uid"] = "same", ["titel"] = "Local", ["geaendert"] = 1L }),
            new JsonArray(), new JsonArray(), 0, true, CancellationToken.None);
        TestAssert.That(writes == 0 && first.Exported == 0 && first.Termine.Count == 1 &&
            ContactFields.Source(first.Termine[0]!.AsObject(), source.Uid) is not null,
            "Erster CalDAV-Lauf schrieb remote oder duplizierte eine UID-Kollision.");

        var contactRemote = new CountingContactRemote(new RemoteContact("remote-card", "\"v1\"", 10,
            new JsonObject { ["uid"] = "same-card", ["vorname"] = "Remote", ["geaendert"] = 10L }, true));
        var contactFirst = await new ContactSyncEngine().SyncAsync("nextcloud-addressbook:first",
            new JsonArray(new JsonObject { ["uid"] = "same-card", ["vorname"] = "Local", ["geaendert"] = 1L }),
            new JsonArray(), 0, contactRemote, CancellationToken.None, true);
        TestAssert.That(contactRemote.Writes == 0 && contactFirst.Contacts.Count == 1 &&
            ContactFields.Source(contactFirst.Contacts[0]!.AsObject(), "nextcloud-addressbook:first") is not null,
            "Erster CardDAV-Lauf schrieb remote oder duplizierte eine UID-Kollision.");

        var remoteKey = "https://cloud.example/nc/calendar/remote.ics#" +
            Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes("same"))).ToLowerInvariant();
        var local = new JsonObject { ["id"] = "local-conflict", ["uid"] = "same", ["titel"] = "Local changed",
            ["geaendert"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(), ["sync"] = true,
            ["syncQuellen"] = new JsonObject { [source.Uid] = new JsonObject { ["id"] = remoteKey, ["etag"] = "\"old\"" } } };
        var conflict = await new NextcloudCalendarSync(client).SyncAsync(source,
            new JsonArray(local), new JsonArray(), new JsonArray(), 1, false, CancellationToken.None);
        var conflictItems = conflict.Termine.OfType<JsonObject>().ToArray();
        TestAssert.That(conflict.Conflicts == 1 && conflictItems.Select(item => ContactFields.Text(item, "uid")).Distinct().Count() == 2 &&
            conflictItems.Count(item => ContactFields.Source(item, source.Uid) is not null) == 1 &&
            conflictItems.Single(item => ContactFields.Source(item, source.Uid) is null)["sync"]?.GetValue<bool>() == false && writes == 0,
            "CalDAV-Konfliktkopie teilte UID oder Remote-Quellenidentität mit dem Original.");

        var failing = new CountingContactRemote(new RemoteContact("remote-fail", "\"v1\"", 1,
            new JsonObject { ["uid"] = "fail", ["geaendert"] = 1L }, true)) { FailWrites = true };
        var failed = await new ContactSyncEngine().SyncAsync("nextcloud-addressbook:failed",
            new JsonArray(new JsonObject { ["uid"] = "fail", ["geaendert"] = 20L, ["vorname"] = "Local edit",
                ["syncQuellen"] = new JsonObject { ["nextcloud-addressbook:failed"] = new JsonObject
                    { ["id"] = "remote-fail", ["etag"] = "\"v1\"" } } }),
            new JsonArray(), 10, failing);
        TestAssert.That(failed.Counts.Errors == 1, "CardDAV-Schreibfehler wurde als Erfolg gezählt.");
        var dispatcher = File.ReadAllText("BridgeDispatcher.Sync.cs");
        var errorGuard = dispatcher.IndexOf("result.Counts.Errors > 0", StringComparison.Ordinal);
        var progress = dispatcher.IndexOf("SaveProgress(\"contacts:\" + source)", StringComparison.Ordinal);
        var cursor = dispatcher.IndexOf("addressCursors[source] = now", StringComparison.Ordinal);
        TestAssert.That(errorGuard >= 0 && errorGuard < progress && progress < cursor,
            "CardDAV-Schreibfehler kann weiterhin Journalphase oder Cursor als erfolgreich fortschreiben.");

        var raw = "backend intern deutsch credential=secret";
        TestAssert.That(NextcloudStatusText.For(new IOException(raw)) != raw &&
            NextcloudStatusText.For(new TaskCanceledException(raw)) == NativeLocalization.Gettext("The Nextcloud request timed out."),
            "Nextcloud-Status gibt rohe Backend-/Fehlertexte statt lokalisierter Meldungen aus.");
    }

    private static async Task TestGenericBaikalDiscovery(string root)
    {
        var settings = new NextcloudMailboxSettingsStore(Path.Combine(root, "generic.json"), Path.Combine(root, "generic-password.dpapi"), new Protector());
        settings.Save(new NextcloudMailboxSettings(true, false, "https://dav.example/dav.php/", "alice") { AccountType = "generic-dav" });
        settings.SetApplicationPassword("generic-secret");
        TestAssert.That(settings.Load()?.AccountType == "generic-dav" && !File.ReadAllText(Path.Combine(root, "generic.json")).Contains("generic-secret", StringComparison.Ordinal) &&
            !File.ReadAllText(Path.Combine(root, "generic-password.dpapi")).Contains("generic-secret", StringComparison.Ordinal),
            "Generische DAV-Konfiguration verlor die Kontoart oder speicherte das Kennwort im Klartext.");
        var requests = new List<string>();
        using var http = new HttpClient(new Handler(request =>
        {
            var path = request.RequestUri!.AbsolutePath; requests.Add(path);
            if (path == "/.well-known/caldav") return Task.FromResult(new HttpResponseMessage(HttpStatusCode.MovedPermanently)
                { Headers = { Location = new Uri("/dav.php/", UriKind.Relative) } });
            if (path == "/dav.php/") return Task.FromResult(Xml("<d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>dav.php/</d:href><d:propstat><d:prop><d:current-user-principal><d:href>principals/alice/</d:href></d:current-user-principal></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
            if (path == "/dav.php/principals/alice/") return Task.FromResult(Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>.</d:href><d:propstat><d:prop><c:calendar-home-set><d:href>../../calendars/alice/</d:href></c:calendar-home-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
            if (path == "/.well-known/carddav") return Task.FromResult(Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:a=\"urn:ietf:params:xml:ns:carddav\"><d:response><d:href>.</d:href><d:propstat><d:prop><a:addressbook-home-set><d:href>/dav.php/addressbooks/alice/</d:href></a:addressbook-home-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
            if (path == "/dav.php/calendars/alice/") return Task.FromResult(Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>work/</d:href><d:propstat><d:prop><d:displayname>Work</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype><c:supported-calendar-component-set><c:comp name=\"VEVENT\"/></c:supported-calendar-component-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
            if (path == "/dav.php/addressbooks/alice/") return Task.FromResult(Xml(Collections("addressbook", "urn:ietf:params:xml:ns:carddav", "contacts/", "Contacts")));
            throw new InvalidOperationException("Unexpected DAV request: " + path + "; sequence: " + string.Join(", ", requests));
        }));
        using var client = new NextcloudDavClient(settings, http);
        var sources = await client.ListSourcesAsync(CancellationToken.None);
        TestAssert.That(sources.Calendars.Count == 1 && sources.AddressBooks.Count == 1 &&
            sources.Calendars[0].Uid.StartsWith("generic-dav-calendar:", StringComparison.Ordinal) &&
            sources.AddressBooks[0].Uid.StartsWith("generic-dav-addressbook:", StringComparison.Ordinal) &&
            !sources.Calendars[0].SupportsVTodo && requests.All(path => !path.Contains("remote.php", StringComparison.Ordinal)),
            "Generische Baïkal-Discovery erzwang Nextcloud-Pfade oder verlor getrennte Quellen/VTODO-Fähigkeit.");
        const string expected = "generic-dav-calendar:ff15e1cb495b36c977ba783d0848a6845514d25b04d0bfc5cadcff6a6c86c014";
        TestAssert.That(sources.Calendars[0].Uid == expected && requests.Count(path => path == "/dav.php/") == 1,
            "Relative DAV-Weiterleitung/Hrefs oder stabile plattformgleiche Quellen-ID sind fehlerhaft.");
        var revision = settings.ReadSnapshot().Revision;
        var tested = await client.TestConnectionAsync(revision, default);
        TestAssert.That(tested.Ok && tested.Reachable && !tested.Partial && tested.Revision == revision && tested.Calendars == 1 && tested.AddressBooks == 1,
            "Connection test did not use actual DAV discovery results.");
        var count = requests.Count;
        var stale = await client.TestConnectionAsync(new string('0', 64), default);
        TestAssert.That(!stale.Ok && stale.Code == "conflict" && requests.Count == count, "Stale account connection test made remote requests.");
        using var failingHttp = new HttpClient(new Handler(request =>
        {
            TestAssert.That(request.Method.Method == "PROPFIND", "Read-only connection test sent a mutation.");
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Unauthorized) { Content = new StringContent("owned-private-server-error") });
        }));
        using var failingClient = new NextcloudDavClient(settings, failingHttp);
        var failed = await failingClient.TestConnectionAsync(revision, default);
        TestAssert.That(failed.Ok && !failed.Reachable && failed.ErrorCode == "http_401" && !JsonSerializer.Serialize(failed).Contains("owned-private", StringComparison.Ordinal),
            "Connection test hid authentication failure or leaked the raw server error.");
        using var raceHttp = new HttpClient(new Handler(request =>
        {
            settings.SaveConfiguration(settings.Load()!, "owned-racing-password", false);
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Unauthorized));
        }));
        using var raceClient = new NextcloudDavClient(settings, raceHttp);
        var raced = await raceClient.TestConnectionAsync(revision, default);
        TestAssert.That(!raced.Ok && raced.Code == "conflict", "Connection test attributed results to a changed account revision.");
        settings.SaveConfiguration(settings.Load()! with { DavActive = false }, "", false);
        var disabled = await client.TestConnectionAsync(settings.ReadSnapshot().Revision, default);
        TestAssert.That(!disabled.Ok && disabled.Code == "not_active", "Disabled DAV account was tested.");
    }

    private static async Task TestGenericConfiguredBaseDiscovery(string root)
    {
        var settings = new NextcloudMailboxSettingsStore(Path.Combine(root, "generic-base.json"), Path.Combine(root, "generic-base-password.dpapi"), new Protector());
        settings.Save(new NextcloudMailboxSettings(true, false, "https://dav.example/baikal/dav.php/", "alice") { AccountType = "generic-dav" });
        settings.SetApplicationPassword("generic-secret");
        var requests = new List<string>();
        using var http = new HttpClient(new Handler(request =>
        {
            var path = request.RequestUri!.AbsolutePath; requests.Add(path);
            if (path is "/.well-known/caldav" or "/.well-known/carddav")
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NotFound));
            if (path == "/baikal/dav.php/") return Task.FromResult(Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\" xmlns:a=\"urn:ietf:params:xml:ns:carddav\"><d:response><d:href>.</d:href><d:propstat><d:prop><c:calendar-home-set><d:href>calendars/alice/</d:href></c:calendar-home-set><a:addressbook-home-set><d:href>addressbooks/alice/</d:href></a:addressbook-home-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
            if (path == "/baikal/dav.php/calendars/alice/") return Task.FromResult(Xml(Collections("calendar", "urn:ietf:params:xml:ns:caldav", "work/", "Work")));
            if (path == "/baikal/dav.php/addressbooks/alice/") return Task.FromResult(Xml(Collections("addressbook", "urn:ietf:params:xml:ns:carddav", "contacts/", "Contacts")));
            throw new InvalidOperationException("Unexpected DAV request: " + path);
        }));
        using var client = new NextcloudDavClient(settings, http);
        var sources = await client.ListSourcesAsync(CancellationToken.None);
        TestAssert.That(sources.Calendars.Count == 1 && sources.AddressBooks.Count == 1 &&
            requests.Count(path => path == "/baikal/dav.php/") == 2 && requests.All(path => path.StartsWith("/baikal/", StringComparison.Ordinal) || path.StartsWith("/.well-known/", StringComparison.Ordinal)),
            "Generische DAV-Discovery versuchte nach fehlendem Origin-Well-known nicht sicher die konfigurierte Basis-URL.");
    }

    private static async Task TestSingleServiceDiscovery(string root)
    {
        foreach (var kind in new[] { "calendar", "addressbook" })
        {
            var ns = kind == "calendar" ? "urn:ietf:params:xml:ns:caldav" : "urn:ietf:params:xml:ns:carddav";
            var settings = new NextcloudMailboxSettingsStore(Path.Combine(root, kind + ".json"), Path.Combine(root, kind + ".secret"), new Protector());
            settings.Save(new NextcloudMailboxSettings(true, false, "https://dav.example/direct", "alice") { AccountType = "generic-dav" });
            settings.SetApplicationPassword("secret");
            var requests = new List<string>();
            using var http = new HttpClient(new Handler(async request =>
            {
                var path = request.RequestUri!.AbsolutePath;
                requests.Add(path);
                if (path == "/direct") return Xml(Collections(kind, ns, "/direct", "Direct collection"));
                // No well-known, principal or home-set. The exact collection
                // URL supplied by the user is the only valid endpoint.
                await Task.CompletedTask;
                return new HttpResponseMessage(HttpStatusCode.NotFound);
            }));
            using var client = new NextcloudDavClient(settings, http);
            var sources = await client.ListSourcesAsync(default);
            var selected = kind == "calendar" ? sources.Calendars : sources.AddressBooks;
            TestAssert.That(selected.Count == 1 && selected[0].Href.AbsoluteUri == "https://dav.example/direct" &&
                sources.Error.Length > 0, "A single-service DAV collection was lost when discovery of the other service failed.");
            requests.Clear();
            var targeted = await client.ListSourcesAsync(default, calendars: kind == "calendar", addressBooks: kind == "addressbook");
            TestAssert.That(targeted.Error == "" && !requests.Contains(kind == "calendar" ? "/.well-known/carddav" : "/.well-known/caldav"),
                "Synchronization of one service unnecessarily discovered the other service.");
        }

        var google = new NextcloudMailboxSettingsStore(Path.Combine(root, "google.json"), Path.Combine(root, "google.secret"), new Protector());
        google.Save(new NextcloudMailboxSettings(true, false, "https://www.googleapis.com/carddav/v1/principals/test@example.test/lists/default", "test@example.test") { AccountType = "generic-dav" });
        google.SetApplicationPassword("must-not-be-sent");
        using var noNetwork = new HttpClient(new Handler(_ => throw new InvalidOperationException("Google DAV must not receive Basic credentials.")));
        using var googleClient = new NextcloudDavClient(google, noNetwork);
        await TestAssert.ThrowsAsync<GoogleDavAuthenticationException>(() => googleClient.ListSourcesAsync(default),
            "Unsupported Google authentication was reported as a working password-based DAV account.");
    }

    private static async Task TestTaskTwoRunSafety(NextcloudMailboxSettingsStore settings)
    {
        var putBodies = new List<string>();
        using var http = new HttpClient(new Handler(async request =>
        {
            if (request.Method.Method == "REPORT")
                return Xml("<d:multistatus xmlns:d=\"DAV:\"/>");
            if (request.Method == HttpMethod.Put)
            {
                putBodies.Add(await request.Content!.ReadAsStringAsync());
                return new HttpResponseMessage(HttpStatusCode.Created) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"t1\"") } };
            }
            throw new InvalidOperationException("Unexpected task sync request: " + request.Method);
        }));
        using var client = new NextcloudDavClient(settings, http);
        var source = new NextcloudDavSource("nextcloud-calendar:tasks", "tasks", "calendar", new Uri("https://cloud.example/nc/tasks/"));
        var local = new JsonArray(new JsonObject { ["id"] = "local", ["uid"] = "local-task", ["titel"] = "Local", ["geaendert"] = 10L });
        var first = await new NextcloudTaskSync(client).SyncAsync(source, local, new JsonArray(), 0, true, CancellationToken.None);
        TestAssert.That(first.Tasks.Count == 1 && first.Exported == 0 && putBodies.Count == 0,
            "Erster Aufgabenlauf war nicht sicher additiv.");
        var second = await new NextcloudTaskSync(client).SyncAsync(source, first.Tasks, first.Tombstones, 20, false, CancellationToken.None);
        TestAssert.That(second.Exported == 1 && putBodies.Count == 1 && putBodies[0].Contains("UID:local-task", StringComparison.Ordinal),
            "Zweiter Aufgabenlauf führte den ausgehenden Create nicht aus.");

        const string remoteTask = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTODO\r\nUID:remote-task\r\nSUMMARY:Remote\r\nEND:VTODO\r\nEND:VCALENDAR\r\n";
        var updates = 0;
        using (var updateHttp = new HttpClient(new Handler(request =>
               {
                   if (request.Method.Method == "REPORT") return Task.FromResult(Xml(
                       $"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/tasks/remote.ics</d:href><d:propstat><d:prop><d:getetag>&quot;r1&quot;</d:getetag><c:calendar-data>{remoteTask}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
                   if (request.Method == HttpMethod.Put)
                   {
                       updates++;
                       return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"r2\"") } });
                   }
                   throw new InvalidOperationException("Unexpected task update request: " + request.Method);
               })))
        using (var updateClient = new NextcloudDavClient(settings, updateHttp))
        {
            var localMatch = new JsonArray(new JsonObject { ["id"] = "matched", ["uid"] = "remote-task", ["titel"] = "Local", ["geaendert"] = 10L });
            var initialized = await new NextcloudTaskSync(updateClient).SyncAsync(source, localMatch, new JsonArray(), 0, true, CancellationToken.None);
            initialized.Tasks[0]!["titel"] = "Changed"; initialized.Tasks[0]!["geaendert"] = 30L;
            var established = await new NextcloudTaskSync(updateClient).SyncAsync(source, initialized.Tasks, initialized.Tombstones, 20, false, CancellationToken.None);
            TestAssert.That(initialized.Exported == 0 && established.Updated == 1 && updates == 1,
                "Zweiter Aufgabenlauf führte ein ausgehendes Update nicht aus.");
        }

        var deletes = 0;
        using (var deleteHttp = new HttpClient(new Handler(request =>
               {
                   if (request.Method.Method == "REPORT") return Task.FromResult(Xml(
                       $"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/tasks/remote.ics</d:href><d:propstat><d:prop><d:getetag>&quot;r1&quot;</d:getetag><c:calendar-data>{remoteTask}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
                   if (request.Method == HttpMethod.Delete) { deletes++; return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent)); }
                   throw new InvalidOperationException("Unexpected task delete request: " + request.Method);
               })))
        using (var deleteClient = new NextcloudDavClient(settings, deleteHttp))
        {
            var initialized = await new NextcloudTaskSync(deleteClient).SyncAsync(source, new JsonArray(), new JsonArray(), 0, true, CancellationToken.None);
            var tombstone = initialized.Tasks[0]!.DeepClone().AsObject();
            var established = await new NextcloudTaskSync(deleteClient).SyncAsync(source, new JsonArray(), new JsonArray(tombstone), 20, false, CancellationToken.None);
            TestAssert.That(initialized.Imported == 1 && established.Deleted == 1 && deletes == 1,
                "Zweiter Aufgabenlauf führte ein ausgehendes Delete nicht aus.");
        }
    }

    private static async Task TestCrossResourceTaskHierarchy(NextcloudMailboxSettingsStore settings)
    {
        const string parent = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTODO\r\nUID:parent\r\nSUMMARY:Parent\r\nEND:VTODO\r\nEND:VCALENDAR\r\n";
        const string child = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTODO\r\nUID:child\r\nSUMMARY:Child\r\nRELATED-TO;RELTYPE=PARENT:parent\r\nX-MAGNOLIE-REIHENFOLGE:0\r\nEND:VTODO\r\nEND:VCALENDAR\r\n";
        using var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(
            $"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\">" +
            $"<d:response><d:href>/nc/tasks/parent.ics</d:href><d:propstat><d:prop><d:getetag>&quot;p1&quot;</d:getetag><c:calendar-data>{parent}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>" +
            $"<d:response><d:href>/nc/tasks/child.ics</d:href><d:propstat><d:prop><d:getetag>&quot;c1&quot;</d:getetag><c:calendar-data>{child}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"))));
        using var client = new NextcloudDavClient(settings, http);
        var source = new NextcloudDavSource("nextcloud-calendar:tree", "tree", "calendar", new Uri("https://cloud.example/nc/tasks/"));
        var imported = await new NextcloudTaskSync(client).SyncAsync(source, new JsonArray(),
            new JsonArray(), 0, true, CancellationToken.None);
        var tasks = imported.Tasks.OfType<JsonObject>().ToDictionary(item => ContactFields.Text(item, "uid"), StringComparer.Ordinal);
        TestAssert.That(tasks.Count == 2 && ContactFields.Text(tasks["child"], "elternUid") == "parent",
            "Eine Teilaufgabe in einer eigenen CalDAV-Ressource verlor ihre Hauptaufgabe.");
    }

    private static async Task TestHostileServers(NextcloudMailboxSettingsStore settings)
    {
        var calls = 0;
        using (var http = new HttpClient(new Handler(_ =>
               {
                   calls++; return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Redirect) { Headers = { Location = new Uri("https://attacker.invalid/steal") } });
               })))
        using (var client = new NextcloudDavClient(settings, http))
            await TestAssert.ThrowsAsync<InvalidDataException>(() => client.ListSourcesAsync(CancellationToken.None), "DAV-Discovery folgte einem fremden Origin.");
        TestAssert.That(calls == 1, "Fremder Redirect löste weitere authentisierte Aufrufe aus.");

        using (var http = new HttpClient(new Handler(_ => Task.FromResult(Xml("<?xml version=\"1.0\"?><!DOCTYPE x [<!ENTITY e SYSTEM \"file:///etc/passwd\">]><d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>&e;</d:href></d:response></d:multistatus>")))))
        using (var client = new NextcloudDavClient(settings, http))
            await TestAssert.ThrowsAsync<System.Xml.XmlException>(() => client.ListSourcesAsync(CancellationToken.None), "DAV-Discovery erlaubte DTD/Entities.");

        foreach (var status in new[] { HttpStatusCode.Unauthorized, HttpStatusCode.Forbidden, HttpStatusCode.InsufficientStorage })
        {
            using var http = new HttpClient(new Handler(_ => Task.FromResult(new HttpResponseMessage(status)))); using var client = new NextcloudDavClient(settings, http);
            await TestAssert.ThrowsAsync<HttpRequestException>(() => client.ListSourcesAsync(CancellationToken.None), $"DAV-Status {(int)status} wurde verschluckt.");
        }

        using (var http = new HttpClient(new Handler(_ => Task.FromResult(new HttpResponseMessage(HttpStatusCode.MultiStatus) { Content = new ByteArrayContent(new byte[16 * 1024 * 1024 + 1]) }))))
        using (var client = new NextcloudDavClient(settings, http))
            await TestAssert.ThrowsAsync<InvalidDataException>(() => client.ListSourcesAsync(CancellationToken.None), "Übergroße DAV-Antwort wurde akzeptiert.");

        using (var http = new HttpClient(new CancellableHandler()))
        using (var client = new NextcloudDavClient(settings, http))
        using (var cancellation = new CancellationTokenSource(TimeSpan.FromMilliseconds(20)))
            await TestAssert.ThrowsAsync<TaskCanceledException>(() => client.ListSourcesAsync(cancellation.Token), "DAV-Abbruch wurde nicht an den Aufrufer gemeldet.");

        var localAttachmentCalls = 0;
        using (var http = new HttpClient(new Handler(_ =>
               {
                   localAttachmentCalls++;
                   return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Created));
               })))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var calendar = new NextcloudDavSource("nextcloud-calendar:local", "local", "calendar", new Uri("https://cloud.example/nc/book/"));
            const string localIcs = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:local\r\nATTACH;X-REF=\"urn:test\":file:///C:/Users/Mia/geheim.pdf\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => client.CreateAsync(calendar, "local", ".ics", "text/calendar", localIcs, CancellationToken.None),
                "CalDAV-PUT akzeptierte einen lokalen ATTACH-Pfad.");
            TestAssert.That(localAttachmentCalls == 0 && localIcs.Contains("file:///C:/Users/Mia/geheim.pdf", StringComparison.Ordinal),
                "Die lokale ATTACH-Sperre griff erst nach einem Netzwerkaufruf oder veränderte Rohdaten.");
        }

        foreach (var responseXml in new[]
        {
            "<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/book/a.ics</d:href><d:propstat><d:prop><c:calendar-data>BEGIN:VCALENDAR&#13;&#10;END:VCALENDAR</c:calendar-data></d:prop><d:status>HTTP/1.1 507 Insufficient Storage</d:status></d:propstat></d:response></d:multistatus>",
            "<d:multistatus xmlns:d=\"DAV:\"><d:response><d:href>/nc/book/a.ics</d:href></d:response></d:multistatus>"
        })
        {
            using var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(responseXml))));
            using var client = new NextcloudDavClient(settings, http);
            var calendar = new NextcloudDavSource("nextcloud-calendar:x", "x", "calendar", new Uri("https://cloud.example/nc/book/"));
            await TestAssert.ThrowsAsync<InvalidDataException>(() => client.ReadCalendarAsync(calendar, CancellationToken.None),
                "Partieller oder statusloser HTTP 207 wurde als vollständiger REPORT akzeptiert.");
        }

        using (var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(
                   "<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/book/a.ics</d:href><d:propstat><d:prop><d:getetag>&quot;x&quot;</d:getetag><c:calendar-data>unlesbar</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>")))))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var calendar = new NextcloudDavSource("nextcloud-calendar:x", "x", "calendar", new Uri("https://cloud.example/nc/book/"));
            await TestAssert.ThrowsAsync<InvalidDataException>(() => new NextcloudCalendarSync(client).SyncAsync(calendar,
                new JsonArray(), new JsonArray(), new JsonArray(), 0, true, CancellationToken.None),
                "Unlesbare ICS-Payload wurde als leerer Kalender interpretiert.");
        }

        const string ownedCalendar = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:owned\r\nDTSTART;VALUE=DATE:20260817\r\nSUMMARY:Owned\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        using (var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(
                   $"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/book/owned.ics</d:href><d:propstat><d:prop><d:getetag>&quot;o1&quot;</d:getetag><c:calendar-data>{ownedCalendar}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>")))))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var calendar = new NextcloudDavSource("nextcloud-calendar:owned", "owned", "calendar",
                new Uri("https://cloud.example/nc/book/"));
            var imported = await new NextcloudCalendarSync(client).SyncAsync(calendar,
                new JsonArray(), new JsonArray(), new JsonArray(), 1, false, CancellationToken.None);
            TestAssert.That(imported.Termine.Single()?["syncKalenderUid"]?.GetValue<string>() == calendar.Uid,
                "Importierter CalDAV-Termin besitzt seinen Quellkalender nicht.");
        }

        var calendarDeletes = 0; var calendarPuts = 0;
        const string deletedUid = "delete-from-both";
        const string firstCalendar = "nextcloud-calendar:first";
        const string secondDeleteCalendar = "nextcloud-calendar:second";
        using (var http = new HttpClient(new Handler(request =>
               {
                    if (request.Method == HttpMethod.Delete)
                   {
                       calendarDeletes++;
                        return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent));
                    }
                    if (request.Method == HttpMethod.Put)
                    {
                        calendarPuts++;
                        return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"d2\"") } });
                    }
                    var collection = request.RequestUri!.AbsolutePath.EndsWith("/first/", StringComparison.Ordinal) ? "first" : "second";
                    var href = $"/nc/calendar/{collection}/item.ics";
                    var task = collection == "first" ? "BEGIN:VTODO\r\nUID:keep-task\r\nSUMMARY:Keep\r\nEND:VTODO\r\n" : "";
                    var body = $"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:{deletedUid}\r\nDTSTART;VALUE=DATE:20260817\r\nSUMMARY:Delete\r\nEND:VEVENT\r\n{task}END:VCALENDAR\r\n";
                   return Task.FromResult(Xml($"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>{href}</d:href><d:propstat><d:prop><d:getetag>&quot;d1&quot;</d:getetag><c:calendar-data>{body}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
               })))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var first = new NextcloudDavSource(firstCalendar, "first", "calendar", new Uri("https://cloud.example/nc/calendar/first/"));
            var second = new NextcloudDavSource(secondDeleteCalendar, "second", "calendar", new Uri("https://cloud.example/nc/calendar/second/"));
            var suffix = "#" + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(deletedUid))).ToLowerInvariant();
            var tombstones = new JsonArray(new JsonObject
            {
                ["uid"] = deletedUid, ["syncKalenderUid"] = first.Uid,
                ["syncQuellen"] = new JsonObject
                {
                    [first.Uid] = new JsonObject { ["id"] = "https://cloud.example/nc/calendar/first/item.ics" + suffix, ["etag"] = "\"d1\"" },
                    [second.Uid] = new JsonObject { ["id"] = "https://cloud.example/nc/calendar/second/item.ics" + suffix, ["etag"] = "\"d1\"" }
                }
            });
            var afterFirst = await new NextcloudCalendarSync(client).SyncAsync(first,
                new JsonArray(), new JsonArray(), tombstones, 1, false, CancellationToken.None);
            TestAssert.That(afterFirst.Deleted == 1 && afterFirst.Tombstones.Count == 1 &&
                ContactFields.Source(afterFirst.Tombstones[0]!.AsObject(), first.Uid) is null &&
                ContactFields.Source(afterFirst.Tombstones[0]!.AsObject(), second.Uid) is not null &&
                afterFirst.Tombstones[0]?["syncKalenderUid"]?.GetValue<string>() == second.Uid,
                "Erste CalDAV-Löschung verwarf die noch offene zweite Kalenderzuordnung.");
            var afterSecond = await new NextcloudCalendarSync(client).SyncAsync(second,
                new JsonArray(), new JsonArray(), afterFirst.Tombstones, 1, false, CancellationToken.None);
            TestAssert.That(afterSecond.Deleted == 1 && afterSecond.Tombstones.Count == 0 && calendarDeletes == 1 && calendarPuts == 1,
                "Terminlöschung bewahrte eine co-lokalisierte Aufgabe nicht per PUT oder löschte eine leere Ressource nicht per DELETE.");
        }

        const string mixedCards = "BEGIN:VCARD\r\nVERSION:3.0\r\nUID:u1\r\nFN:Valid\r\nEND:VCARD\r\nBEGIN:VCARD\r\nVERSION:3.0\r\nUID:bad\r\nEND:VCARD\r\n";
        using (var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(
                   $"<d:multistatus xmlns:d=\"DAV:\" xmlns:card=\"urn:ietf:params:xml:ns:carddav\"><d:response><d:href>/nc/book/mixed.vcf</d:href><d:propstat><d:prop><d:getetag>&quot;x&quot;</d:getetag><card:address-data>{mixedCards}</card:address-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>")))))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var book = new NextcloudDavSource("nextcloud-addressbook:mixed", "mixed", "addressbook", new Uri("https://cloud.example/nc/book/"));
            await TestAssert.ThrowsAsync<InvalidDataException>(() => new NextcloudCardDavRemote(client, book).ReadAsync(CancellationToken.None),
                "Gemischte gültige/ungültige vCard-Payload wurde teilweise übernommen.");
        }

        var deletes = 0;
        const string mixedCalendar = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:valid\r\nDTSTART:20260817T100000Z\r\nSUMMARY:Valid\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:bad\r\nSUMMARY:Invalid\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        using (var http = new HttpClient(new Handler(request =>
               {
                   if (request.Method == HttpMethod.Delete) deletes++;
                   return Task.FromResult(Xml($"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendar/mixed.ics</d:href><d:propstat><d:prop><d:getetag>&quot;x&quot;</d:getetag><c:calendar-data>{mixedCalendar}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>"));
               })))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var calendar = new NextcloudDavSource("nextcloud-calendar:mixed", "mixed", "calendar", new Uri("https://cloud.example/nc/calendar/"));
            var tombstones = new JsonArray(new JsonObject { ["uid"] = "valid", ["syncQuellen"] = new JsonObject
                { [calendar.Uid] = new JsonObject { ["id"] = "https://cloud.example/nc/calendar/mixed.ics" } } });
            await TestAssert.ThrowsAsync<InvalidDataException>(() => new NextcloudCalendarSync(client).SyncAsync(calendar,
                new JsonArray(), new JsonArray(), tombstones, 1, false, CancellationToken.None),
                "Gemischte gültige/ungültige ICS-Payload wurde teilweise übernommen.");
            TestAssert.That(deletes == 0, "Aus einer unvollständig geparsten DAV-Payload wurde eine Löschung abgeleitet.");
        }

        const string irrelevantCalendar = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTIMEZONE\r\nTZID:UTC\r\nEND:VTIMEZONE\r\nBEGIN:VJOURNAL\r\nUID:journal\r\nEND:VJOURNAL\r\nBEGIN:VFREEBUSY\r\nUID:busy\r\nEND:VFREEBUSY\r\nEND:VCALENDAR\r\n";
        using (var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(
                   $"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendar/irrelevant.ics</d:href><d:propstat><d:prop><d:getetag>&quot;i1&quot;</d:getetag><c:calendar-data>{irrelevantCalendar}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>")))))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var calendar = new NextcloudDavSource("nextcloud-calendar:irrelevant", "irrelevant", "calendar", new Uri("https://cloud.example/nc/calendar/"));
            var appointments = await new NextcloudCalendarSync(client).SyncAsync(calendar, new JsonArray(), new JsonArray(), new JsonArray(), 1, true, CancellationToken.None);
            var tasks = await new NextcloudTaskSync(client).SyncAsync(calendar, new JsonArray(), new JsonArray(), 1, true, CancellationToken.None);
            TestAssert.That(appointments.Imported == 0 && tasks.Imported == 0,
                "VJOURNAL/VFREEBUSY/VTIMEZONE-only Ressourcen wurden nicht als irrelevant übersprungen.");
        }

        const string malformedTask = "BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nUID:bad-task\r\nDUE:not-a-date\r\nEND:VTODO\r\nEND:VCALENDAR\r\n";
        using (var http = new HttpClient(new Handler(_ => Task.FromResult(Xml(
                   $"<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response><d:href>/nc/calendar/bad-task.ics</d:href><d:propstat><d:prop><d:getetag>&quot;b1&quot;</d:getetag><c:calendar-data>{malformedTask}</c:calendar-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>")))))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var calendar = new NextcloudDavSource("nextcloud-calendar:bad-task", "bad-task", "calendar", new Uri("https://cloud.example/nc/calendar/"));
            await TestAssert.ThrowsAsync<InvalidDataException>(() => new NextcloudTaskSync(client).SyncAsync(calendar,
                new JsonArray(), new JsonArray(), 1, true, CancellationToken.None),
                "Ein genuinely malformed VTODO wurde als irrelevante Komponente übersprungen.");
        }

        var source = new NextcloudDavSource("nextcloud-addressbook:x", "x", "addressbook", new Uri("https://cloud.example/nc/book/"));
        using (var http = new HttpClient(new Handler(_ => Task.FromResult(new HttpResponseMessage(HttpStatusCode.PreconditionFailed)))))
        using (var client = new NextcloudDavClient(settings, http))
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => client.UpdateAsync(new Uri("https://cloud.example/nc/book/a.vcf"), "\"old\"", "text/vcard", "BEGIN:VCARD\r\nEND:VCARD\r\n", CancellationToken.None), "HTTP 412 wurde nicht als ETag-Konflikt gemeldet.");
        var resumeCalls = 0;
        const string resumedCard = "BEGIN:VCARD\r\nVERSION:3.0\r\nUID:u1\r\nFN:Probe\r\nEND:VCARD\r\n";
        using (var http = new HttpClient(new Handler(_ => Task.FromResult(++resumeCalls == 1
                   ? new HttpResponseMessage(HttpStatusCode.PreconditionFailed)
                   : new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(resumedCard),
                       Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"resumed\"") } }))))
        using (var client = new NextcloudDavClient(settings, http))
        {
            var resumed = await client.CreateAsync(source, "u1", ".vcf", "text/vcard", resumedCard, CancellationToken.None);
            TestAssert.That(resumed.ETag == "\"resumed\"" && resumeCalls == 2,
                "Ein bereits erfolgreicher deterministischer PUT blieb nach HTTP 412 dauerhaft blockiert.");
        }
        _ = source;
    }

    private static void TestRoundtrips()
    {
        const string ics = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:series\r\nDTSTART;TZID=Europe/Berlin:20260817T100000\r\nDTEND;TZID=Europe/Berlin:20260817T110000\r\nSUMMARY:Serie\r\nRRULE:FREQ=MONTHLY;BYDAY=MO;BYSETPOS=-1\r\nEXDATE;TZID=Europe/Berlin:20260928T100000\r\nRECURRENCE-ID;TZID=Europe/Berlin:20261031T100000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        var parsed = ExchangeCodec.ParseIcs(ics); using var calendar = JsonDocument.Parse(parsed.Termine.ToJsonString()); var written = ExchangeCodec.WriteIcs("ics-termine", calendar.RootElement).Text;
        TestAssert.That(written.Contains("RRULE:FREQ=MONTHLY;BYDAY=MO;BYSETPOS=-1", StringComparison.Ordinal) && written.Contains("EXDATE;TZID=Europe/Berlin:20260928T100000", StringComparison.Ordinal) && written.Contains("RECURRENCE-ID;TZID=Europe/Berlin:20261031T100000", StringComparison.Ordinal), "CalDAV-ICS-Roundtrip verlor RRULE/EXDATE/RECURRENCE-ID.");

        const string mixedTask = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:event\r\nDTSTART;VALUE=DATE:20260817\r\nSUMMARY:Termin\r\nEND:VEVENT\r\nBEGIN:VTODO\r\nUID:child\r\nSUMMARY:Kind\r\nRELATED-TO;RELTYPE=PARENT:parent\r\nRELATED-TO;RELTYPE=SIBLING:foreign\r\nX-MAGNOLIE-REIHENFOLGE:7\r\nEND:VTODO\r\nEND:VCALENDAR\r\n";
        var task = ExchangeCodec.ParseIcs(mixedTask).Aufgaben.Single()!.AsObject();
        task["titel"] = "Geändert";
        var changedTask = ExchangeCodec.ReplaceCalendarTask(mixedTask, task);
        TestAssert.That(task["elternUid"]?.GetValue<string>() == "parent" && task["reihenfolge"]?.GetValue<int>() == 7 &&
            changedTask.Contains("BEGIN:VEVENT", StringComparison.Ordinal) && changedTask.Contains("SUMMARY:Termin", StringComparison.Ordinal) &&
            changedTask.Count("RELATED-TO;RELTYPE=PARENT:parent") == 1 && changedTask.Contains("RELATED-TO;RELTYPE=SIBLING:foreign", StringComparison.Ordinal),
            "Gemischter CalDAV-VTODO-Roundtrip verlor Hierarchie, fremde Beziehung oder VEVENT.");
        var withoutTask = ExchangeCodec.RemoveCalendarTask(changedTask, "child");
        TestAssert.That(withoutTask is not null && withoutTask.Contains("BEGIN:VEVENT", StringComparison.Ordinal) && !withoutTask.Contains("BEGIN:VTODO", StringComparison.Ordinal),
            "VTODO-Löschung beschädigte eine gemischte Kalenderressource.");
        var withoutEvent = ExchangeCodec.RemoveCalendarEvent(changedTask, "event");
        TestAssert.That(withoutEvent is not null && withoutEvent.Contains("BEGIN:VTODO", StringComparison.Ordinal) && !withoutEvent.Contains("BEGIN:VEVENT", StringComparison.Ordinal) &&
            ExchangeCodec.RemoveCalendarEvent("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:event\r\nDTSTART;VALUE=DATE:20260817\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n", "event") is null,
            "VEVENT-Löschung beschädigte eine gemischte Ressource oder behielt eine leere VCALENDAR-Hülle.");

        var seriesResource = File.ReadAllText(Path.Combine("tests", "fixtures", "caldav-series-resource.ics"));
        var series = ExchangeCodec.ParseIcs(seriesResource);
        var master = series.Termine.OfType<JsonObject>().Single(value =>
            !value["icsRoundtrip"]!.AsArray().Any(line => line!.GetValue<string>().StartsWith("RECURRENCE-ID", StringComparison.Ordinal)));
        master["titel"] = "Lokal geänderte Serienrunde";
        var merged = ExchangeCodec.ReplaceCalendarEvent(seriesResource, master);
        var moved = series.Termine.OfType<JsonObject>().Single(value => !ReferenceEquals(value, master));
        moved["titel"] = "Lokal verschobene Instanz";
        merged = ExchangeCodec.ReplaceCalendarEvent(merged, moved);
        TestAssert.That(merged.StartsWith("BEGIN:VCALENDAR", StringComparison.Ordinal) &&
            merged.Count("BEGIN:VEVENT") == 2 && merged.Contains("SUMMARY:Lokal geänderte Serienrunde", StringComparison.Ordinal) &&
            merged.Contains("SUMMARY:Lokal verschobene Instanz", StringComparison.Ordinal) &&
            merged.Contains("RECURRENCE-ID;TZID=Europe/Berlin:20261102T100000", StringComparison.Ordinal) &&
            merged.Contains("EXDATE;TZID=Europe/Berlin:20261026T100000", StringComparison.Ordinal) &&
            merged.Contains("BEGIN:VTIMEZONE", StringComparison.Ordinal) && merged.Count("BEGIN:VALARM") == 2 &&
            merged.Count("DESCRIPTION:Reminder") == 1 &&
            merged.Contains("X-EXAMPLE-META;X-TOKEN=alpha:opaque-value", StringComparison.Ordinal),
            "CalDAV-Serien-PUT zerlegte die Ressource oder verlor Zeitzone, Override, Ausnahme, Alarm oder unbekannte Parameter.");

        const string anniversaryResource = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:birthday\r\nDTSTART;VALUE=DATE:19800403\r\nRRULE:FREQ=YEARLY\r\nCATEGORIES:Geburtstag\r\nX-MAGNOLIE-TYPE-ID:birthday\r\nSUMMARY:Alt\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:other\r\nDTSTART;VALUE=DATE:20260904\r\nSUMMARY:Unberührt\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        var anniversary = ExchangeCodec.ParseIcs(anniversaryResource).Jahrestage.Single()!.AsObject();
        var placeholderResource = anniversaryResource.Replace("19800403", "16040403", StringComparison.Ordinal);
        var placeholder = ExchangeCodec.ParseIcs(placeholderResource).Jahrestage.Single()!.AsObject();
        TestAssert.That(ContactFields.Text(placeholder, "datum") == "--04-03",
            "Native ICS birthday data disagreed with the yearless frontend synchronization baseline.");
        var repairedResource = ExchangeCodec.ReplaceCalendarAnniversary(placeholderResource, placeholder);
        TestAssert.That(!repairedResource.Contains("16040403", StringComparison.Ordinal) &&
            ContactFields.Text(ExchangeCodec.ParseIcs(repairedResource).Jahrestage.Single()!.AsObject(), "datum") == "--04-03" &&
            repairedResource.Contains("UID:other", StringComparison.Ordinal),
            "Writing the corrected ICS birthday lost its yearless date or a neighboring event.");
        anniversary["name"] = "Neu";
        var changedAnniversary = ExchangeCodec.ReplaceCalendarAnniversary(anniversaryResource, anniversary);
        TestAssert.That(changedAnniversary.Count("BEGIN:VEVENT") == 2 && changedAnniversary.Contains("SUMMARY:Neu", StringComparison.Ordinal) &&
            changedAnniversary.Contains("UID:other", StringComparison.Ordinal) && changedAnniversary.Contains("SUMMARY:Unberührt", StringComparison.Ordinal),
            "Ein Jahrestags-PUT überschrieb benachbarte Ereignisse derselben CalDAV-Ressource.");

        using (var seriesDocument = JsonDocument.Parse(series.Termine.ToJsonString()))
        {
            var seriesRoundtrip = ExchangeCodec.WriteIcs("ics-termine", seriesDocument.RootElement).Text;
            TestAssert.That(seriesRoundtrip.Contains("X-EXAMPLE-META;X-TOKEN=alpha:opaque-value", StringComparison.Ordinal) &&
                seriesRoundtrip.Contains("X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC", StringComparison.Ordinal),
                "ICS-Roundtrip verlor unbekannte unterstützbare Eigenschaften oder Parameter.");
        }

        var photo = Convert.ToBase64String(new byte[] { 0xff, 0xd8, 0xff, 0xd9 });
        var vcf = $"BEGIN:VCARD\r\nVERSION:3.0\r\nN:Probe;Änne;;;\r\nFN:Änne Probe\r\nTEL;TYPE=HOME:1\r\nTEL;TYPE=CELL:2\r\nEMAIL:a@example.test\r\nEMAIL:b@example.test\r\nPHOTO;ENCODING=b;TYPE=JPEG:{photo}\r\nEND:VCARD\r\n";
        var contact = ExchangeCodec.ParseVCard(vcf); using var cards = JsonDocument.Parse(contact.Kontakte.ToJsonString()); var roundtrip = ExchangeCodec.WriteVCard(cards.RootElement).Text;
        TestAssert.That(roundtrip.Count(value => value == '\n') >= 8 && roundtrip.Contains(photo, StringComparison.Ordinal) && roundtrip.Contains("b@example.test", StringComparison.Ordinal), "CardDAV-vCard-Roundtrip verlor Foto oder Mehrfachwerte.");

        var providers = ExchangeCodec.ParseVCard(File.ReadAllText(Path.Combine("tests", "fixtures", "provider-vcards.vcf")));
        using var providerDocument = JsonDocument.Parse(providers.Kontakte.ToJsonString());
        var providerRoundtrip = ExchangeCodec.WriteVCard(providerDocument.RootElement).Text;
        TestAssert.That(providers.Kontakte.Select(item => item?["uid"]?.ToString()).SequenceEqual(
                new[] { "thunderbird-original-uid", "apple-original-uid", "nextcloud-original-uid" }) &&
            providerRoundtrip.Contains("X-MOZILLA-HTML:TRUE", StringComparison.Ordinal) &&
            providerRoundtrip.Contains("X-ABRELATEDNAMES;TYPE=friend:Grace Hopper", StringComparison.Ordinal) &&
            providerRoundtrip.Contains("KIND:individual", StringComparison.Ordinal) &&
            providerRoundtrip.Contains("IMPP;PREF=1:xmpp:nora@example.test", StringComparison.Ordinal) &&
            providerRoundtrip.Contains(";PREF=1:ada@example.test", StringComparison.Ordinal) &&
            providerRoundtrip.Contains(";X-SERVICE-TYPE=signal:0203 1", StringComparison.Ordinal),
            "vCard 2.1/3.0/4.0 verlor Anbieterfelder, Parameter oder Original-UIDs.");
    }

    private static async Task TestNextcloudAnniversaries(NextcloudMailboxSettingsStore settings, string root)
    {
        var cases = new (string Properties, string Expected)[]
        {
            ("X-ANNIVERSARY:20210907", "2021-09-07"),
            ("X-ANNIVERSARY;X-APPLE-OMIT-YEAR=1604:1604-09-07", "--09-07"),
            ("X-ANNIVERSARY:16040907", "1604-09-07"),
            ("X-ANNIVERSARY;X-APPLE-OMIT-YEAR=2000:16040907", "1604-09-07"),
            ("item1.X-ABDATE:20210907\nitem1.X-ABLABEL:_$!<Anniversary>!$_", "2021-09-07"),
            ("item1.X-ABDATE;X-APPLE-OMIT-YEAR=\"1604\":16040907\nITEM1.X-ABLABEL:Anniversary", "--09-07"),
            ("item1.X-ABDATE:16040907\nitem1.X-ABLABEL:_$!<Anniversary>!$_", "1604-09-07"),
            ("item1.X-ABDATE:20210907\nitem1.X-ABLABEL:Custom date", ""),
            ("item1.X-ABDATE:20210907\nitem2.X-ABLABEL:Anniversary", ""),
            ("X-ABDATE:20210907", ""),
            ("X-ANNIVERSARY:20210907\nANNIVERSARY:--0229", "--02-29"),
            ("ANNIVERSARY:20000301\nX-ANNIVERSARY:20210907", "2000-03-01"),
            ("X-ANNIVERSARY:20210907\nANNIVERSARY:invalid", "")
        };
        foreach (var (properties, expected) in cases)
        {
            var parsed = ExchangeCodec.ParseVCard("BEGIN:VCARD\nVERSION:4.0\nUID:synthetic\nFN:Synthetic\n" + properties + "\nEND:VCARD");
            TestAssert.That(ContactFields.Text(parsed.Kontakte[0]!.AsObject(), "jubilaeum") == expected,
                "Anniversary alias precedence, semantic label, or explicit omitted-year metadata was lost.");
            if (expected.Length == 0) continue;
            using var saved = JsonDocument.Parse(parsed.Kontakte.ToJsonString());
            var again = ExchangeCodec.ParseVCard(ExchangeCodec.WriteVCard(saved.RootElement).Text);
            TestAssert.That(ContactFields.Text(again.Kontakte[0]!.AsObject(), "jubilaeum") == expected, "Anniversary changed on save/export/reimport.");
        }

        var fixture = File.ReadAllText(Path.Combine("tests", "fixtures", "nextcloud-anniversaries.vcf"));
        var rows = Regex.Matches(fixture, "BEGIN:VCARD.*?END:VCARD", RegexOptions.Singleline)
            .Select((match, index) => (Href: "https://cloud.example/nc/addressbooks/" + index + ".vcf", Text: match.Value, ETag: "\"base-" + index + "\""))
            .ToDictionary(row => row.Href, row => (row.Text, row.ETag));
        var writes = 0;
        using var http = new HttpClient(new Handler(async request =>
        {
            if (request.Method.Method == "REPORT") return Xml("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:carddav\">" +
                string.Concat(rows.Select(row => "<d:response><d:href>" + row.Key + "</d:href><d:propstat><d:prop><d:getetag>" + WebUtility.HtmlEncode(row.Value.ETag) +
                    "</d:getetag><c:address-data>" + WebUtility.HtmlEncode(row.Value.Text) + "</c:address-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>")) + "</d:multistatus>");
            TestAssert.That(request.Method == HttpMethod.Put && rows.TryGetValue(request.RequestUri!.AbsoluteUri, out var prior) &&
                request.Headers.GetValues("If-Match").Single() == prior.ETag, "Anniversary update used the wrong source ETag.");
            var text = (await request.Content!.ReadAsStringAsync()).Replace("\r\n", "\n", StringComparison.Ordinal).Replace("VERSION:4.0", "VERSION:3.0", StringComparison.Ordinal);
            text = Regex.Replace(text, @"(?m)^ANNIVERSARY:--(\d{2})(\d{2})$", "X-ANNIVERSARY;X-APPLE-OMIT-YEAR=1604:1604-$1-$2");
            text = Regex.Replace(text, @"(?m)^ANNIVERSARY:", "X-ANNIVERSARY:");
            var etag = "\"write-" + ++writes + "\"";
            rows[request.RequestUri!.AbsoluteUri] = (text, etag);
            return new HttpResponseMessage(HttpStatusCode.NoContent) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue(etag) } };
        }));
        using var client = new NextcloudDavClient(settings, http);
        var source = new NextcloudDavSource("nextcloud-addressbook:anniversary", "Synthetic", "addressbook", new Uri("https://cloud.example/nc/addressbooks/"));
        var remote = new NextcloudCardDavRemote(client, source);
        var engine = new ContactSyncEngine();
        var state = await engine.SyncAsync(source.Uid, [], [], 0, remote, additiveOnly: true);
        foreach (var item in state.Contacts.OfType<JsonObject>()) { item["notiz"] = "Saved synthetic edit"; item["geaendert"] = 100L; }
        var path = Path.Combine(root, "anniversary-state.json");
        for (var followup = 0; followup < 3; followup++)
        {
            new AtomicStore().Write(path, state.Contacts.ToJsonString());
            var saved = JsonNode.Parse(new AtomicStore().Read(path)!)!.AsArray();
            state = await engine.SyncAsync(source.Uid, saved, [], followup == 0 ? 0 : 1000, remote);
            CheckDates(state.Contacts);
            TestAssert.That(writes == 2 && state.Counts.Errors == 0, "Normalized anniversary produced repeated updates or failed writes.");
        }
        var fresh = await engine.SyncAsync(source.Uid, [], [], 0, remote, additiveOnly: true);
        CheckDates(fresh.Contacts);
        for (var followup = 0; followup < 2; followup++)
        {
            new AtomicStore().Write(path, fresh.Contacts.ToJsonString());
            fresh = await engine.SyncAsync(source.Uid, JsonNode.Parse(new AtomicStore().Read(path)!)!.AsArray(), [], 1000, remote);
            CheckDates(fresh.Contacts);
            TestAssert.That(writes == 2 && fresh.Counts.Errors == 0, "Fresh import/save/followup changed normalized anniversary resources.");
        }

        static void CheckDates(JsonArray contacts)
        {
            var values = contacts.OfType<JsonObject>().ToDictionary(value => ContactFields.Text(value, "uid"));
            TestAssert.That(values.Count == 2 && ContactFields.Text(values["synthetic-full-anniversary"], "geburtstag") == "1980-03-01" &&
                ContactFields.Text(values["synthetic-full-anniversary"], "jubilaeum") == "2021-09-07" &&
                ContactFields.Text(values["synthetic-yearless-anniversary"], "geburtstag") == "--02-29" &&
                ContactFields.Text(values["synthetic-yearless-anniversary"], "jubilaeum") == "--09-07", "Converted Nextcloud anniversary dates were lost.");
        }
    }

    private static int Count(this string text, string value) =>
        Regex.Matches(text, Regex.Escape(value), RegexOptions.CultureInvariant).Count;

    private static void TestSyncJournal(string root)
    {
        using var commitContract = BridgeDispatcherContract.Parse("{\"cmd\":\"sync_commit\",\"transactionId\":\"" + new string('a', 64) + "\"}");
        using var syncContract = BridgeDispatcherContract.Parse("{\"cmd\":\"sync\",\"transactionId\":\"" + new string('b', 64) + "\",\"wahl\":{},\"daten\":{}}");
        var path = Path.Combine(root, "sync-journal.dpapi");
        var journal = new NextcloudSyncJournal(path, new Protector());
        var id = new string('c', 64);
        var payload = new JsonObject { ["kontakte"] = new JsonArray(new JsonObject
            { ["uid"] = "u1", ["syncQuellen"] = new JsonObject { ["nextcloud-addressbook:x"] = new JsonObject { ["id"] = "remote" } } }) };
        journal.Save(id, "contacts", payload);
        var raw = File.ReadAllText(path);
        TestAssert.That(!raw.Contains("remote", StringComparison.Ordinal) && journal.Load() is { } loaded &&
            loaded.Id == id && loaded.Phase == "contacts" && loaded.Payload["kontakte"]?[0]?["uid"]?.GetValue<string>() == "u1",
            "Das atomare DPAPI-Synchronisationsjournal verlor den Provider-Zwischenstand oder blieb im Klartext.");
        journal.Delete();
        TestAssert.That(!File.Exists(path), "Das abgeschlossene Synchronisationsjournal blieb liegen.");

        var phases = new[] { "contacts:nextcloud-addressbook:x", "calendar:nextcloud-calendar:y" };
        foreach (var phase in phases)
        {
            journal.Save(id, phase, payload);
            var restarted = new NextcloudSyncJournal(path, new Protector());
            TestAssert.That(restarted.LoadFor(id, phases) is { Phase: var loadedPhase } && loadedPhase == phase,
                $"Crash-Zwischenstand {phase} wurde beim Neustart nicht phasengenau fortgesetzt.");
            TestAssert.That(restarted.Commit(id) && restarted.LoadFor(id, phases) is null,
                $"Bestätigter Zwischenstand {phase} wurde beim Folgesync mit gleicher Epoch restauriert.");
        }
        journal.Save(id, "complete", payload);
        TestAssert.That(journal.LoadFor(id, phases) is null && !File.Exists(path),
            "Eine nicht konkrete oder bereits abgeschlossene Phase wurde als Resume verwendet.");
        journal.Save(id, phases[0], payload);
        var followingTransaction = new string('d', 64);
        TestAssert.That(journal.LoadFor(followingTransaction, phases) is null && !File.Exists(path),
            "Ein erfolgreicher Folgesync mit gleicher Sync-Epoch restaurierte Daten einer alten Transaktion.");
        TestAssert.Throws<InvalidDataException>(() => journal.Save(id, phases[0], new JsonObject
            { ["einstellungen"] = new JsonObject { ["anwendungskennwort"] = "secret" } }),
            "Zugangsdaten wurden im Synchronisationsjournal akzeptiert.");
    }

    private static void TestDispatcherTaskStateAndBudget()
    {
        var source = File.ReadAllText("BridgeDispatcher.Sync.cs");
        TestAssert.That(source.Contains("sourceCursors[\"aufgaben\"]", StringComparison.Ordinal) &&
            source.Contains("[\"aufgabenInitialisiert\"] = true", StringComparison.Ordinal) &&
            source.Contains("taskCursors[calendarId] = now", StringComparison.Ordinal),
            "Aufgaben besitzen keinen separat persistierten Initialisierungscursor.");
        TestAssert.That(source.Contains("additiveOnly || firstCalendarRun, operation.Token", StringComparison.Ordinal) &&
            source.Contains("additiveOnly || firstTaskRun, operation.Token", StringComparison.Ordinal) &&
            !source.Contains("CancelAfter(TimeSpan.FromSeconds(12))", StringComparison.Ordinal),
            "Ein fortschreitender Kalender-/Aufgabenlauf wird noch mit dem Zeitbudget einer einzelnen HTTP-Anfrage abgebrochen.");
        var catchPosition = source.IndexOf("catch (Exception error)", StringComparison.Ordinal);
        var disposePosition = source.IndexOf("davClient?.Dispose()", catchPosition, StringComparison.Ordinal);
        TestAssert.That(catchPosition >= 0 && disposePosition > catchPosition &&
                        !source.Contains("App.syncFehler\", error.Message", StringComparison.Ordinal),
            "Der DAV-Client bleibt auf Fehlerpfaden offen oder technische Syncfehler gelangen in die Oberfläche.");
    }

    private static async Task TestProgressingRequestBudgets(NextcloudMailboxSettingsStore settings)
    {
        using var handler = new ProgressingHandler();
        using var http = DeadlineHttp.Create(TimeSpan.FromSeconds(1), handler);
        using var client = new NextcloudDavClient(settings, http);
        using var operation = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        var source = new NextcloudDavSource("nextcloud-calendar:" + new string('f', 64), "Progress", "calendar",
            new Uri("https://cloud.example/nc/calendars/progress/"), false);
        var elapsed = System.Diagnostics.Stopwatch.StartNew();
        for (var index = 0; index < 4; index++)
        {
            var uid = "progress-" + index;
            await client.CreateAsync(source, uid, ".ics", "text/calendar",
                "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:" + uid + "\r\nDTSTART:20260928T120000Z\r\nSUMMARY:Progress\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n", operation.Token);
        }
        TestAssert.That(handler.Requests == 4 && elapsed.Elapsed > TimeSpan.FromSeconds(1) && !operation.IsCancellationRequested,
            "A progressing multi-object upload incorrectly consumed one shared request timeout.");
        handler.Stall = true;
        await TestAssert.ThrowsAsync<OperationCanceledException>(() => client.CreateAsync(source, "stalled", ".ics", "text/calendar",
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:stalled\r\nDTSTART:20260928T120000Z\r\nSUMMARY:Stalled\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n", operation.Token),
            "Removing the batch timeout left a stalled request without its own deadline.");
        TestAssert.That(!operation.IsCancellationRequested, "The stalled request was only stopped by the whole-run deadline.");
    }

    private sealed class ProgressingHandler : HttpMessageHandler
    {
        internal int Requests { get; private set; }
        internal bool Stall { get; set; }
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            Requests++;
            await Task.Delay(Stall ? Timeout.InfiniteTimeSpan : TimeSpan.FromMilliseconds(300), token);
            return new HttpResponseMessage(HttpStatusCode.Created) { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"progress\"") } };
        }
    }

    private static string Collections(string type, string ns, string href, string name) => $"<d:multistatus xmlns:d=\"DAV:\" xmlns:x=\"{ns}\"><d:response><d:href>{href}</d:href><d:propstat><d:prop><d:displayname>{name}</d:displayname><d:resourcetype><d:collection/><x:{type}/></d:resourcetype></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>";
    private static HttpResponseMessage Xml(string xml) => new(HttpStatusCode.MultiStatus) { Content = new StringContent(xml, Encoding.UTF8, "application/xml") };
    private static string Basic(string user, string password) => "Basic " + Convert.ToBase64String(Encoding.UTF8.GetBytes(user + ":" + password));
    private sealed record Request(string Method, string Uri, string Authorization, string Depth, string IfMatch, string Body);
    private sealed class Handler(Func<HttpRequestMessage, Task<HttpResponseMessage>> response) : HttpMessageHandler { protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) => response(request); }
    private sealed class CancellableHandler : HttpMessageHandler { protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) { await Task.Delay(Timeout.InfiniteTimeSpan, cancellationToken); return new HttpResponseMessage(HttpStatusCode.OK); } }
    private sealed class Protector : ISecretProtector { public byte[] Protect(byte[] plain) => plain.Select(value => (byte)(value ^ 0x5a)).Prepend((byte)1).ToArray(); public byte[] Unprotect(byte[] encrypted) => encrypted.Skip(1).Select(value => (byte)(value ^ 0x5a)).ToArray(); }
    private sealed class CountingContactRemote(params RemoteContact[] contacts) : IContactRemote
    {
        internal int Writes { get; private set; }
        internal bool FailWrites { get; init; }
        public Task<IReadOnlyList<RemoteContact>> ReadAsync(CancellationToken cancellationToken) => Task.FromResult<IReadOnlyList<RemoteContact>>(contacts);
        public Task<RemoteContact> CreateAsync(string uid, JsonObject contact, CancellationToken cancellationToken) => Write(contacts.FirstOrDefault() ?? new RemoteContact(uid, "", 0, contact, true));
        public Task<RemoteContact> UpdateAsync(RemoteContact remote, string uid, JsonObject contact, CancellationToken cancellationToken) => Write(remote);
        public Task DeleteAsync(RemoteContact remote, string uid, CancellationToken cancellationToken) { Writes++; return FailWrites ? Task.FromException(new IOException("write failed")) : Task.CompletedTask; }
        private Task<RemoteContact> Write(RemoteContact value) { Writes++; return FailWrites ? Task.FromException<RemoteContact>(new IOException("write failed")) : Task.FromResult(value); }
    }
}
