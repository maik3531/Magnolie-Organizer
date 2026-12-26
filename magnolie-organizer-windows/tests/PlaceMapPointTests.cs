using System.Text.Json;

namespace MagnolieOrganizer.Windows.Tests;

internal static class PlaceMapPointTests
{
    internal static Task RunAsync()
    {
        static PlaceMapPoint? Read(string raw, string service = "auto")
        {
            using var json = JsonDocument.Parse(raw);
            return PlaceMapPoint.Read(json.RootElement, service);
        }
        const string point = """{"position":{"lat":51.17,"lon":-14.42}}""";
        foreach (var service in new[] { "auto", "gnome-maps", "google", "openstreetmap" })
        {
            var p = Read(point, service);
            if (p?.Destination != "51.17000000,-14.42000000" ||
                p.Marker != "https://www.openstreetmap.org/?mlat=51.17000000&mlon=-14.42000000")
                throw new Exception("Incorrect map point");
        }
        foreach (var bad in new[] { "true", "null", "\"51\"", "91", "-91", "1e900", "{}", "[]" })
            if (Read(point.Replace("51.17", bad)) != null) throw new Exception("Invalid latitude");
        if (Read(point.Replace("-14.42", "181")) != null || Read(point, "file:") != null ||
            Read(point.Replace("\"position\"", "\"ort\":\"x\",\"position\"")) != null ||
            Read(point.Replace("\"lat\"", "\"uri\":\"x\",\"lat\"")) != null)
            throw new Exception("Invalid map target");
        return Task.CompletedTask;
    }
}
