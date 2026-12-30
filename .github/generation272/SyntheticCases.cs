#nullable enable
using System;

namespace MagnolieOrganizer.Windows;

internal static class SyntheticCases
{
    // Independent of the application, scheduler, update service and filesystem.
    public static void Main()
    {
        var due = new CheckContext(CheckOrigin.Scheduled, true, true);
        var range = AccountAddonCompatibility.Parse("140.0", "140.*");
        var before = new ComponentSet(MozillaRuntimeBuild.Parse("140.1_20260101000000"), "runtime-A",
            new("tbsync@jobisoft.de", "8.0.11", "sync-A", range),
            new("eas4tbsync@jobisoft.de", "9.0.2", "eas-A", range),
            new("magnolie-bridge@magnolie-organizer.org", "1.0", "bridge-A",
                AccountAddonCompatibility.Parse("140.0", null)));
        var active = new AccountRuntimeCandidate("synthetic", before.Thunderbird,
            AccountRuntimeSource.Managed, true);
        var after = before with {
            Thunderbird = MozillaRuntimeBuild.Parse("140.1_20260102000000"),
            RuntimeBinding = "runtime-B",
            TbSync = before.TbSync with { Version = "8.1.11", Binding = "sync-B" },
            Eas = before.Eas with { Version = "9.1.2", Binding = "eas-B" }
        };
        var edge = new VerifiedSuccessor(before, after);

        var checkedCases = new System.Collections.Generic.HashSet<string>();
        void Expect(string name, ComponentSet? actual, ComponentSet? expected = null)
        {
            if (!checkedCases.Add(name) || !ReferenceEquals(actual, expected)) throw new InvalidOperationException(name);
        }

        ComponentSet? Decide(CheckContext? context, VerifiedSuccessor? proof) =>
            GenerationDecision.Recommend(context, active, before, after, proof, null);
        ComponentSet? Target(ComponentSet candidate, MozillaRuntimeBuild? profile = null) =>
            GenerationDecision.Recommend(due, active, before, candidate,
                new(before, candidate), profile);

        Expect("later build", Decide(due, edge), after);
        var addonOnly = before with { TbSync = after.TbSync };
        Expect("verified XPI transition", Target(addonOnly), addonOnly);
        Expect("missing context", Decide(null, edge));
        Expect("early", Decide(due with { Due = false }, edge));
        Expect("manual", Decide(due with { Origin = CheckOrigin.Manual }, edge));
        Expect("unknown", Decide(due with { Origin = CheckOrigin.Unknown }, edge));
        Expect("failed", Decide(due with { Succeeded = false }, edge));
        Expect("no edge", Decide(due, null));
        Expect("reverse", Decide(due, new(after, before)));
        Expect("missing endpoint", Decide(due, edge with { To = null! }));
        Expect("different source", Decide(due, edge with { From = addonOnly }));
        Expect("installed", GenerationDecision.Recommend(due,
            active with { Source = AccountRuntimeSource.Installed }, before, after, edge, null));
        Expect("untrusted", GenerationDecision.Recommend(due,
            active with { Trusted = false }, before, after, edge, null));
        Expect("wrong active build", GenerationDecision.Recommend(due,
            active with { Build = after.Thunderbird }, before, after, edge, null));

        void Mismatch(string name, ComponentSet offer) =>
            Expect(name, GenerationDecision.Recommend(due, active, before, offer, edge, null));
        Mismatch("upstream", after with { TbSync = after.TbSync with { Version = "8.1" } });
        Mismatch("other bytes", after with { Eas = after.Eas with { Binding = "other" } });
        Mismatch("other runtime", after with { RuntimeBinding = "other" });
        Mismatch("other build", after with {
            Thunderbird = MozillaRuntimeBuild.Parse("140.1_20260103000000") });

        // Even a matching pair cannot override local structural or range checks.
        Expect("same", Target(before));
        Expect("repack", Target(before with { RuntimeBinding = "repacked" }));
        Expect("older build", Target(after with {
            Thunderbird = MozillaRuntimeBuild.Parse("140.1_20251231000000") }));
        Expect("older version", Target(after with {
            Thunderbird = MozillaRuntimeBuild.Parse("140.0_20260201000000") }));
        Expect("profile ahead", Target(after, MozillaRuntimeBuild.Parse("140.2_20260201000000")));
        Expect("no build", Target(after with { Thunderbird = MozillaRuntimeBuild.Parse("140.2") }));
        Expect("no bridge", Target(after with { Bridge = null! }));
        Expect("swapped", Target(after with { TbSync = after.Eas, Eas = after.TbSync }));
        Expect("no binding", Target(after with { Eas = after.Eas with { Binding = " " } }));
        Expect("no version", Target(after with { Bridge = after.Bridge with { Version = "" } }));
        var tooNew = AccountAddonCompatibility.Parse("140.2", "140.*");
        Expect("sync minimum", Target(after with { TbSync = after.TbSync with { Range = tooNew } }));
        Expect("eas maximum", Target(after with { Eas = after.Eas with {
            Range = AccountAddonCompatibility.Parse("140.0", "140.0") } }));
        Expect("bridge minimum", Target(after with { Bridge = after.Bridge with { Range = tooNew } }));
        Expect("wildcard limit", Target(after with {
            Thunderbird = MozillaRuntimeBuild.Parse("141.0_20260201000000") }));
        Expect("same runtime, inconsistent build", Target(after with { RuntimeBinding = before.RuntimeBinding }));
        Expect("same extension, inconsistent version", Target(after with {
            TbSync = after.TbSync with { Binding = before.TbSync.Binding } }));
        Expect("same extension, inconsistent range", Target(after with {
            Bridge = after.Bridge with { Range = range } }));

        // Versions as seen in Direct 2.0.34 and the proposed set. These are
        // synthetic bindings and a hypothetical edge, not release approval.
        var provider = AccountAddonCompatibility.Parse("153.0", "158.*");
        var shipped = before with {
            Thunderbird = MozillaRuntimeBuild.Parse("158.0.1_20261019221403"),
            RuntimeBinding = "runtime-158",
            TbSync = before.TbSync with { Version = "5.3.8.4", Range = provider, Binding = "tb-4" },
            Eas = before.Eas with { Version = "5.3.11.2", Range = provider, Binding = "eas-2" },
            Bridge = before.Bridge with { Version = "1.2.6", Binding = "bridge-6" }
        };
        var proposed = shipped with {
            TbSync = shipped.TbSync with { Version = "5.3.8.11", Binding = "tb-11" },
            Bridge = shipped.Bridge with { Version = "1.2.10", Binding = "bridge-10" }
        };
        ComponentSet? Trial(ComponentSet offer, VerifiedSuccessor? relation) =>
            GenerationDecision.Recommend(due, active with { Build = shipped.Thunderbird },
                shipped, offer, relation, shipped.Thunderbird);
        Expect("not an offer", Trial(proposed, null));
        Expect("both addons", Trial(proposed, new(shipped, proposed)), proposed);
        Expect("partial refresh", Trial(proposed with { Bridge = shipped.Bridge }, new(shipped, proposed)));
        var unsupported = proposed with {
            Thunderbird = MozillaRuntimeBuild.Parse("159.0_20261231000000"), RuntimeBinding = "runtime-159" };
        Expect("no minimum fallback", Trial(unsupported, new(shipped, unsupported)));
        Console.WriteLine($"GENERATION272 passed={checkedCases.Count} synthetic=true");
    }
}
