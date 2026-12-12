using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DavFileDownloadStageTests
{
    internal static Task ProtectedStageAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-stage-");
        try
        {
            var first = Enumerable.Repeat((byte)79, DavFileDownloadStage.BlockBytes).ToArray();
            byte[] tail = [1, 2, 3];
            var sha = Sha(first.Concat(tail).ToArray());
            var scope = new DavFileDownloadStageScope(new string('a', 64), new string('b', 32), DavFileDirection.PhotoDownload,
                "https://cloud.example/base/Photos/one.jpg", first.LongLength + tail.Length, "\"first\"");
            var id = Guid.NewGuid().ToString("N");
            var protector = new Protector();
            var current = true;
            void RequireCurrent() { if (!current) throw new OperationCanceledException(); }
            DavFileDownloadStage Open(string stageId, DavFileDownloadStageScope binding, AtomicStore? store = null) =>
                new(root.FullName, stageId, binding, protector, RequireCurrent, store);
            using (var stage = Open(id, scope))
            {
                TestAssert.Throws<IOException>(() => Open(id, scope).Dispose(), "A second writer acquired a live stage.");
                TestAssert.Throws<InvalidDataException>(() => stage.Append(tail), "A short non-final block became durable.");
                stage.Append(first);
                TestAssert.That(stage.DurableBytes == first.Length, "The committed head did not advance by the full block.");
            }
            using (var resumed = Open(id, scope))
            {
                TestAssert.That(resumed.ReadPrefix() == new DavFileDownloadPrefix(first.Length, scope.StrongETag!, Sha(first)),
                    "The reopened prefix was not authenticated and hashed.");
                resumed.Append(tail);
                TestAssert.Throws<InvalidDataException>(() => resumed.ConfirmComplete(Sha(first)),
                    "A different transport digest authorized the staged bytes.");
                var verified = resumed.ConfirmComplete(sha);
                TestAssert.That(verified == new DavFileDownloadResult(scope.Size, sha, scope.StrongETag),
                    "Stored original bytes did not validate against the transport digest.");
                using var target = new MemoryStream();
                resumed.CopyVerifiedToUnpublished(verified, target);
                TestAssert.That(target.ToArray().SequenceEqual(first.Concat(tail)), "Target copy changed original data.");
                TestAssert.Throws<InvalidDataException>(() => resumed.CopyVerifiedToUnpublished(verified, target),
                    "A nonempty target was overwritten.");
                using var damaged = new DamagedReadback();
                TestAssert.Throws<InvalidDataException>(() => resumed.CopyVerifiedToUnpublished(verified, damaged),
                    "A target with the same length and damaged stored bytes received a positive readback.");
                if (OperatingSystem.IsWindows())
                {
                    var destination = Directory.CreateDirectory(Path.Combine(root.FullName, "destination")).FullName;
                    var occupied = Path.Combine(destination, "one.jpg");
                    File.WriteAllText(occupied, "foreign original");
                    using var directory = DeviceFileNativeDirectory.OpenExistingForReceive(destination);
                    using var prepared = directory.PrepareDavTarget(resumed, verified, RequireCurrent);
                    var preparedDirectory = Path.Combine(destination, prepared.FolderName);
                    TestAssert.That(prepared.Verified == verified && prepared.DestinationIdentity == directory.OriginalIdentity &&
                        prepared.DirectoryIdentity != prepared.DestinationIdentity &&
                        (prepared.FileIdentity.FileIdLow != 0 || prepared.FileIdentity.FileIdHigh != 0) &&
                        (File.GetAttributes(preparedDirectory) & FileAttributes.Hidden) != 0 &&
                        File.ReadAllText(occupied) == "foreign original", "Native preparation published or replaced a destination.");
                    TestAssert.Throws<IOException>(() => prepared.Publish(resumed, RequireCurrent),
                        "A real native rename replaced an occupied destination.");
                    TestAssert.That(File.ReadAllText(occupied) == "foreign original" &&
                        resumed.ReadTargetPreparation() is { PublicationStarted: true, Published: false },
                        "The foreign bytes or durable one-shot publication mark were lost.");
                }
            }
            TestAssert.Throws<InvalidDataException>(() => Open(id, scope with { Grant = new string('c', 32) }).Dispose(),
                "The stage was reopened with a foreign grant.");
            using (var resumed = Open(id, scope))
            {
                current = false;
                TestAssert.Throws<OperationCanceledException>(() => resumed.ConfirmComplete(sha), "A revoked completed stage retained read authority.");
                current = true;
            }
            var failed = Guid.NewGuid().ToString("N");
            var writes = 0;
            var lostHead = new AtomicStore(point =>
            {
                if (point == AtomicStore.WriteStage.TemporaryFlushed && ++writes == 3) throw new IOException("lost head commit");
            });
            using (var stage = Open(failed, scope, lostHead))
            {
                TestAssert.Throws<IOException>(() => stage.Append(first), "The head failure fixture did not run.");
                TestAssert.That(stage.DurableBytes == 0, "A sealed orphan was treated as durable progress.");
            }
            var orphanPath = Path.Combine(root.FullName, failed, "block-0.dpapi");
            var orphan = File.ReadAllBytes(orphanPath);
            using (var resumed = Open(failed, scope))
            {
                TestAssert.That(resumed.ReadPrefix() is null, "Reopen reported an orphan as a checkpoint.");
                var different = (byte[])first.Clone();
                different[0] ^= 0x80;
                TestAssert.Throws<InvalidDataException>(() => resumed.Append(different), "Different bytes replaced a sealed orphan.");
                resumed.Append(first);
                TestAssert.That(File.ReadAllBytes(orphanPath).SequenceEqual(orphan) && resumed.ReadPrefix()?.Sha256 == Sha(first),
                    "Authentic retransmission did not recover the head without rewriting the block.");
            }

            var weakId = Guid.NewGuid().ToString("N");
            var weakScope = scope with { StrongETag = null };
            using (var stage = Open(weakId, weakScope)) stage.Append(first);
            using (var resumed = Open(weakId, weakScope))
            {
                TestAssert.Throws<InvalidDataException>(() => resumed.ReadPrefix(), "A weak prefix gained conditional read authority.");
                TestAssert.Throws<InvalidDataException>(() => resumed.Append(tail), "An incomplete stage without a strong tag appended on reopen.");
            }
            var other = Path.Combine(root.FullName, id, "block-0.dpapi");
            File.Copy(orphanPath, other, overwrite: true);
            using (var reopened = Open(id, scope))
                TestAssert.Throws<InvalidDataException>(() => reopened.ConfirmComplete(sha), "A protected block from another stage was accepted.");
            var ciphertext = Convert.FromBase64String(File.ReadAllText(orphanPath));
            ciphertext[^1] ^= 1;
            File.WriteAllText(orphanPath, Convert.ToBase64String(ciphertext));
            using (var reopened = Open(failed, scope))
                TestAssert.Throws<CryptographicException>(() => reopened.ReadPrefix(), "A damaged ciphertext produced a positive prefix.");
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    internal static Task TargetPreparationAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-file-dav-target-plan-");
        try
        {
            var scope = new DavFileDownloadStageScope(new string('f', 64), new string('8', 32), DavFileDirection.PhotoDownload,
                "https://cloud.example/base/Photos/K%C3%B6ln.jpg", 0, "\"empty\"");
            var id = Guid.NewGuid().ToString("N");
            var protector = new Protector();
            var destination = new DavLocalFolder(@"C:\Fixture\Photos", @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\Fixture\Photos",
                new(17, 1, 2), 4);
            var file = new DeviceFileNativeDirectory.Identity(17, 7, 5);
            var receipt = new DavFileDownloadResult(0, Sha([]), scope.StrongETag);
            DavFileDownloadStage Open() => new(root.FullName, id, scope, protector, () => { });
            DavFileTargetPreparation plan;
            using (var stage = Open())
            {
                TestAssert.Throws<InvalidDataException>(() => stage.PlanTarget(destination, receipt), "Unverified bytes planned publication.");
                stage.ConfirmComplete(receipt.Sha256);
                plan = stage.PlanTarget(destination, receipt);
                TestAssert.That(plan.FinalName == "Köln.jpg" && plan.FileIdentity is null, "The original leaf or preparation phase was lost.");
            }
            DavFileTargetPreparation prepared;
            using (var stage = Open())
            {
                TestAssert.That(stage.ReadTargetPreparation() == plan, "The original target intent did not survive reopen.");
                TestAssert.Throws<InvalidOperationException>(() => stage.PlanTarget(destination, receipt),
                    "Uncertain preparation authorized another native create.");
                var leaf = "\\" + plan.PrivateName;
                var directory = new DavLocalFolder(destination.Path + leaf, destination.VolumePath + leaf, new(17, 4, 6), 9);
                TestAssert.Throws<InvalidDataException>(() => stage.RecordPreparedTarget(plan,
                    directory with { VolumePath = destination.VolumePath + @"\foreign" }, file, 18),
                    "A different private directory became the preparation witness.");
                TestAssert.Throws<InvalidDataException>(() => stage.RecordPreparedTarget(plan, directory, file with { VolumeSerial = 99 }, 18),
                    "A file from a different volume acquired the target proof.");
                prepared = stage.RecordPreparedTarget(plan, directory, file, 18);
            }
            using (var stage = Open())
            {
                TestAssert.That(stage.ReadTargetPreparation() == prepared && prepared.FileIdentity == file,
                    "A prepared native file lost its exact encrypted target witness.");
                TestAssert.Throws<InvalidDataException>(() => stage.RecordPublishedTarget(prepared, file, 18, receipt),
                    "A prepared but unstarted target gained a positive publication receipt.");
                var started = stage.StartTargetPublication(prepared, receipt);
                TestAssert.That(started.PublicationStarted && !started.Published, "The armed native action already claimed publication.");
                TestAssert.Throws<InvalidOperationException>(() => stage.StartTargetPublication(started, receipt),
                    "The native publication intent could arm twice.");
            }
            using (var stage = Open())
            {
                var started = stage.ReadTargetPreparation()!;
                TestAssert.That(started.PublicationStarted && !started.Published, "The pending native intent was not durable.");
                TestAssert.Throws<InvalidDataException>(() => stage.RecordPublishedTarget(started, file with { FileIdLow = 9 }, 18, receipt),
                    "A foreign final file was recognized as the native publication.");
                TestAssert.Throws<InvalidDataException>(() => stage.RecordPublishedTarget(started, file, 19, receipt),
                    "A changed native file generation was recognized as the native publication.");
                stage.RecordPublishedTarget(started, file, 18, receipt);
            }
            using (var stage = Open())
                TestAssert.That(stage.ReadTargetPreparation() is { PublicationStarted: true, Published: true },
                    "An exact final readback did not complete the durable receipt.");
            VerifyLongTargetPreparation(root.FullName, scope, protector, 32);
            VerifyLongTargetPreparation(root.FullName, scope, protector, 160);
            VerifyMatchedTargetHoldsPreparation(root.FullName, scope, destination, protector);
            if (OperatingSystem.IsWindows())
            {
                VerifyNativeMatchingTarget(root.FullName, scope);
                VerifyNativePublicationRecovery(root.FullName, scope);
            }
        }
        finally { root.Delete(true); }
        return Task.CompletedTask;
    }

    private static void VerifyMatchedTargetHoldsPreparation(string root, DavFileDownloadStageScope basis,
        DavLocalFolder destination, ISecretProtector protector)
    {
        var scope = basis with { StrongETag = null };
        var receipt = new DavFileDownloadResult(0, Sha([]), null);
        var id = Guid.NewGuid().ToString("N");
        DavFileDownloadStage Open() => new(root, id, scope, protector, () => { });
        using (var stage = Open())
        {
            TestAssert.Throws<InvalidDataException>(() => stage.RecordMatchedTarget(receipt),
                "A target match was recorded without a verified original.");
            stage.ConfirmComplete(receipt.Sha256);
            stage.RecordMatchedTarget(receipt);
        }
        using (var stage = Open())
        {
            stage.RestartUnversionedDownload();
            stage.ConfirmComplete(receipt.Sha256);
            TestAssert.That(stage.ReadTargetPreparation() is null, "A match became an owned publication.");
            TestAssert.Throws<InvalidOperationException>(() => stage.PlanTarget(destination, receipt),
                "A reopened match authorized recreating a previously occupied name.");
        }
    }

    private static void VerifyLongTargetPreparation(string root, DavFileDownloadStageScope scope, ISecretProtector protector,
        int components)
    {
        var relative = string.Join('\\', Enumerable.Repeat(new string('原', 96), components));
        var folder = new DavLocalFolder(@"C:\" + relative, @"\\?\Volume{74decabe-b612-43ce-b7c1-a6d35ce1aa17}\" + relative,
            new(17, 1, 2), 4);
        var id = Guid.NewGuid().ToString("N");
        var receipt = new DavFileDownloadResult(0, Sha([]), scope.StrongETag);
        DavFileDownloadStage Open() => new(root, id, scope, protector, () => { });
        DavFileTargetPreparation started;
        using (var stage = Open())
        {
            stage.ConfirmComplete(receipt.Sha256);
            var plan = stage.PlanTarget(folder, receipt);
            var suffix = "\\" + plan.PrivateName;
            var child = new DavLocalFolder(folder.Path + suffix, folder.VolumePath + suffix, new(17, 4, 6), 9);
            var prepared = stage.RecordPreparedTarget(plan, child, new(17, 7, 5), 18);
            started = stage.StartTargetPublication(prepared, receipt);
        }
        using (var stage = Open())
            TestAssert.That(stage.ReadTargetPreparation() == started,
                "The full native folder witnesses did not survive the protected journal.");
    }

    private static void VerifyNativePublicationRecovery(string root, DavFileDownloadStageScope basis)
    {
        const string leaf = "Köln.jpg";
        var parent = Directory.CreateDirectory(Path.Combine(root, "native-recovery")).FullName;
        var final = Path.Combine(parent, leaf);
        var retained = Path.Combine(root, "retained-original.jpg");
        var original = RandomNumberGenerator.GetBytes(DavFileDownloadStage.BlockBytes + 3);
        var scope = basis with { Size = original.LongLength, StrongETag = "\"native-original\"" };
        var receipt = new DavFileDownloadResult(scope.Size, Sha(original), scope.StrongETag);
        var stageId = Guid.NewGuid().ToString("N");
        DavFileDownloadStage Open() => new(root, stageId, scope, new DpapiCurrentUserProtector(), () => { });

        using (var stage = Open())
        using (var destination = DeviceFileNativeDirectory.OpenExistingForReceive(parent))
        {
            stage.Append(original.AsSpan(0, DavFileDownloadStage.BlockBytes));
            stage.Append(original.AsSpan(DavFileDownloadStage.BlockBytes));
            stage.ConfirmComplete(receipt.Sha256);
            using var target = destination.PrepareDavTarget(stage, receipt, () => { });
            TestAssert.Throws<OperationCanceledException>(() => target.Publish(stage, () =>
            {
                if (Directory.EnumerateFiles(parent, leaf).Any())
                    throw new OperationCanceledException("simulated loss after native rename");
            }), "Lost native publication response was not reproduced.");
        }

        using var reopened = Open();
        using var recovery = DeviceFileNativeDirectory.OpenExistingForReceive(parent);
        TestAssert.That(reopened.ReadTargetPreparation() is { PublicationStarted: true, Published: false } &&
            reopened.ReadVerifiedOriginal() == receipt && File.ReadAllBytes(final).SequenceEqual(original),
            "The original bytes and pending publication did not survive reopening both native and DPAPI state.");

        var damaged = (byte[])original.Clone();
        damaged[^1] ^= 0x80;
        File.WriteAllBytes(final, damaged);
        TestAssert.Throws<InvalidDataException>(() => recovery.RecoverDavPublication(reopened, receipt, () => { }),
            "Recovery accepted equal-length damaged content at the original final name.");
        TestAssert.That(File.ReadAllBytes(final).SequenceEqual(damaged) && reopened.ReadTargetPreparation() is { Published: false },
            "Recovery repaired bytes or recorded publication without the expected hash.");
        File.WriteAllBytes(final, original);

        File.Move(final, retained);
        File.WriteAllBytes(final, original);
        TestAssert.Throws<InvalidDataException>(() => recovery.RecoverDavPublication(reopened, receipt, () => { }),
            "A different native file gained publication authority from equal bytes.");
        TestAssert.That(File.ReadAllBytes(final).SequenceEqual(original) && reopened.ReadTargetPreparation() is { Published: false },
            "Recovery changed the occupied name or recorded a foreign file.");
        File.Delete(final);
        File.Move(retained, final);

        TestAssert.That(recovery.RecoverDavPublication(reopened, receipt, () => { }) == receipt &&
            reopened.ReadTargetPreparation() is { Published: true } && File.ReadAllBytes(final).SequenceEqual(original),
            "Read-only recovery failed to recognize the exact original native file and its full SHA-256.");
    }

    private static void VerifyNativeMatchingTarget(string root, DavFileDownloadStageScope basis)
    {
        var parent = Directory.CreateDirectory(Path.Combine(root, "native-match")).FullName;
        var final = Path.Combine(parent, "Köln.jpg");
        byte[] original = [1, 2, 3];
        byte[] different = [1, 2, 4];
        var scope = basis with { Size = original.Length };
        using var stage = new DavFileDownloadStage(root, Guid.NewGuid().ToString("N"), scope, new DpapiCurrentUserProtector(), () => { });
        stage.Append(original);
        var receipt = stage.ConfirmComplete(Sha(original));
        using var destination = DeviceFileNativeDirectory.OpenExistingForReceive(parent);

        File.WriteAllBytes(final, different);
        TestAssert.Throws<InvalidDataException>(() => destination.MatchExistingDavTarget(stage, receipt, () => { }),
            "An equal-length foreign file acquired a positive match.");
        TestAssert.That(File.ReadAllBytes(final).SequenceEqual(different), "The existing different original was overwritten.");
        File.WriteAllBytes(final, original);
        TestAssert.That(destination.MatchExistingDavTarget(stage, receipt, () => { }) &&
            stage.ReadTargetPreparation() is null && Directory.EnumerateFileSystemEntries(parent).Single() == final,
            "A byte-equal target failed to match or gained a native preparation.");

        File.Delete(final);
        TestAssert.That(!destination.MatchExistingDavTarget(stage, receipt, () => { }), "A missing target was recognized as a match.");
        TestAssert.Throws<InvalidOperationException>(() => destination.PrepareDavTarget(stage, receipt, () => { }),
            "Matching equal bytes authorized a later native creation.");
        TestAssert.That(!Directory.EnumerateFileSystemEntries(parent).Any(), "A read-only match staged another copy.");
    }

    private static string Sha(byte[] value) => Convert.ToHexString(SHA256.HashData(value)).ToLowerInvariant();

    private sealed class DamagedReadback : MemoryStream
    {
        public override int Read(Span<byte> buffer)
        {
            var start = Position;
            var read = base.Read(buffer);
            if (start == 0 && read > 0) buffer[0] ^= 0x80;
            return read;
        }
    }

    private sealed class Protector : ISecretProtector
    {
        private readonly byte[] key = RandomNumberGenerator.GetBytes(32);
        public byte[] Protect(byte[] plain)
        {
            var result = new byte[plain.Length + 28];
            RandomNumberGenerator.Fill(result.AsSpan(0, 12));
            using var aes = new AesGcm(key, 16);
            aes.Encrypt(result.AsSpan(0, 12), plain, result.AsSpan(28), result.AsSpan(12, 16));
            return result;
        }

        public byte[] Unprotect(byte[] cipher)
        {
            var plain = new byte[cipher.Length - 28];
            using var aes = new AesGcm(key, 16);
            aes.Decrypt(cipher.AsSpan(0, 12), cipher.AsSpan(28), cipher.AsSpan(12, 16), plain);
            return plain;
        }
    }
}
