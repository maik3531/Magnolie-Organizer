using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.IO.Pipes;

namespace MagnolieOrganizer.Windows;

// Scheduling exclusion only, never file/deletion authority. Media operations
// may share a process admission; maintenance is exclusive across all stores,
// coordinators and Windows sessions of the current user. Every OS acquisition
// is nonblocking. A single native pipe instance is only a lifetime lock: never
// connected, read or written; process death releases its server handle.
internal sealed class NativeMediaWorkGate
{
    internal static NativeMediaWorkGate Shared { get; } = new(AcquireOperatingSystem);
    private readonly object gate = new();
    private readonly Func<IDisposable?> acquireOperatingSystem;
    private IDisposable? operatingSystem;
    private int mediaOwners;
    private MaintenanceLease? maintenance;

    internal NativeMediaWorkGate(Func<IDisposable?> acquireOperatingSystem)
        => this.acquireOperatingSystem = acquireOperatingSystem;

    internal static IDisposable EnterMedia() => Shared.AcquireMedia();
    internal static void RequestForeground() => Shared.RevokeMaintenance();
    internal static void RequireMaintenance()
    {
        lock (Shared.gate)
        {
            if (Shared.maintenance is null) throw DeviceFileControl.Error("media_backup_native_idle_revoked");
            Shared.maintenance.Require();
        }
    }

    internal IDisposable AcquireMedia()
    {
        lock (gate)
        {
            if (maintenance is not null)
            {
                // Only synchronous work on this exact dedicated thread may
                // open a catalog under its maintenance admission. Never flow
                // this exemption to another task through ExecutionContext.
                if (maintenance.Thread == Environment.CurrentManagedThreadId)
                { maintenance.Require(); return new ReleaseOnce(() => { }); }
                maintenance.Revoked = true;
                throw DeviceFileControl.Error("file_media_native_worker_busy");
            }
            if (mediaOwners == 0)
                operatingSystem = acquireOperatingSystem() ?? throw DeviceFileControl.Error("file_media_native_worker_busy");
            mediaOwners++;
            return new ReleaseOnce(ReleaseMedia);
        }
    }

    private void ReleaseMedia()
    {
        lock (gate)
        {
            if (--mediaOwners == 0)
            { operatingSystem?.Dispose(); operatingSystem = null; }
        }
    }

    internal MaintenanceLease? TryMaintenance()
    {
        lock (gate)
        {
            if (mediaOwners != 0 || maintenance is not null) return null;
            var held = acquireOperatingSystem();
            if (held is null) return null;
            operatingSystem = held;
            return maintenance = new(this);
        }
    }

    internal void RevokeMaintenance()
    {
        lock (gate) if (maintenance is not null) maintenance.Revoked = true;
    }

    internal sealed class MaintenanceLease : IDisposable
    {
        private readonly NativeMediaWorkGate owner;
        internal readonly int Thread = Environment.CurrentManagedThreadId;
        internal bool Revoked;
        internal MaintenanceLease(NativeMediaWorkGate owner) => this.owner = owner;
        internal void Require()
        {
            lock (owner.gate)
                if (Revoked || Thread != Environment.CurrentManagedThreadId || !ReferenceEquals(owner.maintenance, this))
                    throw DeviceFileControl.Error("media_backup_native_idle_revoked");
        }
        public void Dispose()
        {
            lock (owner.gate)
            {
                if (!ReferenceEquals(owner.maintenance, this)) return;
                Revoked = true; owner.maintenance = null;
                owner.operatingSystem?.Dispose(); owner.operatingSystem = null;
            }
        }
    }

    private sealed class ReleaseOnce(Action release) : IDisposable
    {
        private Action? action = release;
        public void Dispose() => Interlocked.Exchange(ref action, null)?.Invoke();
    }

    private static IDisposable? AcquireOperatingSystem()
    {
        // The shipping composition is Windows-only. Portable contract tests use
        // the identical in-process admission without inventing a native idle
        // observation or opening Windows media paths.
        if (!OperatingSystem.IsWindows()) return new ReleaseOnce(() => { });
        using var identity = WindowsIdentity.GetCurrent();
        var sid = identity.User?.Value ?? throw DeviceFileControl.Error("media_backup_native_user_required");
        var name = "Magnolie.MediaWork.v1." + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(sid)));
        try
        {
            // .NET 8 sets FILE_FLAG_FIRST_PIPE_INSTANCE when maxInstances=1.
            // A competing CreateNamedPipe fails without retaining an observer
            // handle. CurrentUserOnly restricts the native ACL to this SID.
            // Disposal is not thread-affine, so foreground runs may cross await.
            return new NamedPipeServerStream(name, PipeDirection.In, 1, PipeTransmissionMode.Byte, PipeOptions.CurrentUserOnly);
        }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
    }
}
