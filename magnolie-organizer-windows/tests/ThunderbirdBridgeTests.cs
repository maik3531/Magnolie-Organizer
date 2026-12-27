using System.Buffers.Binary;
using System.Net;
using System.Text;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ThunderbirdBridgeTests
{
    internal static async Task RunAsync()
    {
        await SynchronousStandardInputAsync();
        var readOnlyCalendar = await ReadOnlySourceAsync();
        var wrongChannel = new List<string>();
        foreach (var managed in new[] { false, true })
        {
            TestAssert.That(await SourceChannelAcceptedAsync(managed, managed, managed), "Matching sources rejected.");
            foreach (var (calendar, book) in new[] { (managed, !managed), (!managed, managed), (!managed, !managed) })
                if (await SourceChannelAcceptedAsync(managed, calendar, book))
                    wrongChannel.Add($"managed={managed}/calendar={calendar}/book={book}");
        }
        TestAssert.That(wrongChannel.Count == 0, "Thunderbird channel mismatch: " + string.Join(", ", wrongChannel));
        using var frame = new MemoryStream();
        await ThunderbirdBridge.WriteFrameAsync(frame, Encoding.UTF8.GetBytes("{\"ok\":true}"), 1024, default);
        frame.Position = 0;
        TestAssert.That(Encoding.UTF8.GetString(await ThunderbirdBridge.ReadFrameAsync(frame, 1024, default)) == "{\"ok\":true}", "Native message framing changed.");
        var header = new byte[4]; BinaryPrimitives.WriteUInt32LittleEndian(header, uint.MaxValue);
        using var oversized = new MemoryStream(header);
        await TestAssert.ThrowsAsync<InvalidDataException>(() => ThunderbirdBridge.ReadFrameAsync(oversized, 1024, default), "An oversized native frame was accepted.");
        using var truncated = new MemoryStream(new byte[] { 5, 0, 0, 0, 1 });
        await TestAssert.ThrowsAsync<EndOfStreamException>(() => ThunderbirdBridge.ReadFrameAsync(truncated, 1024, default), "A partial native frame was accepted.");
        TestAssert.That(NextcloudDavSelection.IsSupported("thunderbird-addressbook:profile:book", ["thunderbird-calendar:profile:calendar"]), "Thunderbird sources cannot be selected.");
        var directory = Path.Combine(Path.GetTempPath(), "magnolie-tb-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            var journal = new NextcloudSyncJournal(Path.Combine(directory, "journal"), new Protector());
            using (var readOnlyClient = ThunderbirdBridge.CreateClient(readOnlyCalendar, journal, new string('c', 64), "must-not-connect-" + Guid.NewGuid().ToString("N")))
            {
                var snapshots = 0;
                readOnlyClient.BeforeMutation = () => { snapshots++; return Task.CompletedTask; };
                await TestAssert.ThrowsAsync<InvalidOperationException>(() => readOnlyClient.UpdateAsync(new Uri(readOnlyCalendar.Href, "event.ics"), "\"v1\"", "text/calendar", "x", default), "Bound read-only calendar accepted native PUT.");
                await TestAssert.ThrowsAsync<InvalidOperationException>(() => readOnlyClient.DeleteAsync(new Uri(readOnlyCalendar.Href, "event.ics"), "\"v1\"", default), "Bound read-only calendar accepted native DELETE.");
                TestAssert.That(snapshots == 0, "Read-only mutation reached the native snapshot callback.");
            }
            var context = new NextcloudMailboxContext(new NextcloudMailboxSettings(true, false, "https://dav.example", "Thunderbird") { AccountType = "generic-dav" }, null);
            using var http = new HttpClient(new RelocatingHandler());
            using var client = new NextcloudDavClient(context, http, journal, new string('b', 64));
            var source = new NextcloudDavSource("thunderbird-addressbook:profile:book", "Google", "addressbook", new Uri("https://dav.example/book/"));
            var remote = new NextcloudCardDavRemote(client, source);
            var local = new JsonObject { ["uid"] = "local-uid", ["vorname"] = "Changed" };
            var created = await remote.CreateAsync("local-uid", local, default);
            TestAssert.That(created.Id == "https://dav.example/book/provider-id.vcf" && created.ETag == "\"provider-etag\"", "A provider-assigned contact path/ETag was lost.");
            var stored = created with { Data = new JsonObject { ["uid"] = "provider-uid", ["vorname"] = "Original" } };
            await remote.UpdateAsync(stored, "local-uid", local, default);
            TestAssert.That(local["uid"]?.GetValue<string>() == "local-uid", "The local contact identity was replaced by a provider UID.");
        }
        finally { Directory.Delete(directory, true); }
    }
    private static async Task<bool> SourceChannelAcceptedAsync(bool managed, bool managedCalendar, bool managedBook)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var name = "magnolie-source-channel-" + Guid.NewGuid().ToString("N");
        using var server = new System.IO.Pipes.NamedPipeServerStream(name, System.IO.Pipes.PipeDirection.InOut, 1,
            System.IO.Pipes.PipeTransmissionMode.Byte, System.IO.Pipes.PipeOptions.Asynchronous | System.IO.Pipes.PipeOptions.CurrentUserOnly);
        var calendar = "thunderbird-calendar:" + (managedCalendar ? "managed:" : "") + "profile:holidays";
        var book = "thunderbird-addressbook:" + (managedBook ? "managed:" : "") + "profile:book";
        var response = Task.Run(async () => {
            await server.WaitForConnectionAsync(timeout.Token);
            var request = JsonNode.Parse(await ThunderbirdBridge.ReadFrameAsync(server, 1024 * 1024, timeout.Token))!.AsObject();
            TestAssert.That(request["op"]!.GetValue<string>() == "sources", "Expected source discovery.");
            var reply = new JsonObject { ["id"] = request["id"]!.DeepClone(), ["version"] = 1, ["ok"] = true,
                ["sources"] = new JsonArray(
                    new JsonObject { ["uid"] = calendar, ["kind"] = "calendar", ["name"] = "Holidays", ["url"] = "https://dav.example/holidays/" },
                    new JsonObject { ["uid"] = book, ["kind"] = "addressbook", ["name"] = "Contacts", ["url"] = "https://dav.example/book/" }) };
            await ThunderbirdBridge.WriteFrameAsync(server, Encoding.UTF8.GetBytes(reply.ToJsonString()), 1024 * 1024, timeout.Token);
        });
        try
        {
            var sources = await ThunderbirdBridge.SourcesAsync(timeout.Token, managed: managed, testPipeName: name);
            TestAssert.That(sources.Count == 2 && sources[0].Uid == calendar && sources[1].Uid == book,
                $"Discovery changed Thunderbird sources (managed={managed}).");
            return true;
        }
        catch (InvalidDataException) when (managed != managedCalendar || managed != managedBook) { return false; }
        finally { await response; }
    }

    private static async Task<NextcloudDavSource> ReadOnlySourceAsync()
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var name = "magnolie-readonly-source-" + Guid.NewGuid().ToString("N");
        using var server = new System.IO.Pipes.NamedPipeServerStream(name, System.IO.Pipes.PipeDirection.InOut, 1,
            System.IO.Pipes.PipeTransmissionMode.Byte, System.IO.Pipes.PipeOptions.Asynchronous | System.IO.Pipes.PipeOptions.CurrentUserOnly);
        var response = Task.Run(async () => {
            await server.WaitForConnectionAsync(timeout.Token);
            var request = JsonNode.Parse(await ThunderbirdBridge.ReadFrameAsync(server, 1024 * 1024, timeout.Token))!.AsObject();
            TestAssert.That(request["op"]!.GetValue<string>() == "sources", "Calendar discovery used a mutating provider operation.");
            var reply = new JsonObject { ["id"] = request["id"]!.DeepClone(), ["version"] = 1, ["ok"] = true,
                ["sources"] = new JsonArray(new JsonObject { ["uid"] = "thunderbird-calendar:profile:holidays", ["kind"] = "calendar",
                    ["name"] = "Holidays", ["url"] = "https://dav.example/holidays/", ["tasks"] = true, ["readOnly"] = true }) };
            await ThunderbirdBridge.WriteFrameAsync(server, Encoding.UTF8.GetBytes(reply.ToJsonString()), 1024 * 1024, timeout.Token);
        });
        var sources = await ThunderbirdBridge.SourcesAsync(timeout.Token, testPipeName: name);
        await response;
        TestAssert.That(sources.Count == 1 && sources[0].ReadOnly && !sources[0].SupportsVTodo,
            "Native source projection lost read-only state or enabled writable task synchronization.");
        return sources[0];
    }
    private static async Task SynchronousStandardInputAsync()
    {
        var reply = Encoding.UTF8.GetBytes("{\"ok\":true}");
        using var framed = new MemoryStream();
        await ThunderbirdBridge.WriteFrameAsync(framed, reply, 1024, default);
        using var input = new BlockingInput(framed.ToArray());
        using var output = new ReplyTrigger(input);
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(3));
        var name = "magnolie-stdin-test-" + Guid.NewGuid().ToString("N");
        var host = ThunderbirdBridge.RunHostAsync(input, output, timeout.Token, testPipeName: name);
        using var pipe = new System.IO.Pipes.NamedPipeClientStream(".", name, System.IO.Pipes.PipeDirection.InOut,
            System.IO.Pipes.PipeOptions.Asynchronous);
        await pipe.ConnectAsync(1500, timeout.Token);
        await ThunderbirdBridge.WriteFrameAsync(pipe, Encoding.UTF8.GetBytes("{\"op\":\"status\"}"), 1024, timeout.Token);
        TestAssert.That((await ThunderbirdBridge.ReadFrameAsync(pipe, 1024, timeout.Token)).SequenceEqual(reply),
            "A blocking Windows-style stdin read prevented forwarding the request that produces the reply.");
        timeout.Cancel();
        await host;
    }
    private sealed class BlockingInput(byte[] bytes) : MemoryStream(bytes)
    {
        internal readonly ManualResetEventSlim Ready = new(false);
        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken token = default)
        {
            Ready.Wait(token);
            return ValueTask.FromResult(Read(buffer.Span));
        }
        protected override void Dispose(bool disposing) { if (disposing) Ready.Dispose(); base.Dispose(disposing); }
    }
    private sealed class ReplyTrigger(BlockingInput input) : MemoryStream
    {
        private int writes;
        public override ValueTask WriteAsync(ReadOnlyMemory<byte> bytes, CancellationToken token = default)
        {
            Write(bytes.Span);
            if (++writes == 2) input.Ready.Set();
            return ValueTask.CompletedTask;
        }
    }
    private sealed class RelocatingHandler : HttpMessageHandler
    {
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            TestAssert.That(request.Headers.Authorization is null, "Credentials crossed the Thunderbird transport.");
            if (request.Headers.Contains("If-Match"))
                TestAssert.That((await request.Content!.ReadAsStringAsync(token)).Contains("UID:provider-uid\r\n"), "Updating a Google contact changed its remote UID.");
            var response = new HttpResponseMessage(HttpStatusCode.Created)
            { Content = new StringContent("BEGIN:VCARD\r\nVERSION:3.0\r\nUID:provider-uid\r\nFN:Changed\r\nEND:VCARD\r\n") };
            response.Headers.ETag = new System.Net.Http.Headers.EntityTagHeaderValue("\"provider-etag\"");
            response.Content.Headers.ContentLocation = new Uri("https://dav.example/book/provider-id.vcf");
            return response;
        }
    }
    private sealed class Protector : ISecretProtector
    {
        public byte[] Protect(byte[] value) => value.Select(item => (byte)(item ^ 0x5a)).ToArray();
        public byte[] Unprotect(byte[] value) => Protect(value);
    }
}
