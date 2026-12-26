namespace MagnolieOrganizer.Windows;

// One bounded wake-up for the existing service loop, not a second transfer
// worker or a content queue. Notifications carry no path, right or receipt.
internal sealed class NativeMediaAutomaticSignal
{
    private readonly SemaphoreSlim pending = new(0, 1);
    internal void Signal()
    {
        if (pending.CurrentCount != 0) return;
        try { pending.Release(); }
        catch (SemaphoreFullException) { /* Many hints need only one wake-up. */ }
    }
    internal Task<bool> WaitAsync(int milliseconds, CancellationToken token)
        => pending.WaitAsync(milliseconds, token);
}

internal sealed partial class TelefonCoordinator
{
    private const int NativeMediaAutomaticIntervalMs = 30_000;
    private const int NativeMediaAutomaticDebounceMs = 1_000;
    private readonly NativeMediaAutomaticSignal nativeMediaAutomaticWake = new();

    private NativeAutomaticMediaState NativeMediaAutomaticState(string peerId, TelefonConnection connection)
    {
        while (true)
        {
            var state = nativeAutomaticMedia.GetOrAdd(peerId, _ => new(connection));
            if (ReferenceEquals(state.Connection, connection)) return state;
            var replacement = new NativeAutomaticMediaState(connection);
            if (!nativeAutomaticMedia.TryUpdate(peerId, replacement, state)) continue;
            RetireNativeMediaWatch(state);
            return replacement;
        }
    }

    private static void RetireNativeMediaWatch(NativeAutomaticMediaState state)
    {
        NativeMediaCollectionWatch? previous;
        lock (state)
        {
            previous = state.Watch;
            state.Watch = null; state.WatchedExport = null; state.WatchGeneration = null;
            state.ExportStarted = false; state.ExportChanged = false; state.ExportHeld = false; state.WakeDue = null;
        }
        previous?.Dispose();
    }

    private void RefreshNativeMediaWatch(string peerId, NativeAutomaticMediaState state, bool retryFailed = false)
    {
        ArmedExport? export;
        NativeMediaCollectionWatch? previous;
        object generation = new();
        lock (state)
        {
            if (!nativeAutomaticMedia.TryGetValue(peerId, out var current) || !ReferenceEquals(current, state)) return;
            export = state.Paused ? null : state.AutomaticExport;
            var sameChoice = ReferenceEquals(state.WatchedExport, export);
            if (sameChoice && (!retryFailed || export is null || state.Watch?.Healthy == true)) return;
            previous = state.Watch;
            state.Watch = null; state.WatchedExport = export;
            state.WatchGeneration = export is null ? null : generation;
            if (!sameChoice)
            { state.ExportStarted = false; state.ExportChanged = false; state.ExportHeld = false; state.WakeDue = null; }
        }
        previous?.Dispose();
        if (export is null) return;
        // Selection and SEND came from the deliberate, matched native choice.
        // The watcher binds only those native root identities; it grants no IO.
        var watch = NativeMediaCollectionWatch.TryCreate(export.Choice.Roots, () =>
            QueueNativeMediaCollectionChange(peerId, state, export, generation));
        lock (state)
        {
            if (nativeAutomaticMedia.TryGetValue(peerId, out var current) && ReferenceEquals(current, state) &&
                !state.Paused && ReferenceEquals(state.AutomaticExport, export) &&
                ReferenceEquals(state.WatchGeneration, generation))
            { state.Watch = watch; watch = null; }
        }
        watch?.Dispose();
    }

    private void QueueNativeMediaCollectionChange(string peerId, NativeAutomaticMediaState state,
        ArmedExport export, object? watchGeneration = null)
    {
        if (!nativeAutomaticMedia.TryGetValue(peerId, out var current) || !ReferenceEquals(current, state)) return;
        lock (state)
        {
            if (state.Paused || !ReferenceEquals(state.AutomaticExport, export) ||
                watchGeneration is not null && !ReferenceEquals(state.WatchGeneration, watchGeneration)) return;
            state.ExportChanged = true;
            TraceAutomaticStep(watchGeneration is null ? "inventory-change" : "watch-change");
            if (state.ExportHeld) return;
            var due = Environment.TickCount64 + NativeMediaAutomaticDebounceMs;
            state.WakeDue = state.WakeDue is long earlier ? Math.Min(earlier, due) : due;
        }
        nativeMediaAutomaticWake.Signal();
    }

    private void RequestNativeMediaAutomaticRecheck(string peerId, TelefonConnection connection)
    {
        lock (gate)
            if (disposed || !online.TryGetValue(peerId, out var onlineReader) || !ReferenceEquals(onlineReader, connection)) return;
        if (!nativeAutomaticMedia.TryGetValue(peerId, out var state) || !ReferenceEquals(state.Connection, connection))
        {
            lock (gate)
            {
                if (!online.TryGetValue(peerId, out var current) || !ReferenceEquals(current, connection)) return;
                state = NativeMediaAutomaticState(peerId, connection);
            }
        }
        RefreshNativeMediaWatch(peerId, state);
        lock (state)
        {
            if (state.Paused || state.ExportHeld || state.AutomaticExport is null) return;
            // Metadata/ACK is readiness only. It never sets ExportChanged and
            // cannot replay a retired choice or impersonate a source event.
            // Only the armed PC export waits for this echo; ordinary phone
            // import/control traffic retains its existing interval schedule.
            state.ReadinessRevision++;
            state.WakeDue = Environment.TickCount64;
        }
        nativeMediaAutomaticWake.Signal();
    }

    partial void StopNativeMediaAutomaticMonitoring()
    {
        foreach (var old in nativeAutomaticMedia.ToArray())
            if (((ICollection<KeyValuePair<string, NativeAutomaticMediaState>>)nativeAutomaticMedia).Remove(old))
                RetireNativeMediaWatch(old.Value);
    }

    private bool TakeNativeMediaAutomaticWake(string peerId, TelefonConnection connection)
    {
        if (!nativeAutomaticMedia.TryGetValue(peerId, out var state) || !ReferenceEquals(state.Connection, connection)) return false;
        lock (state)
        {
            if (state.Paused || state.ExportHeld || state.WakeDue is not long due || due > Environment.TickCount64) return false;
            if (Volatile.Read(ref nativeMediaWorker) != 0)
            {
                // A manual/other peer worker owns the lane. Keep this generation's
                // pending work; finishing a worker also wakes the existing loop.
                state.WakeDue = Environment.TickCount64 + NativeMediaAutomaticDebounceMs;
                return false;
            }
            // The lane can become busy after this check. Only BeginContent
            // consumes source work; leave a bounded retry until that admission.
            state.WakeDue = state.ExportChanged ? Environment.TickCount64 + NativeMediaAutomaticDebounceMs : null;
            return true;
        }
    }

    private int NativeMediaAutomaticWait(long nextInterval)
    {
        var next = nextInterval;
        foreach (var state in nativeAutomaticMedia.Values)
            lock (state)
                if (!state.Paused && !state.ExportHeld && state.WakeDue is long due) next = Math.Min(next, due);
        return (int)Math.Clamp(next - Environment.TickCount64, 0, NativeMediaAutomaticIntervalMs);
    }
}
