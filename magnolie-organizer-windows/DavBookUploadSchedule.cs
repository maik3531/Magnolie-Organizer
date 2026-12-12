namespace MagnolieOrganizer.Windows;

internal static class DavBookUploadSchedule
{
    private static readonly TimeSpan BetweenPasses = TimeSpan.FromMinutes(5);

    internal static async Task RunAsync(Func<CancellationToken, Task> pass, CancellationToken stopping,
        Func<TimeSpan, CancellationToken, Task>? delay = null)
    {
        delay ??= Task.Delay;
        while (true)
        {
            stopping.ThrowIfCancellationRequested();
            await pass(stopping).ConfigureAwait(false);
            stopping.ThrowIfCancellationRequested();
            await delay(BetweenPasses, stopping).ConfigureAwait(false);
        }
    }
}
