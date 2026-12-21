using System.Text.Json;

namespace MagnolieOrganizer.Windows;

internal sealed record PlaceMapPoint(string Destination, string Marker)
{
    internal static PlaceMapPoint? Read(JsonElement contact, string service)
    {
        if (service is not ("" or "auto" or "gnome-maps" or "google" or "openstreetmap") ||
            contact.ValueKind != JsonValueKind.Object || contact.EnumerateObject().Count() != 1 ||
            !contact.TryGetProperty("position", out var point) || point.ValueKind != JsonValueKind.Object ||
            point.EnumerateObject().Count() != 2 || !point.TryGetProperty("lat", out var y) ||
            !point.TryGetProperty("lon", out var x) || y.ValueKind != JsonValueKind.Number ||
            x.ValueKind != JsonValueKind.Number || !y.TryGetDouble(out var lat) || !x.TryGetDouble(out var lon) ||
            !double.IsFinite(lat) || Math.Abs(lat) > 90 || !double.IsFinite(lon) || Math.Abs(lon) > 180) return null;
        return new(FormattableString.Invariant($"{lat:F8},{lon:F8}"),
            FormattableString.Invariant($"https://www.openstreetmap.org/?mlat={lat:F8}&mlon={lon:F8}"));
    }
}
