using System.Text.Json;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ScotlandNativeOdsTests
{
    internal static Task RunAsync()
    {
        string RequiredEnv(string name) => Environment.GetEnvironmentVariable(name)
            ?? throw new InvalidOperationException("Missing " + name);
        using var data = JsonDocument.Parse(File.ReadAllText(RequiredEnv("MAGNOLIE_ODS_SCOTLAND_FIXTURE")));
        var cases = data.RootElement.GetProperty("cases");
        TestAssert.That(data.RootElement.GetProperty("schemaVersion").GetInt32() == 1
            && cases.GetArrayLength() == 20, "Incomplete Scotland fixture.");
        var output = RequiredEnv("MAGNOLIE_ODS_SCOTLAND_OUTPUT");
        if (Directory.Exists(output)) throw new InvalidOperationException("Expected fresh output directory.");
        Directory.CreateDirectory(output);
        int i = 0;
        foreach (var item in cases.EnumerateArray())
        {
            var bytes = DocumentExportService.CreateTimeSpreadsheet(item.GetProperty("sheet"));
            File.WriteAllBytes(Path.Combine(output, $"case-{i++:00}.ods"), bytes);
        }
        Console.WriteLine("Actual C# ODS writer emitted 20 archives.");
        return Task.CompletedTask;
    }
}
