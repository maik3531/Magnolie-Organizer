using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed record NativeMediaBackupMaintenanceResult(bool Attempted, bool Compressed, string State);

internal sealed partial class TelefonStore
{
    // Fair rotation is only a bounded in-memory scheduling hint. It carries no
    // file, version, expiry or deletion authority and never changes the catalog.
    private readonly Dictionary<string, int> nativeBackupCompressionCursors = new(StringComparer.Ordinal);

    internal NativeMediaBackupMaintenanceResult CompressNativeMediaBackupOnce(NativeMediaBackupParent parent,
        NativeBackupIdlePermit permit, long nowMs, int retentionDays, Action? onAttempt = null)
    {
        ArgumentNullException.ThrowIfNull(parent); ArgumentNullException.ThrowIfNull(permit);
        void Current()
        {
            NativeMediaWorkGate.RequireMaintenance();
            permit.Require();
            if (RestoreFenced) throw DeviceFileControl.Error("media_backup_native_permit_changed");
        }
        Current();
        // The native maintenance lane excludes all catalog/source/restore work.
        // Do not hold store.gate while hashing, compressing or reading back data.
        using var catalog = new MediaBackupCatalog(this, parent, Current, create: false);
        return catalog.CompressOnce(nowMs, retentionDays, onAttempt);
    }

    private sealed partial class MediaBackupCatalog
    {
        private const long MetadataFileReserve = 16 * 1024;
        private const long MinimumDiskReserve = 1024L * 1024 * 1024;
        private static bool IsCompressed(JsonObject obj) => obj["compression"]?["phase"]?.GetValue<string>() == "published";

        private void ValidateCompression(JsonObject obj)
        {
            if (!obj.ContainsKey("compression")) return; // Original raw catalogs remain readable without migration.
            var value = TelefonProtocolContract.ExactObject(obj["compression"]!, "format", "codec", "name", "identity", "phase",
                "stored_size", "stored_sha256", "raw_retired", "raw_allocation", "stored_allocation", "metadata_bytes", "metadata_files");
            var phase = Text(value, "phase"); var name = Text(value, "name");
            var prefix = "object-" + Text(obj, "id") + "-";
            if (Number(value, "format") != 1 || Text(value, "codec") != NativeMediaBackupCompression.Format ||
                !obj["complete"]!.GetValue<bool>() || phase is not ("prepared" or "discarding" or "unprofitable" or "published") ||
                !name.StartsWith(prefix, StringComparison.Ordinal) || !name.EndsWith(".br", StringComparison.Ordinal) ||
                name.Length != prefix.Length + 32 + 3 || name.Substring(prefix.Length, 32).Any(c => !char.IsAsciiHexDigitLower(c)) ||
                Identity(value["identity"]!).VolumeSerial != folder.OriginalIdentity.VolumeSerial ||
                Identity(value["identity"]!) == Identity(obj["identity"]!) ||
                value["raw_retired"] is not JsonValue retired || !retired.TryGetValue<bool>(out var rawRetired) ||
                Number(value, "metadata_bytes") < 0 || Number(value, "metadata_files") is < 0 or > 16384)
                throw DeviceFileControl.Error("media_backup_compression_invalid");
            _ = DeviceFileNativeDirectory.ReceiveLeaf(name);
            if (phase == "published")
            {
                if (Number(value, "stored_size") <= 0 || Number(value, "stored_size") >= Number(obj, "size") ||
                    !DeviceFileControl.Hash(Text(value, "stored_sha256")) || Number(value, "raw_allocation") <= 0 ||
                    Number(value, "stored_allocation") < 0)
                    throw DeviceFileControl.Error("media_backup_compression_invalid");
            }
            else if (Number(value, "stored_size") != 0 || value["stored_sha256"] is not null || rawRetired ||
                Number(value, "raw_allocation") != 0 || Number(value, "stored_allocation") != 0)
                throw DeviceFileControl.Error("media_backup_compression_invalid");
        }

        private static NativeMediaBackupBytes.VerifiedRaw StoredCompression(JsonObject obj)
        {
            var value = obj["compression"]!.AsObject();
            return new(Identity(value["identity"]!), Number(value, "stored_size"), Text(value, "stored_sha256"));
        }

        private DeviceFileNativeDirectory.DeviceFileNativeStagedFile OpenCompression(JsonObject obj, bool prepared = false)
        {
            Current(); var value = obj["compression"]!.AsObject();
            var name = Text(value, "name"); var identity = Identity(value["identity"]!);
            if (!prepared) return folder.OpenOriginalStagedFile(name, identity, Number(value, "stored_size"), Text(value, "stored_sha256"), Current);
            var observed = folder.ObserveManagedFile(name, Current) ?? throw DeviceFileControl.Error("media_backup_original_candidate_required");
            if (observed.Identity != identity || observed.Size > Number(obj, "size"))
                throw DeviceFileControl.Error("media_backup_original_candidate_changed");
            return folder.OpenOriginalStagedFile(name, identity, observed.Size, observed.Sha256, Current);
        }

        private void VerifyObject(JsonObject obj)
        {
            if (IsCompressed(obj))
            {
                using var held = OpenCompression(obj);
                _ = NativeMediaBackupCompression.Verify(held, StoredCompression(obj), Number(obj, "size"), Text(obj, "sha256"), Current);
            }
            else
            {
                using var held = OpenObject(obj);
                _ = NativeMediaBackupBytes.Verify(held, Number(obj, "size"), Text(obj, "sha256"), Current);
            }
        }

        private NativeMediaBackupBytes.VerifiedRaw RestoreCompressed(JsonObject obj,
            DeviceFileNativeDirectory.DeviceFileNativeStagedFile target, bool requireEmpty)
        {
            Current();
            if (target.Observe().Identity == Identity(obj["identity"]!))
                throw DeviceFileControl.Error("media_backup_new_candidate_required");
            using var held = OpenCompression(obj);
            return NativeMediaBackupCompression.RestoreOwnedCandidate(held, StoredCompression(obj), target,
                Number(obj, "size"), Text(obj, "sha256"), Current, requireEmpty);
        }

        private void EnsurePreparedRaw(JsonObject obj, NativeMediaBackupBytes.Input original)
        {
            if (!IsCompressed(obj)) return;
            using var raw = OpenObject(obj, prepared: true);
            _ = NativeMediaBackupBytes.ResumeOwnedCandidate(original, raw, Number(obj, "size"), Text(obj, "sha256"), Current);
            if (obj["compression"]!["raw_retired"]!.GetValue<bool>())
            {
                var next = state.DeepClone().AsObject();
                next["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"))
                    ["compression"]!["raw_retired"] = false;
                Commit(next);
            }
        }

        private void RequireCurrentSnapshot()
        {
            Current();
            if (!JsonNode.DeepEquals(ReadAnchor(), anchor)) throw DeviceFileControl.Error("media_backup_catalog_cas_conflict");
        }

        private JsonObject[] CompressionCandidates(long nowMs, int retentionDays)
        {
            Current();
            if (retentionDays is not (0 or 90 or 365) || nowMs is < 1 or > NativeMediaBackupPolicy.MaximumTimestampMs) return [];
            var pending = Pending(state).OfType<JsonObject>().Select(value => Text(value, "object_key")).ToHashSet(StringComparer.Ordinal);
            var refs = state["versions"]!.AsArray().OfType<JsonObject>().GroupBy(value => Text(value, "object_key"))
                .ToDictionary(group => group.Key, group => group.ToArray(), StringComparer.Ordinal);
            var candidates = new List<(long Saved, JsonObject Object)>();
            foreach (var obj in state["objects"]!.AsArray().OfType<JsonObject>())
            {
                var key = Text(obj, "id");
                if (pending.Contains(key) || !obj["complete"]!.GetValue<bool>() || Number(obj, "size") == 0 ||
                    !refs.TryGetValue(key, out var references) || references.Any(value => value["provenance"]!.AsObject().ContainsKey("kind"))) continue;
                var newest = references.Max(value => Number(value, "saved_ms"));
                if (!NativeMediaBackupPolicy.ColdAgeEligible(newest, nowMs, retentionDays) ||
                    retentionDays != 0 && nowMs - newest >= retentionDays * NativeMediaBackupPolicy.DayMs) continue;
                var compression = obj["compression"] as JsonObject;
                if (compression is not null && (Text(compression, "phase") == "unprofitable" ||
                    Text(compression, "phase") == "published" && compression["raw_retired"]!.GetValue<bool>())) continue;
                candidates.Add((newest, obj));
            }
            return candidates.OrderBy(value => value.Saved).ThenBy(value => Text(value.Object, "id"), StringComparer.Ordinal)
                .Select(value => value.Object).ToArray();
        }

        private long SnapshotAllocationBudget(long unit)
        {
            if (unit <= 0) throw DeviceFileControl.Error("media_backup_volume_space_invalid");
            var bytes = TelefonCrypto.Canonical(state);
            try
            {
                // This pass changes one fixed-size compression record only.
                // Reserve its full overhead, encryption and revision growth.
                var maximum = Math.Min(MaxSnapshotBytes, checked(bytes.LongLength + 4096 + 28));
                return checked(((maximum + unit - 1) / unit) * unit);
            }
            finally { CryptographicOperations.ZeroMemory(bytes); }
        }

        private long CompressionOverhead(JsonObject compression, long unit, int remainingSnapshots)
        {
            var now = folder.BackupMetadataFootprint(Current);
            var before = Number(compression, "metadata_bytes"); var files = Number(compression, "metadata_files");
            if (now.AllocatedBytes < before || now.Files < files)
                throw DeviceFileControl.Error("media_backup_metadata_allocation_changed");
            return checked(now.AllocatedBytes - before + (now.Files - files + remainingSnapshots + 1) * MetadataFileReserve +
                remainingSnapshots * SnapshotAllocationBudget(unit));
        }

        private static bool AllocationWorthwhile(long raw, long stored, long overhead)
            => raw > 0 && stored >= 0 && overhead >= 0 && (decimal)stored + overhead <= (decimal)raw * 9 / 10;

        internal NativeMediaBackupMaintenanceResult CompressOnce(long nowMs, int retentionDays, Action? onAttempt)
        {
            RequireCurrentSnapshot(); var candidates = CompressionCandidates(nowMs, retentionDays);
            if (candidates.Length == 0) return new(false, false, "no_candidate");
            int cursor;
            lock (store.gate)
            {
                cursor = store.nativeBackupCompressionCursors.GetValueOrDefault(scope) % candidates.Length;
                if (store.nativeBackupCompressionCursors.ContainsKey(scope) || store.nativeBackupCompressionCursors.Count < MaxRecords)
                    store.nativeBackupCompressionCursors[scope] = (cursor + 1) % candidates.Length;
            }
            var obj = candidates[cursor];
            onAttempt?.Invoke(); // Budget is consumed even if the first native read or subsequent commit fails.
            RequireCurrentSnapshot();
            if (IsCompressed(obj)) return FinishInterruptedCompression(obj);
            using var raw = OpenObject(obj);
            _ = NativeMediaBackupBytes.Verify(raw, Number(obj, "size"), Text(obj, "sha256"), Current);
            if (obj["compression"]?["phase"]?.GetValue<string>() == "discarding")
            {
                using var discarded = OpenCompression(obj, prepared: true);
                return MarkUnprofitable(obj, discarded);
            }
            var space = folder.BackupVolumeSpace();
            var reserve = checked(3 * SnapshotAllocationBudget(space.AllocationUnitBytes) + 4 * MetadataFileReserve);
            if (space.AvailableBytes < checked(Number(obj, "size") + reserve + MinimumDiskReserve))
                throw DeviceFileControl.Error("media_backup_insufficient_space");
            var rawAllocation = raw.AllocatedBytes();
            DeviceFileNativeDirectory.DeviceFileNativeStagedFile candidate;
            if (obj["compression"] is null)
            {
                var before = folder.BackupMetadataFootprint(Current);
                Current(); var name = "object-" + Text(obj, "id") + "-" + Guid.NewGuid().ToString("N") + ".br";
                candidate = folder.CreateStagedFile(name);
                try
                {
                    var compression = new JsonObject { ["format"] = 1, ["codec"] = NativeMediaBackupCompression.Format,
                        ["name"] = name, ["identity"] = Identity(candidate.Observe().Identity), ["phase"] = "prepared",
                        ["stored_size"] = 0, ["stored_sha256"] = null, ["raw_retired"] = false,
                        ["raw_allocation"] = 0, ["stored_allocation"] = 0,
                        ["metadata_bytes"] = before.AllocatedBytes, ["metadata_files"] = before.Files };
                    var next = state.DeepClone().AsObject();
                    next["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"))["compression"] = compression;
                    Commit(next); // Exact candidate FID is durable BEFORE its first payload byte.
                    obj = state["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"));
                }
                catch { candidate.Dispose(); throw; }
            }
            else candidate = OpenCompression(obj, prepared: true);
            using (candidate)
            {
                NativeMediaBackupBytes.VerifiedRaw stored;
                try { stored = NativeMediaBackupCompression.Compress(raw, candidate, Number(obj, "size"), Text(obj, "sha256"), Current); }
                catch (NativeMediaBackupCompression.NotWorthwhileException) { return MarkUnprofitable(obj, candidate); }
                Current();
                if (!AllocationWorthwhile(rawAllocation, candidate.AllocatedBytes(),
                    CompressionOverhead(obj["compression"]!.AsObject(), space.AllocationUnitBytes, remainingSnapshots: 2)))
                    return MarkUnprofitable(obj, candidate);
                var next = state.DeepClone().AsObject();
                var compression = next["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"))["compression"]!.AsObject();
                compression["phase"] = "published"; compression["stored_size"] = stored.Size; compression["stored_sha256"] = stored.Sha256;
                compression["raw_allocation"] = rawAllocation; compression["stored_allocation"] = candidate.AllocatedBytes();
                Commit(next); // Encrypted snapshot, protected anchor CAS and native readback precede any raw retirement.
                obj = state["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"));
                return RetireVerifiedRaw(obj, raw, candidate);
            }
        }

        private NativeMediaBackupMaintenanceResult MarkUnprofitable(JsonObject obj, DeviceFileNativeDirectory.DeviceFileNativeStagedFile candidate,
            DeviceFileNativeDirectory.DeviceFileNativeStagedFile? raw = null)
        {
            RequireCurrentSnapshot();
            if (IsCompressed(obj))
            {
                if (raw is null) throw DeviceFileControl.Error("media_backup_original_representation_required");
                _ = NativeMediaBackupBytes.Verify(raw, Number(obj, "size"), Text(obj, "sha256"), Current);
                // First durably switch the live representation back to the
                // verified raw FID. An interruption must never leave a published
                // compressed record pointing to a discarded container.
                var returned = state.DeepClone().AsObject();
                var record = returned["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"))["compression"]!.AsObject();
                record["phase"] = "discarding"; record["stored_size"] = 0; record["stored_sha256"] = null;
                record["raw_retired"] = false; record["raw_allocation"] = 0; record["stored_allocation"] = 0;
                Commit(returned);
            }
            candidate.ResetOwnedCompressionCandidate(Current);
            var next = state.DeepClone().AsObject();
            next["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"))["compression"]!["phase"] = "unprofitable";
            Commit(next); // Keep the exact empty FID and remember that this content did not save enough space.
            return new(true, false, "unprofitable");
        }

        private NativeMediaBackupMaintenanceResult FinishInterruptedCompression(JsonObject obj)
        {
            using var candidate = OpenCompression(obj);
            using var raw = OpenObject(obj, prepared: true);
            return RetireVerifiedRaw(obj, raw, candidate);
        }

        private NativeMediaBackupMaintenanceResult RetireVerifiedRaw(JsonObject obj,
            DeviceFileNativeDirectory.DeviceFileNativeStagedFile raw, DeviceFileNativeDirectory.DeviceFileNativeStagedFile compressed)
        {
            var proof = StoredCompression(obj);
            _ = NativeMediaBackupCompression.Verify(compressed, proof, Number(obj, "size"), Text(obj, "sha256"), Current);
            var observed = raw.Observe();
            if (observed.Identity != Identity(obj["identity"]!) || observed.Size != 0 && observed.Size != Number(obj, "size"))
                throw DeviceFileControl.Error("media_backup_original_representation_changed");
            if (observed.Size != 0) _ = NativeMediaBackupBytes.Verify(raw, Number(obj, "size"), Text(obj, "sha256"), Current);
            var allocation = observed.Size == 0 ? Number(obj["compression"]!.AsObject(), "raw_allocation") : raw.AllocatedBytes();
            var space = folder.BackupVolumeSpace();
            if (!AllocationWorthwhile(allocation, compressed.AllocatedBytes(),
                CompressionOverhead(obj["compression"]!.AsObject(), space.AllocationUnitBytes, remainingSnapshots: 1)))
            {
                if (observed.Size != 0) return MarkUnprofitable(obj, compressed, raw);
                // The exact raw FID was already durably retired by an earlier
                // admitted pass. Retain the fully verified container and finish
                // only its interrupted metadata; no further payload is removed.
            }
            if (space.AvailableBytes < checked(SnapshotAllocationBudget(space.AllocationUnitBytes) + MetadataFileReserve))
                throw DeviceFileControl.Error("media_backup_insufficient_space");
            // No codec/long data IO under this lock. The compressed and raw
            // descriptors remain held and forbid replacement/writes throughout.
            lock (store.gate)
            {
                RequireCurrentSnapshot();
                if (raw.Observe() != observed || compressed.Observe().Identity != proof.Identity)
                    throw DeviceFileControl.Error("media_backup_original_representation_changed");
                raw.RetireOwnedBackupRaw(Current);
                var next = state.DeepClone().AsObject();
                next["objects"]!.AsArray().OfType<JsonObject>().Single(value => Text(value, "id") == Text(obj, "id"))["compression"]!["raw_retired"] = true;
                Commit(next);
            }
            return new(true, true, "compressed");
        }
    }
}
