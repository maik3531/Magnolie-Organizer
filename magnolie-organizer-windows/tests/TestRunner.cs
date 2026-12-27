using System.Diagnostics;

namespace MagnolieOrganizer.Windows.Tests;

internal sealed class TestRunner
{
    private readonly List<(string Name, Func<Task> Test)> tests = new();

    internal void Add(string name, Func<Task> test) => tests.Add((name, test));

    internal async Task<int> RunAsync(string? filter = null, IReadOnlyList<string>? exactNames = null)
    {
        var selected = tests;
        if (exactNames is not null)
        {
            var names = exactNames.ToHashSet(StringComparer.Ordinal);
            if (filter is not null || names.Count == 0 || names.Count != exactNames.Count ||
                names.Any(string.IsNullOrWhiteSpace) ||
                names.Any(name => tests.Count(test => test.Name == name) != 1))
            {
                Console.Error.WriteLine("--only requires unique, exact CoreTests group names from this platform.");
                return 2;
            }
            selected = tests.Where(test => names.Contains(test.Name)).ToList();
        }
        else if (!string.IsNullOrWhiteSpace(filter))
        {
            selected = tests.Where(test => test.Name.Contains(filter, StringComparison.OrdinalIgnoreCase)).ToList();
        }
        if (selected.Count == 0) throw new InvalidOperationException($"Keine Testgruppe entspricht '{filter}'.");
        var failed = 0;
        Console.WriteLine(exactNames is null
            ? $"Magnolie CoreTests: {selected.Count} Gruppen"
            : $"TARGETED CoreTests --only START groups={selected.Count} (Teilprüfung)");
        foreach (var (name, test) in selected)
        {
            var watch = Stopwatch.StartNew();
            try
            {
                await test();
                Console.WriteLine($"  OK     {name} ({watch.Elapsed.TotalSeconds:F2} s)");
            }
            catch (Exception error)
            {
                failed++;
                Console.Error.WriteLine($"  FEHLER {name} ({watch.Elapsed.TotalSeconds:F2} s)\n         {error}");
            }
        }
        Console.WriteLine(exactNames is null
            ? $"CoreTests: {selected.Count - failed}/{selected.Count} Gruppen bestanden."
            : $"TARGETED CoreTests --only END passed={selected.Count - failed} total={selected.Count} failed={failed} (Teilprüfung)");
        return failed == 0 ? 0 : 1;
    }
}

internal static class TestAssert
{
    internal static void That(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    internal static async Task ThrowsAsync<T>(Func<Task> action, string message) where T : Exception
    {
        try { await action(); }
        catch (T) { return; }
        throw new InvalidOperationException(message);
    }

    internal static void Throws<T>(Action action, string message) where T : Exception
    {
        try { action(); }
        catch (T) { return; }
        throw new InvalidOperationException(message);
    }
}

internal static class TestSource
{
    // An explicit canonical checkout takes precedence over CWD and build-output ancestry.
    internal static string Root(string marker)
    {
        var canonical = Environment.GetEnvironmentVariable("MAGNOLIE_TEST_SOURCE_ROOT");
        var starts = string.IsNullOrWhiteSpace(canonical)
            ? new[] { Directory.GetCurrentDirectory(), AppContext.BaseDirectory }
            : new[] { canonical };
        foreach (var start in starts)
            for (DirectoryInfo? directory = new(Path.GetFullPath(start)); directory is not null; directory = directory.Parent)
                if (File.Exists(Path.Combine(directory.FullName, marker))) return directory.FullName;
        throw new DirectoryNotFoundException($"Test source root containing '{marker}' not found from {string.Join(", ", starts)}.");
    }
}
