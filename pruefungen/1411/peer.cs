using System.Text.Json.Nodes;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

internal static class SyntheticPeer1411
{
    static JsonObject Next() => JsonNode.Parse(Console.ReadLine()!)!.AsObject();
    static void Emit(JsonObject frame) { Console.WriteLine(frame.ToJsonString()); Console.Out.Flush(); }
    static string Hash(byte[] data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();
    internal static int Run()
    {
        var path = Path.GetTempFileName();
        try
        {
            File.WriteAllBytes(path, Enumerable.Range(0,65540).Select(i => (byte)(i & 255)).ToArray());
            var seed = Next();
            var now = seed["created_ms"]!.GetValue<long>();
            var manifest = DeviceFileOfferEnvelope.Validate(seed, "sender_fixture_01", "receiver_fixture_01", now);
            var file = manifest.Files.Single();
            if (Hash(File.ReadAllBytes(path)) != file.Sha256) throw new InvalidDataException("source");
            var offer = DeviceFileOfferEnvelope.Create(manifest, now);
            Emit(offer);
            var accepted = DeviceFileAcceptanceEnvelope.Parse(Next(), now);
            if (accepted.OfferId != offer["message_id"]!.GetValue<string>()) throw new InvalidDataException("offer id");
            using var stream = File.OpenRead(path);
            for (int i=0; i<2; ++i)
            {
                var message = Next();
                var request = DeviceFileChunkEnvelope.ParseRequest(message, now);
                if (request.ChunkIndex!=i || request.FileId!=file.Id || request.AcceptanceSha256!=accepted.AcceptanceSha256 ||
                    request.TransferId!=accepted.TransferId || request.ManifestSha256!=manifest.Fingerprint ||
                    request.PermissionEpoch!=accepted.PermissionEpoch || request.DestinationToken!=accepted.DestinationToken)
                    throw new InvalidDataException("request");
                var bytes = new byte[i==0 ? 65536 : 4];
                stream.ReadExactly(bytes);
                var body = message["body"]!.DeepClone().AsObject();
                body["request_id"] = request.RequestId;
                body["data_base64"] = Convert.ToBase64String(bytes);
                body["data_sha256"] = Hash(bytes);
                Emit(new JsonObject {
                    ["type"]="message", ["v"]=1, ["kind"]=DeviceFileChunkEnvelope.ResultKind,
                    ["message_id"]=Guid.NewGuid().ToString("D"), ["created_ms"]=now, ["expires_ms"]=request.Expires, ["body"]=body
                });
            }
            var saved = DeviceFileSavedEnvelope.Parse(Next(), manifest, accepted, now);
            if (stream.ReadByte()!=-1 || saved.Members.Single().Size!=65540 || saved.Members.Single().Sha256!=file.Sha256)
                throw new InvalidDataException("saved");
            Console.WriteLine("SAVED 65540");
            return 0;
        }
        finally { File.Delete(path); }
    }
}
