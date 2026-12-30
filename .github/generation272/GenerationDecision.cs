#nullable enable
using System;

namespace MagnolieOrganizer.Windows;

// #272: native request context after the existing scheduling gate.
internal enum CheckOrigin { Unknown, Manual, Scheduled }
internal sealed record CheckContext(CheckOrigin Origin, bool Due, bool Succeeded);

// Binding is an opaque identity of the checked artifact, never a path or URL.
internal sealed record IntegratedAddon(string Id, string Version, string Binding,
    AccountAddonCompatibility Range);
internal sealed record ComponentSet(MozillaRuntimeBuild Thunderbird, string RuntimeBinding,
    IntegratedAddon TbSync, IntegratedAddon Eas, IntegratedAddon Bridge);

// Only the unique, directed result of upstream verification may enter here.
// No deserialization from the UI or from an unverified offer.
internal sealed record VerifiedSuccessor(ComponentSet From, ComponentSet To);

internal static class GenerationDecision
{
    internal static ComponentSet? Recommend(CheckContext? check,
        AccountRuntimeCandidate? active, ComponentSet? current, ComponentSet? offered,
        VerifiedSuccessor? successor, MozillaRuntimeBuild? profile)
    {
        if (check is not { Origin: CheckOrigin.Scheduled, Due: true, Succeeded: true } ||
            active is not { Source: AccountRuntimeSource.Managed, Trusted: true } ||
            current is null || offered is null || successor is null ||
            active.Build != current.Thunderbird ||
            successor.From != current || successor.To != offered ||
            !Compatible(current) || !Compatible(offered) ||
            (current.RuntimeBinding == offered.RuntimeBinding && current.Thunderbird != offered.Thunderbird) ||
            !Consistent(current.TbSync, offered.TbSync) ||
            !Consistent(current.Eas, offered.Eas) ||
            !Consistent(current.Bridge, offered.Bridge))
            return null;

        var target = offered.Thunderbird;
        if (target.CompareTo(current.Thunderbird) < 0 ||
            (profile != null && target.CompareTo(profile) < 0))
            return null;

        // A repack alone is not a new generation. Only the verified edge
        // establishes direction for changes to integrated XPI versions.
        if (target == current.Thunderbird &&
            current.TbSync.Version == offered.TbSync.Version &&
            current.Eas.Version == offered.Eas.Version &&
            current.Bridge.Version == offered.Bridge.Version)
            return null;
        return offered;
    }

    // The same verified artifact cannot claim a different manifest or range.
    private static bool Consistent(IntegratedAddon old, IntegratedAddon next) =>
        old.Binding != next.Binding || old == next;

    private static bool Compatible(ComponentSet set)
    {
        if (set.Thunderbird is not { Version: { Revision: >= 0 } version,
                BuildId: >= 10000000000000 and <= 99999999999999 } ||
            string.IsNullOrWhiteSpace(set.RuntimeBinding))
            return false;

        bool Supports(IntegratedAddon? addon, string expectedId) =>
            addon is { Version.Length: > 0 and <= 128, Range.Minimum: not null } &&
            addon.Id == expectedId && !string.IsNullOrWhiteSpace(addon.Version) &&
            !string.IsNullOrWhiteSpace(addon.Binding) &&
            addon.Range.Supports(version);

        return Supports(set.TbSync, "tbsync@jobisoft.de") &&
            Supports(set.Eas, "eas4tbsync@jobisoft.de") &&
            Supports(set.Bridge, "magnolie-bridge@magnolie-organizer.org");
    }
}
