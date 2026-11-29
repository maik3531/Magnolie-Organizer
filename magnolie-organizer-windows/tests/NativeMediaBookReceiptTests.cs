using System.Runtime.Versioning;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows.Tests;

[SupportedOSPlatform("windows")]
internal static class NativeMediaBookReceiptTests
{
    internal static async Task RealWriterAndReopenAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-media-book-receipt-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            const string text = """{"notizen":[],"einstellungen":{"papierkorb":{"an":true,"tage":30}}}""";
            var host = new PersonalActorNativeSaveHost(root, text);
            var path = host.DataPath;
            var fileStore = new AtomicStore();
            var encryption = new EncryptionService();
            void Unlock() => encryption.Unlock(fileStore.Read(path)!, PersonalActorNativeSaveHost.Password);
            NativeMediaBookReceipt.ReopenLease? Open(string version) =>
                NativeMediaBookReceipt.ReopenLease.OpenConfirmed(path, encryption, version);
            async Task<NativeBookSaveState> Save(int id)
            {
                var result = await host.SaveBridgeEnvelopeAsync(new JsonObject { ["cmd"] = "speichern", ["id"] = id, ["text"] = text });
                TestAssert.That(result["ok"]?.GetValue<bool>() is true, "Protected receipt lane changed the normal save result.");
                return host.Saved()!;
            }

            Unlock();
            var bootstrapVersion = NativeMediaBookPermit.VersionOf(host.Saved()!);
            TestAssert.That(Open(bootstrapVersion) is null,
                "A previously created encrypted primary acquired a receipt before a native Save.");
            var recorded = await Save(1);
            var originalVersion = NativeMediaBookPermit.VersionOf(recorded);
            var reopened = new PersonalActorNativeSaveHost(root, text, reopen: true);
            Unlock();
            TestAssert.That(reopened.Saved() is null && reopened.Source() != recorded.BookSource,
                "Durable media readback restored the former actor owner.");
            TestAssert.That(NativeMediaBookReceipt.ReopenLease.OpenConfirmed(path, new EncryptionService(), originalVersion) is null,
                "Locked startup adopted a media writer");
            var cipher = fileStore.Read(path)!;
            var originalLease = Open(originalVersion) ?? throw new InvalidOperationException("Exact media version had no lease.");
            using (originalLease)
            {
                originalLease.Require(originalVersion);
                TestAssert.Throws<InvalidDataException>(() => originalLease.Require(bootstrapVersion),
                    "The lease was used for a different media book version.");
                try
                {
                    fileStore.WriteRecoverableJson(path, cipher);
                    throw new InvalidOperationException("The held book lease permitted another writer.");
                }
                catch (Exception failure) when ((failure is IOException or UnauthorizedAccessException) &&
                    (failure.HResult & 0xffff) is 5 or 32 or 33) { }
                Unlock();
                TestAssert.Throws<InvalidDataException>(() => originalLease.Require(originalVersion),
                    "Reloading the same AES book revived the earlier lease.");
            }
            TestAssert.Throws<InvalidDataException>(() => originalLease.Require(originalVersion),
                "A disposed lease continued to authorize checks.");

            fileStore.WriteRecoverableJson(path, cipher);
            TestAssert.Throws<InvalidDataException>(() => Open(originalVersion)?.Dispose(),
                "Byte-identical substitution inherited the older receipt.");

            var replacement = await Save(2);
            Unlock();
            var replacementVersion = NativeMediaBookPermit.VersionOf(replacement);
            TestAssert.That(replacement.Sequence > recorded.Sequence && Open(originalVersion) is null,
                "A subsequent Save left older media evidence eligible.");
            using (var exact = Open(replacementVersion) ?? throw new InvalidOperationException("Current media version had no lease."))
                exact.Require(replacementVersion);
            var torn = new AtomicStore(stage =>
            {
                if (stage == AtomicStore.WriteStage.PrimaryReplaced) throw new IOException("Synthetic backup interruption");
            });
            cipher = fileStore.Read(path)!;
            TestAssert.Throws<IOException>(() => torn.WriteRecoverableJson(path, cipher),
                "Interrupted writer unexpectedly completed.");
            TestAssert.Throws<InvalidDataException>(() => Open(replacementVersion)?.Dispose(),
                "Torn same-byte pair inherited the last receipt.");

            // A held receipt directory is an auxiliary failure, not a book Save failure.
            var receiptDirectory = Path.Combine(root, "media-book-writer");
            using var held = File.Open(Path.Combine(receiptDirectory, ".lock"), FileMode.Open, FileAccess.Read, FileShare.None);
            _ = await Save(3);
            TestAssert.That(encryption.DecryptDataWithSession(fileStore.Read(path)!) == text,
                "A held receipt lock changed the committed book.");
        }
        finally { Directory.Delete(root, recursive: true); }
    }
}
