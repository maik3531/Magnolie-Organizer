namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileAutomaticSignalTests
{
    internal static async Task RunAsync()
    {
        var signal = new NativeMediaAutomaticSignal();
        TestAssert.That(!await signal.WaitAsync(0, CancellationToken.None), "An idle loop woke without a hint.");
        Parallel.For(0, 1000, _ => signal.Signal());
        TestAssert.That(await signal.WaitAsync(0, CancellationToken.None) &&
            !await signal.WaitAsync(0, CancellationToken.None), "Repeated events were not coalesced to one wake-up.");
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var waiting = signal.WaitAsync(30_000, limit.Token);
        signal.Signal();
        TestAssert.That(await waiting, "A real hint did not interrupt the pending interval wait.");
        using var canceled = new CancellationTokenSource();
        var stopping = signal.WaitAsync(30_000, canceled.Token);
        canceled.Cancel();
        try { await stopping; throw new Exception("A stopped service retained an interval waiter."); }
        catch (OperationCanceledException) when (canceled.IsCancellationRequested) { }
        signal.Signal();
        TestAssert.That(await signal.WaitAsync(0, CancellationToken.None) &&
            !await signal.WaitAsync(0, CancellationToken.None), "A canceled waiter stole the next service's hint.");
    }
}
