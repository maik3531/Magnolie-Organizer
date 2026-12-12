namespace MagnolieOrganizer.Windows;

internal static class DavBookOriginalSchedule
{
    private static readonly TimeSpan BetweenPasses = TimeSpan.FromMinutes(5);
    private static readonly DavFileDirection[] Directions =
        [DavFileDirection.PhotoUpload, DavFileDirection.VideoUpload, DavFileDirection.PhotoDownload, DavFileDirection.VideoDownload];

    internal static async Task RunDirectionsAsync(Func<DavFileDirection, Task> run, CancellationToken stopping)
    {
        foreach (var direction in Directions)
        {
            stopping.ThrowIfCancellationRequested();
            await run(direction).ConfigureAwait(false);
        }
    }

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
