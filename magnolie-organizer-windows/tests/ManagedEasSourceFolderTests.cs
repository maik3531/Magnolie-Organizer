using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ManagedEasSourceFolderTests
{
    private const string Profile = "11111111-1111-4111-8111-111111111111";
    private const string Ticket = "22222222-2222-4222-8222-222222222222";
    private static JsonObject Row() => new()
    {
        ["protocol"] = 1, ["version"] = 1, ["account_id"] = "a1", ["folder_id"] = "f1", ["kind"] = "contacts", ["name"] = "Synthetic contacts",
        ["source_identity"] = new string('b', 64), ["revision"] = new string('c', 64), ["selected"] = false, ["target_id"] = null,
        ["provider_sync_confirmed"] = false
    };
    private static JsonObject List() => new()
    {
        ["id"] = new string('a', 32), ["ok"] = true, ["protocol"] = 1, ["version"] = 1, ["profile_id"] = Profile,
        ["complete"] = true, ["folders"] = new JsonArray(Row())
    };
    private static JsonObject Report(string state)
    {
        var row = Row(); row.Remove("name");
        row["id"] = new string('a', 32); row["ok"] = true; row["profile_id"] = Profile; row["state"] = state;
        if (state == "prepared") row["token"] = Ticket;
        if (state == "selected") { row["selected"] = true; row["target_id"] = "native-target"; row["revision"] = new string('d', 64); }
        return row;
    }

    private static async Task CheckLocalCacheAsync()
    {
        var initial = ManagedEasSourceFolderContract.ReadList(List()).Single();
        var ready = ManagedEasSourceFolderContract.ReadSelected(Report("selected"), initial);
        var prepared = Report("prepared"); prepared["selected"] = true;
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadPrepared(prepared, initial), "Selection changed at same revision.");
        prepared["revision"] = ready.Revision; prepared["target_id"] = "other";
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadPrepared(prepared, ready), "Target changed at same revision.");
        var stale = Report("selected"); stale["revision"] = initial.Revision;
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadSelected(stale, initial), "First selection reused revision.");
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadSelected(stale, ready), "Existing target changed revision.");
        TestAssert.That(ManagedEasSourceFolderContract.ReadSelected(Report("selected"), ready) == ready, "Stable selection rejected.");
        stale["state"] = "current";
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadCurrent(stale, initial), "Contradictory inspect accepted.");
        stale["revision"] = ready.Revision;
        TestAssert.That(ManagedEasSourceFolderContract.ReadCurrent(stale, initial) == ready, "Inspect lost a real transition.");

        foreach (var kind in new[] { "contacts", "calendars" })
        {
            var chosen = ready with { Kind = kind };
            await Probe(chosen);
            await Probe(chosen with { Selected = false, TargetId = null }, "unready");
            await Probe(chosen with { TargetId = null }, "unready");
            await Probe(chosen, "callback");
            for (var step = 0; step <= 5; step++) await Probe(chosen, "cancel", step);
            foreach (var step in new[] { 1, 2, 4, 5 })
            {
                foreach (var field in new[] { "profile_id", "account_id", "folder_id", "kind", "source_identity", "revision", "target_id", "selected" })
                    await Probe(chosen, field, step);
                if (step is 1 or 4)
                    foreach (var fault in new[] { "missing", "ambiguous", "incomplete" }) await Probe(chosen, fault, step);
            }
        }

        static async Task Probe(ManagedEasSourceFolder source, string fault = "", int at = -1)
        {
            using var stop = new CancellationTokenSource();
            int step = 0, reads = 0;
            void Advance(CancellationToken token)
            {
                TestAssert.That(token == stop.Token && !token.IsCancellationRequested, "Wrong or cancelled cache token.");
                if (++step == at && fault == "cancel") stop.Cancel();
            }
            var client = new ManagedEasSourceFolderClient((request, token) =>
            {
                Advance(token);
                var list = step is 1 or 4;
                TestAssert.That(request["op"]!.GetValue<string>() == (list ? "eas-source-list" : "eas-source-inspect") &&
                    (list ? request.Count == 1 : request.Count == 3 && request["account_id"]!.GetValue<string>() == "a1" &&
                    request["folder_id"]!.GetValue<string>() == "f1"), "Unexpected cache request.");
                var body = list ? List() : Report("current");
                var row = list ? body["folders"]![0]!.AsObject() : body;
                row["kind"] = source.Kind; row["selected"] = true; row["target_id"] = "native-target"; row["revision"] = new string('d', 64);
                var change = at == step ? fault : "";
                if (list)
                {
                    row["name"] = "Renamed";
                    var other = row.DeepClone().AsObject();
                    other["account_id"] = "a2"; other["source_identity"] = new string('e', 64);
                    if (change != "ambiguous") other["target_id"] = "second";
                    var rows = body["folders"]!.AsArray();
                    rows.Insert(0, other);
                    if (change == "missing") rows.RemoveAt(1);
                    if (change == "incomplete") body["complete"] = false;
                }
                switch (change)
                {
                    case "profile_id": body[change] = Ticket; break;
                    case "kind": row[change] = source.Kind == "contacts" ? "calendars" : "contacts"; break;
                    case "source_identity": case "revision": row[change] = new string('f', 64); break;
                    case "selected": row[change] = false; row["target_id"] = null; row["revision"] = new string('f', 64); break;
                    case "account_id": case "folder_id": case "target_id": row[change] = "other"; break;
                }
                return Task.FromResult(body);
            });
            Task<int> Run() => client.ReadLocalCacheAsync<int>(source, async (bound, token) =>
            {
                Advance(token); reads++;
                TestAssert.That(step == 3 && bound == source, "Cache read before validation or wrong source.");
                await Task.Yield();
                return (fault == "callback" ? bound with { AccountId = "a2" } : bound, 42);
            }, stop.Token);
            if (fault == "cancel")
            {
                if (at == 0) stop.Cancel();
                await TestAssert.ThrowsAsync<OperationCanceledException>(() => Run(), "Ignored cancellation at " + at);
            }
            else if (fault != "") await TestAssert.ThrowsAsync<InvalidDataException>(() => Run(), $"Accepted {fault} at {at}.");
            else TestAssert.That(await Run() == 42, "Cache value lost.");
            var expected = fault == "unready" ? 0 : at < 0 ? 5 : at;
            TestAssert.That(step == expected && reads == (expected >= 3 ? 1 : 0), $"Unexpected cache sequence: {fault} at {at}.");
        }
    }

    internal static async Task RunAsync()
    {
        await CheckLocalCacheAsync();
        var source = ManagedEasSourceFolderContract.ReadList(List()).Single();
        TestAssert.That(source.Uid == $"managed-eas:{Profile}:{new string('b', 64)}" && !source.Selected && source.TargetId is null,
            "Discovered EAS folder was misrepresented as a DAV or ready data source.");
        var prepared = ManagedEasSourceFolderContract.ReadPrepared(Report("prepared"), source);
        TestAssert.That(prepared.Token == Ticket && ManagedEasSourceFolderContract.ReadCurrent(Report("current"), source).Uid == source.Uid,
            "Prepared/current EAS source identity changed.");
        var selected = ManagedEasSourceFolderContract.ReadSelected(Report("selected"), source);
        TestAssert.That(selected.Selected && selected.TargetId == "native-target" && selected.Uid == source.Uid,
            "Folder materialization redefined its remote source identity.");

        foreach (var field in new[] { "profile_id", "account_id", "folder_id", "kind", "source_identity", "revision", "provider_sync_confirmed", "state", "token", "extra" })
        {
            var value = Report("prepared");
            if (field == "profile_id") value[field] = "33333333-3333-4333-8333-333333333333";
            else if (field == "provider_sync_confirmed") value[field] = true;
            else if (field == "source_identity" || field == "revision") value[field] = new string('f', 64);
            else if (field == "token") value[field] = "not-a-ticket";
            else value[field] = "other";
            TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadPrepared(value, source), "Rejected source property was accepted: " + field);
        }
        foreach (var field in new[] { "complete", "duplicate", "provider_sync_confirmed", "target_id", "kind", "name", "extra" })
        {
            var value = List(); var row = value["folders"]![0]!.AsObject();
            if (field == "complete") value[field] = false;
            else if (field == "duplicate") value["folders"]!.AsArray().Add(row.DeepClone());
            else if (field == "provider_sync_confirmed") row[field] = true;
            else if (field == "target_id") row[field] = "orphan-target";
            else if (field == "name") row[field] = "Malformed\uD800";
            else row[field] = "unsupported";
            TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadList(value), "Invalid EAS source catalog was accepted: " + field);
        }
        var missingTarget = Report("selected"); missingTarget["target_id"] = null;
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadSelected(missingTarget, source), "Missing native target was accepted.");
        var replacement = Report("selected"); replacement["target_id"] = "replacement";
        TestAssert.Throws<InvalidDataException>(() => ManagedEasSourceFolderContract.ReadSelected(replacement, selected), "An existing target was silently replaced.");

        var calls = new List<JsonObject>();
        var client = new ManagedEasSourceFolderClient((request, token) =>
        {
            token.ThrowIfCancellationRequested(); calls.Add(request.DeepClone().AsObject());
            var response = request["op"]!.GetValue<string>() switch
            {
                "eas-source-list" => List(), "eas-source-inspect" => Report("current"), "eas-source-prepare" => Report("prepared"),
                "eas-source-enable" => Report("selected"), _ => throw new InvalidDataException()
            };
            return Task.FromResult(response);
        });
        var read = (await client.ReadAsync(CancellationToken.None)).Single();
        await client.InspectAsync(read, CancellationToken.None);
        var ticket = await client.PrepareAsync(read, CancellationToken.None);
        await client.EnableAsync(ticket, CancellationToken.None);
        TestAssert.That(calls.Count == 4 && calls[0].Count == 1 && calls[1]["account_id"]!.GetValue<string>() == "a1" &&
            calls[1]["folder_id"]!.GetValue<string>() == "f1" && calls[3]["token"]!.GetValue<string>() == Ticket &&
            calls[3]["revision"]!.GetValue<string>() == source.Revision && calls.All(call => !call.ContainsKey("password")),
            "Native EAS source setup requests lost scope or transmitted credentials.");
    }
}
