using System.Diagnostics;
using System.IO.Pipes;
using System.Reflection;
using System.Text;
using MagnolieOrganizer.Windows;

if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Native Windows probe required.");
using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(30));
var token = deadline.Token;
if (args is ["server", var pipeName, var claimedPid])
{
    using var server = new NamedPipeServerStream(pipeName, PipeDirection.InOut, 1,
        PipeTransmissionMode.Byte, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
    await server.WaitForConnectionAsync(token);
    var bytes = Encoding.ASCII.GetBytes(claimedPid + "\n");
    await server.WriteAsync(bytes, token);
    await server.FlushAsync(token);
    var signal = new byte[1];
    await server.ReadExactlyAsync(signal, token);
    return;
}

int passed = 0;
void Check(bool condition, string name)
{
    if (!condition) throw new InvalidOperationException(name);
    Console.WriteLine("PASS " + name);
    passed++;
}
var name = "magnolie-review-272-" + Guid.NewGuid().ToString("N");
using var disconnected = new NamedPipeClientStream(".", name, PipeDirection.InOut,
    PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
bool refused = false;
try { using var unused = ManagedPipePeer.Capture(disconnected); }
catch (IOException) { refused = true; }
Check(refused, "disconnected pipe refused");

var start = new ProcessStartInfo(Environment.ProcessPath!) { UseShellExecute = false, CreateNoWindow = true };
if (string.Equals(Path.GetFileNameWithoutExtension(start.FileName), "dotnet", StringComparison.OrdinalIgnoreCase))
    start.ArgumentList.Add(Assembly.GetExecutingAssembly().Location);
start.ArgumentList.Add("server");
start.ArgumentList.Add(name);
start.ArgumentList.Add(Environment.ProcessId.ToString(System.Globalization.CultureInfo.InvariantCulture));
using var child = Process.Start(start) ?? throw new InvalidOperationException("Cannot start probe child.");
try
{
    var expectedPid = child.Id;
    var expectedCreated = child.StartTime.ToUniversalTime().ToFileTimeUtc();
    var expectedImage = child.MainModule!.FileName;
    using var client = new NamedPipeClientStream(".", name, PipeDirection.InOut,
        PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
    await client.ConnectAsync(10000, token);
    using var peer = ManagedPipePeer.Capture(client);
    using var reader = new StreamReader(client, Encoding.ASCII, leaveOpen: true);
    var claim = await reader.ReadLineAsync(token);
    Check(claim == Environment.ProcessId.ToString(System.Globalization.CultureInfo.InvariantCulture),
        "separate same-user server reports a different PID");
    Check(peer.Pid == expectedPid && peer.Pid != Environment.ProcessId, "kernel PID identifies actual server");
    Check(peer.CreationFileTime == expectedCreated, "native creation time matches independently started child");
    Check(string.Equals(peer.ImagePath, expectedImage, StringComparison.OrdinalIgnoreCase), "native image matches child");
    Check(peer.MatchesExpected(client, expectedPid, expectedCreated, expectedImage), "independent expected identity accepted");
    Check(!peer.MatchesExpected(client, Environment.ProcessId, expectedCreated, expectedImage), "self-reported foreign PID refused");
    Check(!peer.MatchesExpected(client, expectedPid, expectedCreated + 1, expectedImage), "wrong creation time refused");
    Check(!peer.MatchesExpected(client, expectedPid, expectedCreated, expectedImage + ".other"), "wrong executable refused");
    Check(!peer.MatchesExpected(client, expectedPid, expectedCreated, "relative.exe"), "relative image refused");
    Check(!peer.IsLiveOn(disconnected), "different pipe object refused");
    await client.WriteAsync(new byte[] { 1 }, token);
    await client.FlushAsync(token);
    await child.WaitForExitAsync(token);
    Check(child.ExitCode == 0, "test child completed normally");
    Check(!peer.IsLiveOn(client), "exited server rejected despite retained process handle");
    Check(!peer.MatchesExpected(client, expectedPid, expectedCreated, expectedImage), "stale identity refused");
    client.Dispose();
    Check(!peer.IsLiveOn(client), "disposed pipe refused");
}
finally
{
    if (!child.HasExited)
    {
        child.Kill();
        await child.WaitForExitAsync();
    }
}
Console.WriteLine("272 PIPE PEER NATIVE PASS: " + passed);
if (passed != 15) throw new InvalidOperationException("Not all assertions executed.");
