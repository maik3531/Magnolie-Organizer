using System.Diagnostics;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed class KdeConnectSms : IDisposable
{
    private readonly Lazy<KdeConnectDirectBackend> backend;
    private KdeConnectDirectBackend native => backend.Value;
    internal bool HasLiveConnection => backend.IsValueCreated && backend.Value.HasLiveConnection;
    private readonly SmsSubmissionJournal submissions;

    internal KdeConnectSms(WindowsPaths paths)
    {
        backend = new(() => new KdeConnectDirectBackend(paths));
        submissions = new(Path.Combine(paths.KdeConnect, "sms-submissions.json"));
    }

    internal event Action<KdeConnectStatus>? StatusChanged
    { add => native.StatusChanged += value; remove => native.StatusChanged -= value; }
    internal event Action<KdeConnectSmsReceived>? SmsReceived
    { add => native.SmsReceived += value; remove => native.SmsReceived -= value; }
    internal event Action<KdeConnectSendResult>? SendCompleted
    { add => native.SendCompleted += value; remove => native.SendCompleted -= value; }
    internal event Action<KdeConnectPairingEvent>? PairingChanged
    { add => native.PairingChanged += value; remove => native.PairingChanged -= value; }

    internal Task<KdeConnectStatus> DirectStatusAsync(CancellationToken cancellationToken = default) =>
        native.GetStatusAsync(cancellationToken);
    internal JsonObject? McpStatus() => backend.IsValueCreated ? backend.Value.McpStatus() : null;
    internal Task<JsonObject> McpRefreshAsync(string expectedRevision, CancellationToken cancellation) => native.McpRefreshAsync(expectedRevision, cancellation);
    internal Task<JsonObject> McpActionAsync(JsonObject request, CancellationToken cancellation) => backend.IsValueCreated
        ? backend.Value.McpActionAsync(request, cancellation)
        : Task.FromResult(new JsonObject { ["ok"] = false, ["code"] = "native_unavailable" });
    internal IReadOnlyList<string> ContactDevices => native.ContactDevices;
    internal IReadOnlyList<string> DigitizerDevices => native.DigitizerDevices;
    internal JsonObject MediaStatus(string deviceId) => native.MediaStatus(deviceId);
    internal JsonObject MediaDevices() => native.MediaDevices();
    internal JsonObject FilesystemStatus() => native.FilesystemStatus();
    internal Task<JsonObject> OpenFilesystemAsync(string deviceId, string token, CancellationToken cancellation, Func<bool>? permitted = null) =>
        native.OpenFilesystemAsync(deviceId, token, cancellation, permitted);
    internal JsonObject LocalMediaSettings() => native.LocalMediaSettings();
    internal JsonObject ConfigureMediaPlayer(string slot, string application) => native.ConfigureMediaPlayer(slot, application);
    internal JsonObject OpenMediaFile(string slot, string application, string path) => native.OpenMediaFile(slot, application, path);
    internal JsonObject InputStatus() => native.InputStatus();
    internal void ConfigureInput(bool? enabled = null, string? deviceId = null, Func<bool>? permitted = null) =>
        native.ConfigureInput(enabled, deviceId, permitted);
    internal JsonObject ConfigureFileReceive(bool enabled, string deviceId, string directory, Func<bool>? permitted = null) =>
        !enabled && !backend.IsValueCreated ? new JsonObject { ["file_enabled"] = false, ["pending_count"] = 0 } :
        native.ConfigureFileReceive(enabled, deviceId, directory, permitted);
    internal string[] PendingFileReceiveIds() =>
        backend.IsValueCreated ? backend.Value.PendingFileReceiveIds() : [];
    internal KdeFileReceiveProposal? CurrentFileReceiveProposal(string id) =>
        backend.IsValueCreated ? backend.Value.CurrentFileReceiveProposal(id) : null;
    internal Task<JsonObject> AcceptFileReceiveAsync(string id, string directory, CancellationToken cancellation) =>
        native.AcceptFileReceiveAsync(id, directory, cancellation);
    internal Task RejectFileReceiveAsync(string id) => native.RejectFileReceiveAsync(id);
    internal void ConfigureClipboardReceive(bool enabled, string deviceId, bool automatic, Func<bool>? permitted = null)
    {
        if (enabled || backend.IsValueCreated) native.ConfigureClipboardReceive(enabled, deviceId, automatic, permitted);
    }
    internal KdeClipboardReceiveProposal? CurrentClipboardReceiveProposal(string id) =>
        backend.IsValueCreated ? backend.Value.CurrentClipboardReceiveProposal(id) : null;
    internal string? TakeClipboardReceive(string id, bool accept) => backend.IsValueCreated ? backend.Value.TakeClipboardReceive(id, accept) : null;
    internal event Action<KdeClipboardReceiveProposal>? ClipboardProposed
    { add => native.ClipboardProposed += value; remove { if (backend.IsValueCreated) backend.Value.ClipboardProposed -= value; } }
    internal event Action<KdeFileReceiveProposal>? FileProposed
    { add => native.FileProposed += value; remove { if (backend.IsValueCreated) backend.Value.FileProposed -= value; } }
    internal event Action<KdeFileReceiveProgress>? FileReceiveProgress
    { add => native.FileReceiveProgress += value; remove { if (backend.IsValueCreated) backend.Value.FileReceiveProgress -= value; } }
    internal event Action<KdeSavedIncomingFile>? FileSaved
    { add => native.FileSaved += value; remove { if (backend.IsValueCreated) backend.Value.FileSaved -= value; } }
    internal Task InputSendAsync(string deviceId, string token, JsonObject body, CancellationToken cancellationToken) =>
        native.InputSendAsync(deviceId, token, body, cancellationToken);
    internal Task MediaCommandAsync(string deviceId, string token, string player, string action, long? value, CancellationToken cancellationToken) =>
        native.MediaCommandAsync(deviceId, token, player, action, value, cancellationToken);
    internal event Action<KdeDigitizerFrame>? DigitizerReceived
    { add => native.DigitizerReceived += value; remove => native.DigitizerReceived -= value; }
    internal void SetDigitizerTarget(string deviceId, string token, bool enabled) => native.SetDigitizerTarget(deviceId, token, enabled);
    internal void StopDigitizer() => native.StopDigitizer();
    internal Task<JsonObject> ContactIndexAsync(string deviceId, CancellationToken cancellationToken) =>
        native.ContactIndexAsync(deviceId, cancellationToken);
    internal Task<JsonObject> ContactVcardsAsync(JsonArray uids, string deviceId, CancellationToken cancellationToken) =>
        native.ContactVcardsAsync(uids, deviceId, cancellationToken);

    internal async Task<object> StatusAsync()
    {
        var direct = await native.StatusAsync();
        if (native.HasPairedPeers)
            return new { available = direct.Available, deviceCount = direct.DeviceCount, reason = direct.Reason, backend = "native" };
        var executable = FindExecutable();
        if (executable is null) return new { available = false, deviceCount = 0, reason = "not_installed" };
        var result = await RunAsync(executable, ["--list-available", "--id-only"], TimeSpan.FromSeconds(3));
        if (result.ExitCode != 0) return new { available = false, deviceCount = 0, reason = "command_failed" };
        var devices = result.Output.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)
            .Select(value => value.Trim()).Where(value => value.Length is >= 4 and <= 200 &&
                value.All(character => char.IsLetterOrDigit(character) || "._:-".Contains(character)))
            .Distinct(StringComparer.Ordinal).ToArray();
        return new { available = devices.Length == 1, deviceCount = devices.Length,
            reason = devices.Length == 1 ? "" : devices.Length == 0 ? "no_device" : "multiple_devices" };
    }

    internal async Task<KdeConnectSendResult> SendWithResultAsync(string number, string text, string country,
        string clientRef, string expectedDeviceId, string expectedFingerprint, CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrEmpty(expectedDeviceId) || string.IsNullOrEmpty(expectedFingerprint))
            return new(false, "failed", "", "no_unique_device");
        var previous = submissions.Reserve(clientRef, number, text, country, expectedDeviceId, expectedFingerprint);
        if (previous is not null) return new(previous == "submitted", previous, "", previous == "uncertain" ? "uncertain" : null);
        try
        {
            var result = await native.SendSmsWithResultAsync(number, text, country, expectedDeviceId, expectedFingerprint, cancellationToken);
            if (result.Ok) submissions.Submitted(clientRef);
            return result;
        }
        catch { return new(false, "uncertain", "", "uncertain"); }
    }

    internal Task<KdeConnectPairing> StartPairingAsync() => native.BeginPairingAsync();
    internal Task ConfirmPairingAsync(string deviceId, bool accept) => native.ConfirmPairingAsync(deviceId, accept);
    internal void Remove(string deviceId) => native.Remove(deviceId);
    public void Dispose() { if (backend.IsValueCreated) backend.Value.Dispose(); }

    private static string? FindExecutable()
    {
        var names = new[] { "kdeconnect-cli.exe", "kdeconnect-cli" };
        foreach (var directory in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
            foreach (var name in names)
            {
                var path = Path.Combine(directory.Trim(), name);
                if (File.Exists(path)) return path;
            }
        return null;
    }

    private static async Task<(int ExitCode, string Output)> RunAsync(string executable,
        IReadOnlyList<string> arguments, TimeSpan timeout)
    {
        using var process = new Process { StartInfo = new ProcessStartInfo {
            FileName = executable, UseShellExecute = false, RedirectStandardOutput = true,
            RedirectStandardError = true, CreateNoWindow = true } };
        foreach (var argument in arguments) process.StartInfo.ArgumentList.Add(argument);
        process.Start();
        var output = process.StandardOutput.ReadToEndAsync();
        using var cancellation = new CancellationTokenSource(timeout);
        try { await process.WaitForExitAsync(cancellation.Token); }
        catch (OperationCanceledException) { try { process.Kill(true); } catch { } throw new TimeoutException(); }
        return (process.ExitCode, await output);
    }
}
