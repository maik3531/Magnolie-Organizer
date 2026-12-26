namespace MagnolieOrganizer.Windows.Tests;

internal static class EpochTests
{
    internal static void Run()
    {
        using var f = new PhoneCameraParentTests.Fixture();
        f.Store.SavePeers([f.Peer]);
        var old = f.Store.LoadPeers().Single();
        var admitted = f.Store.AdmitDecisionSession(old)!;
        var saved = f.Store.LoadPeers().Single();
        TestAssert.That(admitted.DecisionEpoch is { Length: 64 } && saved.DecisionEpoch == admitted.DecisionEpoch &&
            saved.FilePairingEpoch == old.FilePairingEpoch &&
            System.Text.Json.Nodes.JsonNode.DeepEquals(saved.Grants, old.Grants), "Migration");
        TestAssert.That(f.Store.AdmitDecisionSession(saved)?.DecisionEpoch == saved.DecisionEpoch &&
            !f.Store.CurrentDecisionPeer(old), "Alte Sitzung");
        f.Store.SavePeers([saved with { DecisionEpoch = new string('b', 64) }]);
        TestAssert.That(!f.Store.CurrentDecisionPeer(admitted) &&
            f.Store.AdmitDecisionSession(admitted) is null, "Gleicher Schlüssel, neue Paarung");
    }
}
