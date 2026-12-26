using System.Diagnostics;

namespace MagnolieOrganizer.Windows;

// Only the synthetic event scenarios attach this observer. No paths, identifiers,
// frames, exception text or source data. Never take a service lock or do I/O
// in the observed callbacks. Print one bounded snapshot on leaving the wait.
internal sealed class AutomaticEventTrace
{
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly Queue<(long Ms, string Step)> steps = new(64);
    private int dropped;
    private int checks;
    private long lastCheckMs = -1;

    internal AutomaticEventTrace(TelefonCoordinator coordinator, TelefonConnection connection)
    {
        coordinator.EventTrace = this;
        connection.EventTrace = this;
    }

    internal void Mark(string step)
    {
        lock (steps)
        {
            if (steps.Count == 64) { steps.Dequeue(); dropped++; }
            steps.Enqueue((clock.ElapsedMilliseconds, step));
        }
    }

    // Frequent successful ownership checks show progress inside a long stage
    // without adding a timer, invoking another check or filling the queue.
    internal void Checked()
    {
        lock (steps) { checks++; lastCheckMs = clock.ElapsedMilliseconds; }
    }

    internal sealed class WaitReport(AutomaticEventTrace trace, Stopwatch elapsed,
        CancellationToken outer, CancellationToken deadline) : IDisposable
    {
        public void Dispose() => trace.Report(elapsed.ElapsedMilliseconds, outer.IsCancellationRequested, deadline.IsCancellationRequested);
    }

    private void Report(long elapsedMs, bool outerCancelled, bool deadlineCancelled)
    {
        string line;
        lock (steps)
        {
            line = $"Media events 937: elapsed_ms={elapsedMs} outer_cancel={outerCancelled} " +
                $"image_checks={checks} last_check_ms={lastCheckMs} " +
                $"wait_cancel={deadlineCancelled} dropped={dropped} steps_ms=" +
                string.Join(",", steps.Select(s => $"{s.Ms}:{s.Step}"));
        }
        Console.WriteLine(line);
    }
}

internal sealed partial class TelefonCoordinator
{
    internal volatile AutomaticEventTrace? EventTrace;
    partial void TraceAutomaticStep(string step) => EventTrace?.Mark(step);
}

internal sealed partial class TelefonConnection
{
    internal volatile AutomaticEventTrace? EventTrace;
    partial void TraceImageStep(string step) => EventTrace?.Mark(step);
    partial void TraceImageCheck() => EventTrace?.Checked();
}
