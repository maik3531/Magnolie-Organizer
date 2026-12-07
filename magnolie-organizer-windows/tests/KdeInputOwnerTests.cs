using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests
{
    // Refs #153: exercise the product backend, not a second owner-selection model.
    internal static class KdeInputOwnerTests
    {
        private const string A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        private const string B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

        internal static async Task RunAsync()
        {
            await AutomaticAmbiguityAsync();
            await AutomaticRecoveryAsync();
            await WatchRevocationAsync();
            await ExplicitSelectionAsync();
            await EligibilityFiltersAsync();
            await ConnectionReplacementAsync();
            await RevocationAsync();
            await ConfigurationChangesAsync();
            await FailurePathsAsync();
        }

        internal static Task AutomaticAmbiguityAsync() => KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
        {
            var first = fixture.Add(A);
            fixture.Refresh(); fixture.AssertReady(first, "Initial automatic owner");
            fixture.Send(first, new JsonObject { ["singlehold"] = true });
            var applied = fixture.Sink.Applied;
            var released = fixture.Sink.Releases;
            var second = fixture.Add(B);

            // Deliberately no Refresh/Watch tick after the second eligible connection.
            fixture.Send(first, new JsonObject { ["key"] = "late old owner" });
            TestAssert.That(fixture.Sink.Applied == applied,
                "Automatic owner accepted a packet after a second eligible peer arrived, before the next watch tick.");
            TestAssert.That(fixture.Sink.Releases == released + 1,
                "Automatic ambiguity did not release the previously held input exactly once at packet rejection.");
            fixture.AssertUnarmed(first, "Ambiguous packet rejection");
            TestAssert.That(fixture.KeyboardStates(first).SequenceEqual(new[] { true, false }),
                "Rejected owner did not receive an immediate keyboard-state=false packet.");

            fixture.Send(second, new JsonObject { ["key"] = "not implicitly selected" });
            fixture.Refresh(); fixture.Refresh();
            fixture.Send(first, new JsonObject { ["dx"] = 1 });
            TestAssert.That(fixture.Sink.Applied == applied && !fixture.Ready,
                "A remaining two-peer ambiguity rearmed an input owner.");
        });

        internal static Task AutomaticRecoveryAsync() => KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
        {
            var first = fixture.Add(A);
            fixture.Refresh(); fixture.Send(first, new JsonObject { ["singlehold"] = true });
            var second = fixture.Add(B);
            var applied = fixture.Sink.Applied;
            fixture.Send(first, new JsonObject { ["key"] = "blocked" });
            fixture.Remove(second); // B disappears before any watch tick can clear the backend field.
            fixture.Refresh();
            fixture.Send(first, new JsonObject { ["key"] = "resumed" });
            TestAssert.That(fixture.Sink.Applied == applied + 1 && fixture.Sink.LastBody?["key"]?.GetValue<string>() == "resumed",
                "The surviving peer was not rearmed after the short-lived ambiguity; target and backend owner diverged.");
            fixture.AssertReady(first, "Recovered sole peer");
            TestAssert.That(fixture.KeyboardStates(first).SequenceEqual(new[] { true, false, true }),
                "Recovery did not announce the false/true keyboard-state transition.");
        });

        internal static Task WatchRevocationAsync() => KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
        {
            var first = fixture.Add(A);
            fixture.Refresh(); fixture.Send(first, new JsonObject { ["singlehold"] = true });
            var second = fixture.Add(B);
            fixture.Refresh(); // No further input packet: the periodic path must also release.
            fixture.AssertUnarmed(first, "Watch ambiguity");
            TestAssert.That(fixture.KeyboardStates(first).Last() == false,
                "The watch retained keyboard readiness after automatic selection became ambiguous.");
            fixture.Remove(second); fixture.Refresh();
            fixture.Send(first, new JsonObject { ["key"] = "watch recovery" });
            fixture.AssertReady(first, "Watch recovery");
            TestAssert.That(fixture.Sink.Applied == 2, "The watch failed to restore the single eligible peer.");
        });

        internal static Task ExplicitSelectionAsync() => KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
        {
            var first = fixture.Add(A);
            fixture.Configure(deviceId: A); fixture.Refresh();
            fixture.Send(first, new JsonObject { ["singlehold"] = true });
            var applied = fixture.Sink.Applied;
            var released = fixture.Sink.Releases;
            var second = fixture.Add(B);
            fixture.Send(second, new JsonObject { ["key"] = "foreign" });
            fixture.Send(second, new JsonObject { ["specialKey"] = 33 });
            TestAssert.That(fixture.Sink.Applied == applied && fixture.Sink.Releases == released && fixture.Sink.Held,
                "A foreign sender changed or released the explicitly selected owner's held input.");
            fixture.AssertReady(first, "Explicit owner after foreign packets");
            fixture.Send(first, new JsonObject { ["key"] = "selected" }); fixture.Refresh();
            TestAssert.That(fixture.Sink.Applied == applied + 1 && fixture.Sink.Releases == released,
                "Another eligible connection invalidated an explicit device selection.");
            fixture.AssertReady(first, "Explicit owner with two eligible peers");
        });

        internal static async Task EligibilityFiltersAsync()
        {
            foreach (var excluded in new[] { "unpaired", "unknown", "wrong-pin", "no-input-capability", "closed" })
            {
                await KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
                {
                    var first = fixture.Add(A); fixture.Refresh();
                    fixture.Send(first, new JsonObject { ["singlehold"] = true });
                    var applied = fixture.Sink.Applied;
                    var released = fixture.Sink.Releases;
                    var second = fixture.Add(B, paired: excluded != "unpaired", remembered: excluded != "unknown",
                        matchingPin: excluded != "wrong-pin", inputCapability: excluded != "no-input-capability", closed: excluded == "closed");
                    fixture.Send(second, new JsonObject { ["key"] = "ineligible" });
                    fixture.Send(first, new JsonObject { ["key"] = excluded });
                    fixture.Refresh();
                    TestAssert.That(fixture.Sink.Applied == applied + 1 && fixture.Sink.Releases == released && fixture.Sink.Held,
                        $"An ineligible {excluded} peer blocked the sole eligible owner or reached the input sink.");
                    fixture.AssertReady(first, "Excluded peer: " + excluded);
                });
            }
        }

        internal static Task ConnectionReplacementAsync() => KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
        {
            var old = fixture.Add(A); fixture.Refresh();
            fixture.Send(old, new JsonObject { ["singlehold"] = true });
            var applied = fixture.Sink.Applied;
            var replacement = fixture.Add(A, sameCertificateAs: old);
            fixture.Send(old, new JsonObject { ["key"] = "old connection" });
            fixture.AssertUnarmed(old, "Same-ID connection replacement");
            fixture.Send(replacement, new JsonObject { ["key"] = "too early" });
            TestAssert.That(fixture.Sink.Applied == applied, "An old or not-yet-armed replacement connection reached the sink.");
            fixture.Refresh(); fixture.AssertReady(replacement, "Replacement connection");
            var released = fixture.Sink.Releases;
            fixture.Send(old, new JsonObject { ["key"] = "late old connection" });
            fixture.Send(replacement, new JsonObject { ["key"] = "current connection" });
            TestAssert.That(fixture.Sink.Applied == applied + 1 && fixture.Sink.Releases == released,
                "A stale connection with the same device ID disrupted or impersonated its replacement.");
        });

        internal static async Task RevocationAsync()
        {
            foreach (var revoked in new[] { "permission", "permission-exception", "sink-unavailable", "pairing", "pin" })
            {
                await KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
                {
                    var first = fixture.Add(A); fixture.Refresh();
                    fixture.Send(first, new JsonObject { ["singlehold"] = true });
                    var applied = fixture.Sink.Applied;
                    if (revoked == "permission") fixture.Permitted = false;
                    else if (revoked == "permission-exception") fixture.PermissionThrows = true;
                    else if (revoked == "sink-unavailable") fixture.Sink.Available = false;
                    else fixture.Pin(first, paired: revoked != "pairing", matchingPin: revoked != "pin");
                    fixture.Send(first, new JsonObject { ["key"] = "revoked" });
                    TestAssert.That(fixture.Sink.Applied == applied, "Revoked input reached the sink: " + revoked);
                    fixture.AssertUnarmed(first, "Live revocation: " + revoked);
                    fixture.Permitted = true; fixture.PermissionThrows = false; fixture.Sink.Available = true;
                    fixture.Pin(first); fixture.Refresh();
                    fixture.Send(first, new JsonObject { ["key"] = "restored" });
                    fixture.AssertReady(first, "Restored permission: " + revoked);
                    TestAssert.That(fixture.Sink.Applied == applied + 1, "Restored permission did not rearm the target: " + revoked);
                });
            }
        }

        internal static async Task ConfigurationChangesAsync()
        {
            foreach (var change in new[] { "disabled", "selection" })
            {
                await KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
                {
                    var first = fixture.Add(A); fixture.Configure(deviceId: A); fixture.Refresh();
                    fixture.Send(first, new JsonObject { ["singlehold"] = true });
                    var second = fixture.Add(B);
                    if (change == "disabled") fixture.Configure(enabled: false);
                    else fixture.Configure(deviceId: B);
                    fixture.AssertUnarmed(first, "Configuration change: " + change);
                    fixture.Send(first, new JsonObject { ["key"] = "old configuration" });
                    fixture.Send(second, new JsonObject { ["key"] = "before refresh" });
                    TestAssert.That(fixture.Sink.Applied == 1, "A configuration change left an input target actionable.");
                    fixture.Refresh();
                    if (change == "disabled")
                    {
                        TestAssert.That(!fixture.Ready, "Disabled input was rearmed by the watch.");
                        fixture.Configure(enabled: true); fixture.Refresh();
                        fixture.Send(first, new JsonObject { ["key"] = "reenabled" });
                        fixture.AssertReady(first, "Reenabled explicit peer");
                    }
                    else
                    {
                        fixture.Send(first, new JsonObject { ["key"] = "late previous selection" });
                        fixture.Send(second, new JsonObject { ["key"] = "new selection" });
                        fixture.AssertReady(second, "New explicit selection");
                    }
                    TestAssert.That(fixture.Sink.Applied == 2, "The configured peer did not resume exactly once: " + change);
                });
            }
        }

        internal static async Task FailurePathsAsync()
        {
            foreach (var failure in new[] { "parser", "sink" })
            {
                await KdeConnectDirectBackend.InputOwnerFixture.RunAsync(fixture =>
                {
                    var first = fixture.Add(A); fixture.Refresh();
                    fixture.Send(first, new JsonObject { ["singlehold"] = true });
                    var attempts = fixture.Sink.Attempts;
                    fixture.Sink.ThrowOnApply = failure == "sink";
                    fixture.Send(first, failure == "parser"
                        ? new JsonObject { ["specialKey"] = 33 } : new JsonObject { ["key"] = "sink failure" });
                    fixture.AssertUnarmed(first, "Failed input: " + failure);
                    TestAssert.That(fixture.Sink.Applied == 1 && fixture.Sink.Attempts == attempts + (failure == "sink" ? 1 : 0),
                        "Failed input was applied, or a parser failure reached the sink: " + failure);
                    TestAssert.That(fixture.KeyboardStates(first).Last() == false,
                        "Failed input retained advertised keyboard readiness: " + failure);
                    fixture.Sink.ThrowOnApply = false; fixture.Refresh();
                    fixture.Send(first, new JsonObject { ["key"] = "recovered" });
                    fixture.AssertReady(first, "Recovery after failure: " + failure);
                    TestAssert.That(fixture.Sink.Applied == 2, "A failed packet permanently disabled the restored owner: " + failure);
                });
            }
        }
    }
}

namespace MagnolieOrganizer.Windows
{
    // Compiled only by CoreTests. The shipped project excludes tests/**/*.cs.
    // Connections are controlled here; selection, pin checks, packet handling,
    // target state, status and keyboard packets all run through product methods.
    internal sealed partial class KdeConnectDirectBackend
    {
        internal sealed class InputOwnerFixture
        {
            private readonly KdeConnectDirectBackend backend;
            private readonly List<Connection> connections = [];
            private readonly List<InputCaptureTls> transports = [];
            internal InputRecordingSink Sink { get; } = new();
            internal bool Permitted = true;
            internal bool PermissionThrows;
            internal sealed record Peer(int Index, string Id);

            private InputOwnerFixture(string root)
            {
                backend = new KdeConnectDirectBackend(new WindowsPaths(root), new Tests.KdeConnectTests.TestProtector(),
                    activeDiscovery: false, input: Sink);
            }

            internal static async Task RunAsync(Action<InputOwnerFixture> test)
            {
                var root = Path.Combine(Path.GetTempPath(), "magnolie-kde-input-owner-" + Guid.NewGuid().ToString("N"));
                InputOwnerFixture? fixture = null;
                try
                {
                    fixture = new(root);
                    // This is the same lock used by both the packet handler and the
                    // periodic watch. No sleep or scheduler speed decides the result.
                    lock (fixture.backend.inputGate)
                    {
                        var current = fixture;
                        current.backend.ConfigureInput(permitted: () => current.PermissionThrows
                            ? throw new InvalidOperationException("synthetic permission failure") : current.Permitted);
                        try { test(current); }
                        finally
                        {
                            current.backend.ConfigureInput(enabled: false);
                            current.backend.active.Clear();
                        }
                    }
                }
                finally
                {
                    if (fixture is not null)
                    {
                        try { await fixture.backend.DisposeAsync(); }
                        finally { foreach (var connection in fixture.connections) connection.Dispose(); }
                    }
                    if (Directory.Exists(root)) Directory.Delete(root, true);
                }
            }

            internal Peer Add(string id, bool paired = true, bool remembered = true, bool matchingPin = true,
                bool inputCapability = true, bool closed = false, Peer? sameCertificateAs = null)
            {
                var certificate = sameCertificateAs is null ? Tests.KdeConnectTests.Certificate(id)
                    : X509Certificate2.CreateFromPem(connections[sameCertificateAs.Index].Certificate.ExportCertificatePem());
                var transport = new InputCaptureTls();
                var connection = new Connection(new TcpClient(), transport, certificate,
                    new KdeConnectIdentity(id, "Owned input fixture", KdeConnectProtocol.FirstPort,
                        [KdeInputProtocol.KeyboardState], inputCapability ? [KdeInputProtocol.Request] : []),
                    IPAddress.Loopback, KdeConnectProtocol.FirstPort);
                var peer = new Peer(connections.Count, id);
                connections.Add(connection); transports.Add(transport);
                if (remembered) Pin(peer, paired, matchingPin);
                backend.active[id] = connection;
                if (closed) connection.Dispose();
                return peer;
            }

            internal void Pin(Peer peer, bool paired = true, bool matchingPin = true) => backend.store.Pin(
                new KdeConnectPeer(peer.Id, "Owned input fixture", matchingPin
                    ? KdeConnectProtocol.CertificatePin(connections[peer.Index].Certificate) : new string('0', 64), 1, paired));

            internal void Remove(Peer peer)
            {
                if (backend.active.TryGetValue(peer.Id, out var current) && ReferenceEquals(current, connections[peer.Index]))
                    backend.active.TryRemove(peer.Id, out _);
            }

            internal void Configure(bool? enabled = null, string? deviceId = null) => backend.ConfigureInput(enabled, deviceId);
            internal void Refresh() => backend.RefreshInput();
            internal bool Ready => backend.InputStatus()["receiver"]!["ready"]!.GetValue<bool>();
            internal bool[] KeyboardStates(Peer peer) => transports[peer.Index].KeyboardStates.ToArray();

            internal void Send(Peer peer, JsonObject body) => backend.HandleInputPacket(connections[peer.Index],
                KdeConnectProtocol.Decode(KdeConnectProtocol.Encode(KdeInputProtocol.Request, body)));

            internal void AssertReady(Peer peer, string label)
            {
                var receiver = backend.InputStatus()["receiver"]!;
                Tests.TestAssert.That(ReferenceEquals(backend.inputOwner, connections[peer.Index]) &&
                    receiver["ready"]!.GetValue<bool>() && receiver["device_id"]!.GetValue<string>() == peer.Id,
                    label + ": backend owner and published receiver status disagree.");
            }

            internal void AssertUnarmed(Peer formerOwner, string label)
            {
                var receiver = backend.InputStatus()["receiver"]!;
                Tests.TestAssert.That(backend.inputOwner is null && !receiver["ready"]!.GetValue<bool>() &&
                    receiver["device_id"]!.GetValue<string>() == "", label + ": stale backend owner/readiness remained.");
                Tests.TestAssert.That(!Sink.Held, label + ": held input was not released.");
                // Disarm returns false if this connection no longer owns the target.
                // An implementation that merely clears the backend field fails here.
                Tests.TestAssert.That(!backend.inputTarget.Disarm(connections[formerOwner.Index]),
                    label + ": the target retained the former connection despite a cleared backend owner.");
            }

            internal sealed class InputRecordingSink : IKdeInputSink
            {
                public bool Available { get; set; } = true;
                public bool Keyboard => Available;
                internal int Applied, Attempts, Releases;
                internal bool Held, ThrowOnApply;
                internal JsonObject? LastBody;

                public void Apply(JsonObject body)
                {
                    Attempts++;
                    if (ThrowOnApply) throw new InvalidOperationException("synthetic input sink failure");
                    Applied++; LastBody = body.DeepClone().AsObject();
                    if (body["singlehold"]?.GetValue<bool>() == true) Held = true;
                    if (body["singlerelease"]?.GetValue<bool>() == true) Held = false;
                }
                public void Release() { Releases++; Held = false; }
                public void Dispose() => Release();
            }

            private sealed class InputCaptureTls() : SslStream(new MemoryStream())
            {
                internal readonly List<bool> KeyboardStates = [];
                public override ValueTask WriteAsync(ReadOnlyMemory<byte> buffer, CancellationToken cancellationToken = default)
                {
                    cancellationToken.ThrowIfCancellationRequested();
                    var packet = KdeConnectProtocol.Decode(buffer.Span);
                    if (packet.Type == KdeInputProtocol.KeyboardState)
                        KeyboardStates.Add(packet.Body["state"]!.GetValue<bool>());
                    return ValueTask.CompletedTask;
                }
                public override Task FlushAsync(CancellationToken cancellationToken) => Task.CompletedTask;
            }
        }
    }
}
