using System.Net;
using System.Text;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class CalendarMixed441Tests
{
    private const string Annual = "BEGIN:VEVENT\r\nUID:annual-441\r\nDTSTART;VALUE=DATE:20260605\r\n" +
        "SUMMARY:Annual meeting\r\nRRULE:FREQ=YEARLY\r\nX-KEEP:annual\r\nEND:VEVENT\r\n";
    private const string Todo = "BEGIN:VTODO\r\nUID:todo-441\r\nSUMMARY:Prepare\r\n" +
        "DUE;VALUE=DATE:20260604\r\nX-KEEP:todo\r\nEND:VTODO\r\n";
    private const string Original = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + Annual +
        "BEGIN:VEVENT\r\nUID:own-441\r\nDTSTART;VALUE=DATE:20140506\r\nSUMMARY:Original\r\n" +
        "X-MAGNOLIE-TYPE-ID:anniversary\r\nRRULE:FREQ=YEARLY\r\nEND:VEVENT\r\n" + Todo + "END:VCALENDAR\r\n";

    private sealed class MemoryDavHandler(Uri collection, Uri href) : HttpMessageHandler
    {
        internal string Calendar = Original;
        internal string ETag = "\"v1\"";
        internal int Puts;

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            if (request.Method.Method == "REPORT")
            {
                TestAssert.That(request.RequestUri == collection, "Mixed441: REPORT targeted another collection.");
                return new HttpResponseMessage(HttpStatusCode.MultiStatus) { Content = new StringContent(
                    "<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\"><d:response>" +
                    $"<d:href>{href.AbsoluteUri}</d:href><d:propstat><d:prop><d:getetag>{ETag}</d:getetag>" +
                    $"<c:calendar-data>{System.Security.SecurityElement.Escape(Calendar)}</c:calendar-data></d:prop>" +
                    "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>", Encoding.UTF8, "application/xml") };
            }
            TestAssert.That(request.RequestUri == href, "Mixed441: request targeted another resource.");
            if (request.Method == HttpMethod.Get)
                return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(Calendar),
                    Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue(ETag) } };
            TestAssert.That(request.Method == HttpMethod.Put, $"Mixed441: unexpected {request.Method}.");
            TestAssert.That(++Puts == 1, "Mixed441: second PUT.");
            TestAssert.That(request.Headers.IfNoneMatch.Count == 0, "Mixed441: attempted creation.");
            TestAssert.That(request.Headers.IfMatch.ToString() == ETag, "Mixed441: PUT lacked the exact current If-Match.");
            Calendar = await request.Content!.ReadAsStringAsync(token);
            ETag = "\"v2\"";
            return new HttpResponseMessage(HttpStatusCode.NoContent)
                { Headers = { ETag = new System.Net.Http.Headers.EntityTagHeaderValue(ETag) } };
        }
    }

    internal static async Task RunAsync()
    {
        var source = new NextcloudDavSource("nextcloud-calendar:mixed441", "Synthetic", "calendar",
            new Uri("https://calendar.example.invalid/events/"), false);
        var href = new Uri(source.Href, "mixed.ics");
        var dav = new MemoryDavHandler(source.Href, href);
        using var http = new HttpClient(dav);
        var context = new NextcloudMailboxContext(new NextcloudMailboxSettings(true, false,
            "https://calendar.example.invalid", "fixture") { AccountType = "generic-dav" }, null);
        // Only existing-resource updates are allowed. Keep the optional create journal disabled.
        using var client = new NextcloudDavClient(context, http, null!, "");
        var engine = new NextcloudCalendarSync(client);
        Task<NextcloudCalendarResult> Sync(NextcloudCalendarResult prior) =>
            engine.SyncAsync(source, prior.Termine, prior.Jahrestage, prior.Tombstones, 1, false, default);

        var failures = new List<string>();
        void Check(bool ok, string message)
        {
            if (!ok) failures.Add("Mixed441 " + message);
        }
        string? anniversaryId = null, annualId = null;
        void CheckItem(JsonObject item, string phase, string uid, ref string? localId)
        {
            Check(ContactFields.Text(item, "uid") == uid, $"{phase}/{uid}: wrong UID.");
            localId ??= ContactFields.Text(item, "id");
            Check(localId.Length > 0 && ContactFields.Text(item, "id") == localId, $"{phase}/{uid}: local identity lost.");
            Check(ContactFields.Text(item, "syncKalenderUid") == source.Uid, $"{phase}/{uid}: wrong calendar.");
            var binding = ContactFields.Source(item, source.Uid);
            Check(binding?["id"]?.GetValue<string>() == NextcloudCalendarSync.RemoteKey(href, item),
                $"{phase}/{uid}: wrong resource key.");
            Check(binding?["etag"]?.GetValue<string>() == dav.ETag,
                $"{phase}/{uid}: expected ETag {dav.ETag}, got {binding?["etag"]}.");
        }
        JsonObject Inspect(NextcloudCalendarResult result, string phase, string name, int puts, int imports = 0)
        {
            TestAssert.That(result.Jahrestage.Count == 1, $"Mixed441 {phase}: expected one anniversary.");
            TestAssert.That(result.Termine.Count == 1, $"Mixed441 {phase}: expected one appointment.");
            var own = result.Jahrestage[0]!.AsObject();
            var annual = result.Termine[0]!.AsObject();
            CheckItem(own, phase, "own-441", ref anniversaryId);
            CheckItem(annual, phase, "annual-441", ref annualId);
            Check(anniversaryId != annualId, $"{phase}: shared local ID.");
            Check(ContactFields.Source(own, source.Uid)?["id"]?.GetValue<string>() !=
                ContactFields.Source(annual, source.Uid)?["id"]?.GetValue<string>(), $"{phase}: shared resource key.");
            Check(ContactFields.Text(own, "name") == name, $"{phase}: wrong anniversary name.");
            Check(ContactFields.Text(own, "typ") == "anniversary", $"{phase}: anniversary marker lost.");
            Check(ContactFields.Text(own, "datum") == "2014-05-06", $"{phase}: anniversary date changed.");
            Check(ContactFields.Text(annual, "titel") == "Annual meeting", $"{phase}: annual title changed.");
            Check(annual["wiederholung"]?["art"]?.GetValue<string>() == "yearly", $"{phase}: annual rule lost.");
            Check(dav.Puts == puts, $"{phase}: expected {puts} cumulative PUTs, got {dav.Puts}.");
            Check(result.Imported == imports, $"{phase}: unexpected imports ({result.Imported}).");
            Check(result.Exported == 0, $"{phase}: unexpected creation.");
            Check(result.Deleted == 0, $"{phase}: unexpected deletion.");
            Check(result.Tombstones.Count == 0, $"{phase}: unexpected tombstone.");
            Check(result.Conflicts == 0, $"{phase}: unexpected conflict.");
            return own;
        }

        var first = await engine.SyncAsync(source, [], [], [], 0, true, default);
        var local = Inspect(first, "import", "Original", 0, 2);
        local["name"] = "Local";
        var written = await Sync(first);
        Inspect(written, "local", "Local", 1);
        Check(written.Updated == 1, $"local: expected one update, got {written.Updated}.");
        var body = dav.Calendar.ReplaceLineEndings("\r\n");
        Check(body.Contains(Annual, StringComparison.Ordinal), "PUT: annual VEVENT changed.");
        Check(body.Contains(Todo, StringComparison.Ordinal), "PUT: VTODO changed.");
        Check(body.Split("BEGIN:VEVENT").Length == 3, "PUT: expected two VEVENTs.");
        Check(body.Split("BEGIN:VTODO").Length == 2, "PUT: expected one VTODO.");
        var parsed = ExchangeCodec.ParseIcs(body);
        TestAssert.That(parsed.Jahrestage.Count == 1, "Mixed441 PUT: expected one marked anniversary.");
        var saved = parsed.Jahrestage[0]!.AsObject();
        Check(ContactFields.Text(saved, "uid") == "own-441", "PUT: anniversary UID changed.");
        Check(ContactFields.Text(saved, "name") == "Local", "PUT: local edit missing.");
        Check(ContactFields.Text(saved, "typ") == "anniversary", "PUT: wrong anniversary type.");
        Check(ContactFields.Text(saved, "datum") == "2014-05-06", "PUT: wrong anniversary date.");

        var quiet = await Sync(written);
        Inspect(quiet, "unchanged", "Local", 1);
        Check(quiet.Updated == 0, $"unchanged: expected zero updates, got {quiet.Updated}.");

        var edited = dav.Calendar.Replace("SUMMARY:Local", "SUMMARY:Remote", StringComparison.Ordinal);
        TestAssert.That(edited != dav.Calendar, "Mixed441 remote: could not stage independent edit.");
        dav.Calendar = edited;
        dav.ETag = "\"v3\"";
        var remote = await Sync(quiet);
        Inspect(remote, "remote", "Remote", 1);
        TestAssert.That(failures.Count == 0, string.Join(Environment.NewLine, failures));
    }
}
