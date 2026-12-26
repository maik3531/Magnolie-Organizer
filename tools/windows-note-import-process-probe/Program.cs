using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;

// Test-only executable for #917's process owner.  It loads no Organizer code,
// opens no GUI and only starts another copy of this exact probe executable.
internal static class Program
{
    private const string Schema = "magnolie.note-import-process-probe.v1";

    private static async Task<int> Main(string[] args)
    {
        if (!OperatingSystem.IsWindows() || args.Length != 2 ||
            args[0] != "--note-import-package-check" || !Path.IsPathFullyQualified(args[1]))
            return 2;

        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            var requestPath = Path.GetFullPath(args[1]);
            using var request = JsonDocument.Parse(await File.ReadAllTextAsync(requestPath, Encoding.UTF8));
            var root = request.RootElement;
            var run = root.GetProperty("runId").GetString();
            var mode = root.GetProperty("mode").GetString();
            if (root.GetProperty("schema").GetString() != Schema ||
                !Guid.TryParseExact(run, "D", out _) || mode is not ("exit17" or "timeout" or "child"))
                return 2;

            var directory = Path.GetDirectoryName(requestPath)!;
            using var process = Process.GetCurrentProcess();
            var receipt = new
            {
                schema = Schema,
                runId = run,
                mode,
                processId = process.Id,
                processStartUtc = process.StartTime.ToUniversalTime().ToString("O", CultureInfo.InvariantCulture),
                requestPath,
                executablePath = Environment.ProcessPath,
                payload = root.GetProperty("payload").GetString()
            };
            Console.WriteLine("NOTE_IMPORT_OWNER_PROBE " + JsonSerializer.Serialize(receipt));
            Console.WriteLine("Grüße Łódź – eigene Prozessprüfung");
            Console.Out.Flush();
            // This is the parent's readiness signal for the holding child:
            // publish it only after all startup output has been written.
            WriteNew(Path.Combine(directory, "probe-parent.json"), receipt);

            if (mode == "exit17") return 17;
            if (mode == "timeout")
            {
                await Task.Delay(TimeSpan.FromMinutes(5));
                return 99; // A successful timeout test must end us before this.
            }

            var childDirectory = Path.Combine(directory, "Eigenes Kind Ünicode");
            if (Directory.Exists(childDirectory) || File.Exists(childDirectory)) return 3;
            Directory.CreateDirectory(childDirectory);
            var childRequest = Path.Combine(childDirectory, "request child.json");
            WriteNew(childRequest, new { schema = Schema, runId = run, mode = "timeout", payload = "child" });
            var start = new ProcessStartInfo(Environment.ProcessPath
                ?? throw new InvalidOperationException("Probe executable path is missing."))
            {
                UseShellExecute = false,
                WorkingDirectory = directory
            };
            start.ArgumentList.Add("--note-import-package-check");
            start.ArgumentList.Add(childRequest);
            using var child = Process.Start(start)
                ?? throw new InvalidOperationException("Own probe child did not start.");
            var watch = Stopwatch.StartNew();
            while (watch.Elapsed < TimeSpan.FromSeconds(15))
            {
                if (child.HasExited) return 4;
                if (File.Exists(Path.Combine(childDirectory, "probe-parent.json")))
                {
                    Console.WriteLine("NOTE_IMPORT_OWNER_CHILD_READY " + child.Id);
                    Console.Out.Flush();
                    return 0; // Intentionally leave our own child alive for the job.
                }
                await Task.Delay(25);
            }
            return 5;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine("PROCESS_PROBE_ERROR " + error.GetType().Name + ": " + error.Message);
            Console.Error.Flush();
            return 6;
        }
    }

    private static void WriteNew(string path, object value)
    {
        var staging = path + ".writing";
        var bytes = JsonSerializer.SerializeToUtf8Bytes(value);
        using (var stream = new FileStream(staging, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            stream.Write(bytes);
            stream.Flush(flushToDisk: true);
        }
        File.Move(staging, path, overwrite: false);
    }
}
