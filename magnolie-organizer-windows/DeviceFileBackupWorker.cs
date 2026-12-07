using System.Runtime.InteropServices;

namespace MagnolieOrganizer.Windows;

internal sealed record NativeBackupMaintenancePassResult(int Checked, int Attempted, int Compressed, int Held);

// One synchronous, bounded pass. No timers or native owners are manufactured by
// this class, and cursor values are scheduling hints, never storage authority.
internal sealed class NativeBackupMaintenancePass
{
    internal const int MaximumSources = 16;
    internal const long MaximumMilliseconds = 10_000;
    private readonly Func<long> clock;
    private int cursor, running;

    internal NativeBackupMaintenancePass(Func<long>? clock = null) => this.clock = clock ?? (() => Environment.TickCount64);

    internal NativeBackupMaintenancePassResult Run(NativeBackupIdlePermit idle, IReadOnlyList<NativeMediaBackupParent> sources,
        Func<NativeMediaBackupParent, Action, NativeMediaBackupMaintenanceResult> maintain)
    {
        if (Interlocked.CompareExchange(ref running, 1, 0) != 0)
            throw DeviceFileControl.Error("file_media_native_worker_busy");
        try
        {
            var start = clock();
            void Current()
            {
                var now = clock();
                if (now < start || now - start >= MaximumMilliseconds)
                    throw DeviceFileControl.Error("media_backup_maintenance_ended");
                idle.Require();
            }
            Current();
            var inspected = 0; var attempted = 0; var compressed = 0; var held = 0;
            if (sources.Count == 0) return new(0, 0, 0, 0);
            for (var index = 0; index < Math.Min(MaximumSources, sources.Count); index++)
            {
                Current(); var source = sources[cursor % sources.Count]; cursor = (cursor % sources.Count + 1) % sources.Count;
                inspected++;
                try
                {
                    void Attempt()
                    {
                        Current();
                        if (attempted != 0) throw DeviceFileControl.Error("media_backup_maintenance_budget");
                        attempted++;
                    }
                    var result = maintain(source, Attempt);
                    Current();
                    if (result.Attempted != (attempted == 1) || result.Compressed && !result.Attempted)
                        throw DeviceFileControl.Error("media_backup_maintenance_budget");
                    if (result.Compressed) compressed++;
                    if (result.State == "held") held++;
                    if (attempted != 0) return new(inspected, attempted, compressed, held);
                }
                catch (Exception)
                {
                    // Idle/book/shutdown/clock revocation must still escape. A
                    // failed actual attempt consumes the ENTIRE pass budget;
                    // only pre-attempt missing/offline catalogs allow rotation.
                    Current(); held++;
                    if (attempted != 0) return new(inspected, attempted, compressed, held);
                }
            }
            return new(inspected, attempted, compressed, held);
        }
        finally { Volatile.Write(ref running, 0); }
    }
}

internal sealed partial class TelefonCoordinator
{
    private readonly object backupWorkerGate = new();
    private CancellationTokenSource? backupWorkerStop;
    private Task? backupWorker;
    private readonly NativeBackupMaintenancePass backupPass = new();

    partial void ResumeNativeMediaBackupMaintenance()
    {
        // Explicit application resume, independent of phone/network enablement.
        // A locked/unsaved book never grants an attempt. Constructors are passive.
        if (!OperatingSystem.IsWindows()) return;
        lock (backupWorkerGate)
        {
            if (disposed || backupWorker is { IsCompleted: false }) return;
            var stop = backupWorkerStop = new CancellationTokenSource();
            backupWorker = Task.Factory.StartNew(() => NativeBackupMaintenanceLoop(stop.Token),
                CancellationToken.None, TaskCreationOptions.LongRunning, TaskScheduler.Default);
        }
    }

    partial void StopNativeMediaBackupMaintenance(ref Task? completion)
    {
        lock (backupWorkerGate)
        {
            backupWorkerStop?.Cancel();
            completion = backupWorker;
        }
    }

    private void NativeBackupMaintenanceLoop(CancellationToken stop)
    {
        var thread = GetCurrentThread();
        var background = false;
        try
        {
            // THREAD_MODE_BACKGROUND_BEGIN affects only this dedicated native
            // thread (CPU, I/O and memory priority), never the UI/thread pool.
            if (!SetThreadPriority(thread, 0x10000)) return;
            background = true;
            long Cpu()
            {
                if (!GetThreadTimes(thread, out _, out _, out var kernel, out var user) ||
                    kernel.Value > long.MaxValue || user.Value > (ulong)long.MaxValue - kernel.Value)
                    throw DeviceFileControl.Error("media_backup_thread_cpu_unavailable");
                return (long)(kernel.Value + user.Value);
            }
            var probe = new NativeWindowsBackupIdleProbe(ownCpu100ns: Cpu);
            _ = probe.Observe(); // Establish cumulative CPU baseline; no storage IO.
            while (!stop.WaitHandle.WaitOne(TimeSpan.FromSeconds(30)))
            {
                try { RunNativeBackupMaintenanceOnce(probe.Observe, stop); }
                catch (OperationCanceledException) when (stop.IsCancellationRequested) { return; }
                catch (Exception) { /* Unknown/busy/stale/offline stays held until the next fresh pass. */ }
            }
        }
        finally
        {
            if (background) _ = SetThreadPriority(thread, 0x20000); // THREAD_MODE_BACKGROUND_END.
            lock (backupWorkerGate) { backupWorkerStop?.Dispose(); backupWorkerStop = null; }
        }
    }

    internal NativeBackupMaintenancePassResult RunNativeBackupMaintenanceOnce(Func<NativeBackupIdleObservation?> observe,
        CancellationToken stop = default)
    {
        stop.ThrowIfCancellationRequested();
        if (disposed || observe()?.Eligible != true) return new(0, 0, 0, 0);
        if (Interlocked.CompareExchange(ref nativeMediaWorker, 1, 0) != 0) return new(0, 0, 0, 0);
        try
        {
            using var admission = NativeMediaWorkGate.Shared.TryMaintenance();
            if (admission is null) return new(0, 0, 0, 0);
            var book = NativeMediaLocalBookPermit();
            if (book.RetentionDays is not (0 or 90 or 365)) return new(0, 0, 0, 0);
            var started = Environment.TickCount64;
            void Current()
            {
                stop.ThrowIfCancellationRequested();
                if (disposed || store.RestoreFenced || Environment.TickCount64 - started >= NativeBackupMaintenancePass.MaximumMilliseconds)
                    throw DeviceFileControl.Error("media_backup_maintenance_ended");
                admission.Require(); book.Require();
            }
            var idle = new NativeBackupIdlePermit(observe, Current, stop);
            var sources = store.NativeBackupMaintenanceSources(idle.Require);
            var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            return backupPass.Run(idle, sources, (source, attempt) =>
                store.CompressNativeMediaBackupOnce(source, idle, now, book.RetentionDays, attempt));
        }
        finally { Volatile.Write(ref nativeMediaWorker, 0); }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BackupThreadTime
    {
        internal uint Low, High;
        internal readonly ulong Value => ((ulong)High << 32) | Low;
    }
    [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentThread();
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool SetThreadPriority(IntPtr thread, int priority);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool GetThreadTimes(IntPtr thread,
        out BackupThreadTime created, out BackupThreadTime exited, out BackupThreadTime kernel, out BackupThreadTime user);
}
