using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

// Refs #917. Opt-in acceptance of the installed payload, never a source test.
// The external runner owns installation, process boundaries and the final verdict.
internal static partial class NoteImportPackageCheck
{
    internal const string Capability = "magnolie.note-import-package-check.capability.v1";
    private const string RequestSchema = "magnolie.note-import-package-check.request.v1";
    private const string RunSchema = "magnolie.note-import-package-check.run.v1";
    private const string ReportSchema = "magnolie.note-import-package-check.phase.v1";
    private static readonly string[] Cases = ["empty-forward", "empty-reverse", "existing-left", "existing-right"];
    private static readonly UTF8Encoding Utf8 = new(false, true);
    private static readonly JsonSerializerOptions ReportOptions = new() { WriteIndented = true };
    private sealed class Blocked(string message) : Exception(message);
    private sealed record Request(string RunId, string CaseId, string Phase, string RunRoot,
        string CaseRoot, string ProfileRoot, string ExeHash, string AssemblyHash, string WebHash, int Timeout);

    internal static int Run(string requestPath)
    {
        JsonObject? report = null;
        string? output = null;
        try
        {
            var request = ReadRequest(requestPath);
            output = Path.Combine(request.CaseRoot, request.Phase + ".json");
            Require(!Path.Exists(output), "A phase report already exists; start a fresh run.");
            using var process = Process.GetCurrentProcess();
            report = new JsonObject
            {
                ["schema"] = ReportSchema, ["capability"] = Capability, ["runId"] = request.RunId, ["caseId"] = request.CaseId,
                ["phase"] = request.Phase, ["status"] = "FAIL", ["processId"] = Environment.ProcessId,
                ["sessionId"] = process.SessionId,
                ["processStartUtc"] = process.StartTime.ToUniversalTime().ToString("O"),
                ["startedUtc"] = DateTimeOffset.UtcNow.ToString("O"), ["finishedUtc"] = "",
                ["executablePath"] = Environment.ProcessPath ?? "", ["executableSha256"] = "",
                ["assemblySha256"] = "", ["webSha256"] = "", ["profileRoot"] = request.ProfileRoot,
                ["beforeNotes"] = new JsonArray(), ["notes"] = new JsonArray(), ["importedRows"] = new JsonArray(),
                ["nativePickerSeen"] = false, ["nativePickerCount"] = 0, ["nativeImportObserved"] = false,
                ["nativeImportCommandCount"] = 0, ["save"] = null,
                ["normalCloseRequested"] = false, ["normalCloseCompleted"] = false,
                ["beendenBereitObserved"] = false, ["dataSha256"] = ""
            };
            if (!OperatingSystem.IsWindows() || !Environment.UserInteractive || process.SessionId == 0 || !InteractiveDesktop())
                throw new Blocked("An interactive Windows input desktop is required.");
            CheckPayload(request, report);
            var fixture = Path.Combine(request.CaseRoot, "input.csv");
            CheckNoReparsePoints(fixture);
            var expectedCsv = "Titel;Text\r\n" + (request.CaseId is "empty-reverse" or "existing-left"
                ? "A;B|C\r\nA|B;C\r\nA;B|C\r\n" : "A|B;C\r\nA;B|C\r\nA|B;C\r\n");
            Require(File.ReadAllBytes(fixture).SequenceEqual(Utf8.GetBytes(expectedCsv)), "The CSV fixture differs from the case contract.");
            report["fixtureSha256"] = FileHash(fixture);
            using var claim = new FileStream(Path.Combine(request.CaseRoot, ".native-" + request.Phase + ".lock"),
                FileMode.CreateNew, FileAccess.Write, FileShare.None);
            var paths = new WindowsPaths(request.ProfileRoot);
            Require(!paths.IsDefaultUserProfile, "The installed user's profile is not a test profile.");
            JsonObject? imported = null;
            if (request.Phase == "import") PrepareProfile(request, paths);
            else
            {
                CheckNoReparsePoints(paths.Data);
                imported = ReadObject(Path.Combine(request.CaseRoot, "import.json"), 131072);
                foreach (var key in new[] { "schema", "runId", "caseId", "executablePath", "executableSha256", "assemblySha256", "webSha256", "profileRoot", "fixtureSha256" })
                    Require(JsonNode.DeepEquals(imported[key], report[key]), "The import report belongs to a different run or payload: " + key);
                Require(Text(imported, "phase") == "import" && Text(imported, "status") == "PASS" &&
                    imported["normalCloseCompleted"]?.GetValue<bool>() == true, "A successful, normally closed import phase is required.");
                Require(Text(imported, "processStartUtc") != Text(report, "processStartUtc"), "Reopen requires a new operating-system process.");
                Require(FileHash(paths.Data) == Text(imported, "dataSha256"), "The saved profile changed between processes.");
            }
            using var lease = ProfileLease.Acquire(paths.Root);
            report["beforeNotes"] = Notes(ReadObject(paths.Data, 4 * 1024 * 1024)["notizen"]);
            Require(JsonNode.DeepEquals(report["beforeNotes"], request.Phase == "import" ? InitialNotes(request) : imported!["notes"]),
                "Unexpected initial notes in the isolated profile.");
            RunGui(request, paths, report, imported);
            CheckPayload(request, report);
            Require(FileHash(fixture) == Text(report, "fixtureSha256"), "The selected CSV changed during the phase.");
            report["dataSha256"] = FileHash(paths.Data);
            var onDisk = Notes(ReadObject(paths.Data, 4 * 1024 * 1024)["notizen"]);
            Require(JsonNode.DeepEquals(onDisk, report["notes"]), "The closed profile differs from the observed notes.");
            Require(report["normalCloseRequested"]?.GetValue<bool>() == true && report["normalCloseCompleted"]?.GetValue<bool>() == true &&
                report["beendenBereitObserved"]?.GetValue<bool>() == true, "Normal application shutdown was not observed.");
            report["status"] = "PASS";
        }
        catch (Exception error)
        {
            if (report is not null)
            {
                report["status"] = error is Blocked ? "BLOCKED" : "FAIL";
                report["error"] = error.GetType().Name + ": " + error.Message;
            }
            Console.Error.WriteLine("Note import package check: " + error.Message);
        }
        if (report is null || output is null) return 1;
        report["finishedUtc"] = DateTimeOffset.UtcNow.ToString("O");
        try { WriteExclusive(output, report); }
        catch (Exception error) { Console.Error.WriteLine("Cannot create phase report: " + error.Message); return 1; }
        return Text(report, "status") switch { "PASS" => 0, "BLOCKED" => 2, _ => 1 };
    }

    private static Request ReadRequest(string path)
    {
        Require(Path.IsPathFullyQualified(path), "An absolute request path is required.");
        CheckNoReparsePoints(path);
        var value = ReadObject(path, 32768);
        Require(Text(value, "schema") == RequestSchema, "Unknown request schema.");
        var runId = Text(value, "runId");
        Require(Guid.TryParseExact(runId, "D", out var run) && run.ToString("D") == runId, "A canonical run UUID is required.");
        var caseId = Text(value, "caseId"); var phase = Text(value, "phase");
        Require(Cases.Contains(caseId) && phase is "import" or "reopen", "Unknown case or phase.");
        var root = Text(value, "runRoot");
        Require(Path.IsPathFullyQualified(root) && Directory.Exists(root), "An existing absolute run directory is required.");
        root = Path.TrimEndingDirectorySeparator(Path.GetFullPath(root));
        CheckNoReparsePoints(root);
        var marker = ReadObject(Path.Combine(root, "run.json"), 4096);
        Require(Text(marker, "schema") == RunSchema && Text(marker, "runId") == runId, "The run marker does not match.");
        var caseRoot = Path.Combine(root, "cases", caseId);
        Require(string.Equals(Path.GetDirectoryName(Path.GetFullPath(path)), caseRoot, StringComparison.OrdinalIgnoreCase),
            "The request must be inside its run case directory.");
        var timeout = value["timeoutSeconds"]?.GetValue<int>() ?? 0;
        Require(timeout is >= 30 and <= 180, "The phase timeout must be between 30 and 180 seconds.");
        string Hash(string key)
        {
            var hash = Text(value, key);
            Require(hash.Length == 64 && hash.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f'), "Invalid expected payload hash: " + key);
            return hash;
        }
        return new(runId, caseId, phase, root, caseRoot, Path.Combine(caseRoot, "profile"),
            Hash("expectedExeSha256"), Hash("expectedAssemblySha256"), Hash("expectedWebSha256"), timeout);
    }

    private static void CheckPayload(Request request, JsonObject report)
    {
        var exe = Environment.ProcessPath ?? throw new InvalidOperationException("The executable path is unavailable.");
        var assembly = typeof(Program).Assembly.Location;
        var web = Path.Combine(AppContext.BaseDirectory, "web", "anwendung.js");
        Require(Path.GetExtension(exe).Equals(".exe", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(Path.GetDirectoryName(exe), Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory), StringComparison.OrdinalIgnoreCase),
            "Run the installed application executable, not a dotnet host.");
        foreach (var path in new[] { exe, assembly, web }) CheckNoReparsePoints(path);
        var exeHash = FileHash(exe); var assemblyHash = FileHash(assembly); var webHash = FileHash(web);
        report["executableSha256"] = exeHash; report["assemblySha256"] = assemblyHash; report["webSha256"] = webHash;
        Require(exeHash == request.ExeHash && assemblyHash == request.AssemblyHash && webHash == request.WebHash,
            "The running installed payload does not match the candidate hashes.");
    }

    private static void PrepareProfile(Request request, WindowsPaths paths)
    {
        Require(!Path.Exists(paths.Root), "The import profile must not already exist.");
        Directory.CreateDirectory(paths.Root);
        CheckNoReparsePoints(paths.Root);
        var data = new JsonObject
        {
            ["version"] = 6, ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(),
            ["kontakte"] = new JsonArray(), ["notizen"] = InitialNotes(request),
            ["einstellungen"] = new JsonObject
            {
                ["sync"] = new JsonObject { ["beimStart"] = false, ["kalenderUids"] = new JsonArray(), ["adressbuchUid"] = "" },
                ["update"] = new JsonObject { ["automatisch"] = false },
                ["erinnerung"] = new JsonObject { ["an"] = false, ["wecken"] = false },
                ["allgemein"] = new JsonObject { ["wetter"] = false, ["handbuchHinweisGezeigt"] = true,
                    ["wiederherstellungsintervall"] = "manual", ["kontaktErsteinrichtungVersion"] = 1 }
            }
        };
        WriteExclusive(paths.Data, data);
        new TraySettingsService(paths.TraySettings).Save(new TraySettings(Aktiv: false, Autostart: false,
            SchliessenInTray: false, StartMinimiert: false, Oeffnen: "centered", TelefonWlanVerbinden: false));
    }

    private static JsonArray InitialNotes(Request request) => request.CaseId.StartsWith("existing-", StringComparison.Ordinal)
        ? new JsonArray(new JsonObject { ["id"] = "note-import-917-" + request.RunId + "-" + request.CaseId,
            ["titel"] = request.CaseId == "existing-left" ? "A|B" : "A", ["text"] = request.CaseId == "existing-left" ? "C" : "B|C" })
        : new JsonArray();

    private static JsonArray Notes(JsonNode? value)
    {
        Require(value is JsonArray, "The notes collection is missing.");
        return new JsonArray(value!.AsArray().Select(node =>
        {
            var note = node?.AsObject() ?? throw new InvalidDataException("Invalid note.");
            return (JsonNode)new JsonObject { ["id"] = Text(note, "id"), ["titel"] = Text(note, "titel"), ["text"] = Text(note, "text") };
        }).OrderBy(note => note["id"]!.GetValue<string>(), StringComparer.Ordinal).ToArray());
    }

    private static void CheckNotes(Request request, JsonArray notes)
    {
        Require(notes.Count == 2, "Exactly two distinct notes must survive the import.");
        Require(notes.All(n => n is JsonObject && Text(n.AsObject(), "id").Length > 0) &&
            notes.Select(n => Text(n!.AsObject(), "id")).Distinct(StringComparer.Ordinal).Count() == 2, "The two notes need distinct nonempty IDs.");
        Require(notes.Any(n => Text(n!.AsObject(), "titel") == "A|B" && Text(n.AsObject(), "text") == "C") &&
            notes.Any(n => Text(n!.AsObject(), "titel") == "A" && Text(n.AsObject(), "text") == "B|C"), "The title/text field boundaries were not preserved.");
        foreach (var previous in InitialNotes(request))
            Require(notes.Any(n => JsonNode.DeepEquals(n, previous)), "The pre-existing note ID or content changed.");
    }

    private static JsonObject ReadObject(string path, int maximum)
    {
        CheckNoReparsePoints(path);
        var info = new FileInfo(path);
        Require(info.Exists && info.Length <= maximum, "Missing or oversized evidence/input file: " + Path.GetFileName(path));
        return JsonNode.Parse(File.ReadAllText(path, Utf8))?.AsObject() ?? throw new InvalidDataException("Expected a JSON object.");
    }
    private static string Text(JsonObject value, string key) => value[key]?.GetValue<string>() ?? "";
    private static string HashText(string value) => Convert.ToHexString(SHA256.HashData(Utf8.GetBytes(value))).ToLowerInvariant();
    private static string FileHash(string path) { using var stream = File.OpenRead(path); return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant(); }
    private static void Require(bool value, string message) { if (!value) throw new InvalidDataException(message); }
    private static void WriteExclusive(string path, JsonObject value)
        => WriteExclusiveBytes(path, Utf8.GetBytes(value.ToJsonString(ReportOptions) + "\n"));
    private static void WriteExclusiveBytes(string path, byte[] bytes)
    {
        CheckNoReparsePoints(Path.GetDirectoryName(path)!);
        using var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        stream.Write(bytes); stream.Flush(true);
    }
    private static void CheckNoReparsePoints(string path)
    {
        for (string? current = Path.GetFullPath(path); current is not null; current = Path.GetDirectoryName(current))
            if (Path.Exists(current)) Require((File.GetAttributes(current) & FileAttributes.ReparsePoint) == 0,
                "Reparse points are not permitted in package-check paths.");
    }
}
