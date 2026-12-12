using System.Globalization;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Xml.Linq;

namespace MagnolieOrganizer.Windows;

internal sealed partial class NextcloudDavClient
{
    private static readonly HttpMethod UploadMkcol = new("MKCOL");
    private const int UploadInventoryLimit = 8 * 1024 * 1024;
    private static readonly XNamespace UploadDav = "DAV:";
    private sealed record NextcloudPartEvidence(int Bytes, string StrongETag);

    internal async Task<int> TransferNextcloudUploadPartsAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        using var journal = OpenNextcloudUploadJournal(folders, intent, privateRoot, protector, cancellationToken);
        if (journal.ReadAssembly() is not null)
            throw new InvalidDataException("dav_nextcloud_upload_assembly_already_started");
        var collectionPhase = journal.ReadCollection();
        if (collectionPhase == DavNextcloudCollectionPhase.Started)
            throw new InvalidDataException("dav_nextcloud_upload_collection_unconfirmed");

        var original = intent.Original;
        var grant = RequireFileGrant(folders, original.AccountRevision, original.Direction, original.GrantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: original.AccountRevision);
        var parts = intent.Nextcloud ?? throw new InvalidDataException("dav_original_upload_scope_changed");
        using var directory = grant.Local.OpenCurrent(original.Direction);
        void RequireCurrent()
        {
            _ = journal.ReadCollection();
            if (directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_source_changed");
        }
        using var source = directory.OpenDavUploadSource(original.Name, RequireCurrent);
        if (source.ObserveCollection() != original.Source || HashNativeUploadSource(source) != original.Sha256)
            throw new InvalidDataException("dav_original_upload_source_changed");
        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        if (collectionPhase == DavNextcloudCollectionPhase.Ready)
            await CreateNextcloudUploadCollectionAsync(intent, parts, context, transport, journal, source.Require, cancellationToken)
                .ConfigureAwait(false);

        var observed = await ObserveNextcloudUploadPartsAsync(intent, parts, null, context, transport, source.Require, cancellationToken)
            .ConfigureAwait(false) ?? throw new InvalidDataException("dav_nextcloud_upload_collection_unconfirmed");
        foreach (var (number, current) in observed)
        {
            var retained = journal.ReadPart(number);
            if (retained is null || retained.Phase == DavNextcloudPartPhase.Started ||
                (retained.ReadbackETag ?? retained.PutETag) is { } known && known != current.StrongETag)
                throw new InvalidDataException("dav_nextcloud_upload_part_unowned");
        }

        for (var number = 1; number <= parts.PartCount; number++)
        {
            source.Require();
            if (observed.TryGetValue(number, out var included))
            {
                if (journal.ReadPart(number)?.Phase == DavNextcloudPartPhase.Acknowledged)
                    await ConfirmNextcloudUploadPartAsync(intent, parts, number, included.StrongETag, context, transport, journal,
                        source.Require, cancellationToken).ConfigureAwait(false);
                continue;
            }

            var absence = await ObserveNextcloudUploadPartsAsync(intent, parts, number, context, transport, source.Require, cancellationToken)
                .ConfigureAwait(false);
            if (absence is not null) throw new InvalidDataException("dav_nextcloud_upload_part_unowned");
            await PutNextcloudUploadPartAsync(intent, parts.GetPart(number), number, context, transport, journal, source, cancellationToken)
                .ConfigureAwait(false);
            await ConfirmNextcloudUploadPartAsync(intent, parts, number, null, context, transport, journal, source.Require, cancellationToken)
                .ConfigureAwait(false);
        }
        source.Require();
        return parts.PartCount;
    }

    internal async Task<DavNextcloudAssemblyStatus> AssembleNextcloudUploadAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        using var journal = OpenNextcloudUploadJournal(folders, intent, privateRoot, protector, cancellationToken);
        if (journal.ReadCollection() != DavNextcloudCollectionPhase.Created)
            throw new InvalidDataException("dav_nextcloud_upload_collection_unconfirmed");
        var parts = intent.Nextcloud ?? throw new InvalidDataException("dav_original_upload_scope_changed");
        var original = intent.Original;
        var context = settingsStore!.Context(mailbox: false, expectedRevision: original.AccountRevision);
        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        var assembly = journal.ReadAssembly();
        if (assembly is null)
        {
            await MoveNextcloudAssemblyAsync(folders, intent, parts, context, transport, journal, cancellationToken).ConfigureAwait(false);
            assembly = journal.ReadAssembly();
        }
        var observed = await ReadUploadResourceAsync(intent.Stage, original.Source.Size, assembly?.ReadbackETag ?? assembly?.AckETag,
            context, transport, () => journal.ReadAssembly(), cancellationToken).ConfigureAwait(false);
        return journal.RecordAssemblyReadback(intent.Stage, observed.Method, observed.Status, observed.Bytes, observed.Sha256, observed.StrongETag);
    }

    internal Task<DavNextcloudPublicationStatus> PublishNextcloudOriginalAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        PublishNextcloudStageAsync(folders, intent, privateRoot, protector, false, cancellationToken);

    internal Task<DavNextcloudPublicationStatus> PublishNextcloudReplacementAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        PublishNextcloudStageAsync(folders, intent, privateRoot, protector, true, cancellationToken);

    // Called only for a named deletion; a missing scan entry cannot authorize it.
    internal async Task<DavNextcloudDeletePhase> DeleteNextcloudUploadOriginalAsync(DavFileFolderStore folders,
        string accountRevision, DavFileDirection direction, string grantRevision, string name, string privateRoot,
        ISecretProtector protector, CancellationToken cancellationToken)
    {
        RequireFileUploadLeaf(name, direction);
        DavFileFolderGrant DeletionGrant()
        {
            var current = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
            if (!current.ApplyDeletions) throw new InvalidOperationException("dav_original_upload_delete_not_enabled");
            return current;
        }

        var grant = DeletionGrant();
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        if (context.Settings.AccountType != "nextcloud") throw new InvalidDataException("dav_original_upload_scope_changed");
        var folder = FileCollectionUri(context, DavFileFolderStore.EncodeRemote(grant.Remote));
        var final = ResolveCollectionChild(folder, name);
        var account = settingsStore.WithDavFileAccount(accountRevision, identity => identity);
        using var directory = grant.Local.OpenCurrent(direction);
        void RequireCurrent()
        {
            if (DeletionGrant().Id != grant.Id ||
                directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_delete_scope_changed");
        }
        void RequireAbsent() => directory.RequireDavUploadNameAbsent(name, RequireCurrent);
        DavNextcloudUploadScope ResolveSavedScope(DavNextcloudUploadScope saved)
        {
            // Replan every URI with today's grant, while retaining the historical revision of the upload.
            var recorded = new DavFileUploadOriginal(name, final, accountRevision, direction, grant.Id, grantRevision, saved.Source, saved.Sha256);
            var plan = PlanFileUploadOriginal(folders, recorded, saved.Id, cancellationToken);
            return NextcloudScope(account, plan) with { GrantRevision = saved.GrantRevision };
        }

        var target = new DavNextcloudUploadName(account, grant.Id, direction, final.AbsoluteUri);
        using var journal = DavNextcloudUploadJournal.OpenForDeletion(privateRoot, target, grantRevision, protector, RequireCurrent, ResolveSavedScope);
        var phase = journal.ReadDeleteStatus();
        if (phase is DavNextcloudDeletePhase.Started or DavNextcloudDeletePhase.Conflict or DavNextcloudDeletePhase.Confirmed)
            return phase.Value;

        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        if (phase is null)
        {
            RequireAbsent();
            var own = journal.ReadDeleteVersion();
            var previous = await ReadUploadResourceAsync(final, own.Bytes, own.StrongETag, context,
                transport, RequireCurrent, cancellationToken).ConfigureAwait(false);
            if (previous.Sha256 != own.Sha256) throw new InvalidDataException("dav_original_upload_delete_version_changed");

            using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            using var delete = Request(HttpMethod.Delete, final, context);
            delete.Headers.IfMatch.Add(RequireStrongTag(own.StrongETag));
            RequireAbsent();
            journal.RecordDeleteStarted(final, own);
            RequireAbsent();
            inactivity.CancelAfter(UploadInactivity);
            using var response = await transport.SendAsync(delete, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
                .ConfigureAwait(false);
            RequireExactUploadResponse(response, delete);
            inactivity.Token.ThrowIfCancellationRequested();
            RequireAbsent();
            journal.RecordDeleteResponse(final, delete.Method, response.StatusCode);
            if (journal.ReadDeleteStatus() == DavNextcloudDeletePhase.Conflict) return DavNextcloudDeletePhase.Conflict;
        }

        var absence = await ReadUploadHeadAsync(final, context, transport, RequireAbsent, cancellationToken).ConfigureAwait(false);
        journal.RecordDeleteAbsence(final, HttpMethod.Head, absence);
        return DavNextcloudDeletePhase.Confirmed;
    }

    private async Task<DavNextcloudPublicationStatus> PublishNextcloudStageAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, bool replace, CancellationToken cancellationToken)
    {
        using var journal = OpenNextcloudUploadJournal(folders, intent, privateRoot, protector, cancellationToken);
        var predecessor = journal.ReadPredecessor();
        if (replace != (predecessor is not null))
            throw new InvalidDataException("dav_original_upload_publication_mode_changed");
        if (journal.ReadAssembly() is not { Phase: DavNextcloudAssemblyPhase.Verified, ReadbackETag: { } stageTag })
            throw new InvalidDataException("dav_nextcloud_upload_stage_without_strong_readback");

        var original = intent.Original;
        var context = settingsStore!.Context(mailbox: false, expectedRevision: original.AccountRevision);
        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        var publication = journal.ReadPublication();
        if (publication is null)
        {
            await MoveNextcloudStageAsync(folders, intent, context, transport, journal, stageTag, predecessor, cancellationToken)
                .ConfigureAwait(false);
            publication = journal.ReadPublication();
        }
        if (publication?.Phase == DavNextcloudPublicationPhase.Conflict) return publication;
        var expectedTag = publication?.Phase == DavNextcloudPublicationPhase.Verified ? publication.AckETag : null;
        var observed = await ReadUploadResourceAsync(original.Href, original.Source.Size, expectedTag, context, transport,
            () => journal.ReadPublication(), cancellationToken).ConfigureAwait(false);
        return journal.RecordPublicationReadback(original.Href, observed.Method, observed.Status, observed.Bytes,
            observed.Sha256, observed.StrongETag);
    }

    private static async Task MoveNextcloudStageAsync(DavFileFolderStore folders, DavFileUploadIntent intent, NextcloudMailboxContext context,
        HttpClient transport, DavNextcloudUploadJournal journal, string stageTag, DavNextcloudUploadPredecessor? predecessor,
        CancellationToken cancellationToken)
    {
        var original = intent.Original;
        var grant = RequireFileGrant(folders, original.AccountRevision, original.Direction, original.GrantRevision, cancellationToken);
        using var directory = grant.Local.OpenCurrent(original.Direction);
        void RequireCurrent()
        {
            _ = journal.ReadPublication();
            if (directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_source_changed");
        }
        using var source = directory.OpenDavUploadSource(original.Name, RequireCurrent);
        if (source.ObserveCollection() != original.Source || HashNativeUploadSource(source) != original.Sha256)
            throw new InvalidDataException("dav_original_upload_source_changed");

        using var move = Request(UploadMove, intent.Stage, context);
        move.Headers.Add("Destination", original.Href.AbsoluteUri);
        move.Headers.Add("Overwrite", predecessor is null ? "F" : "T");
        move.Headers.IfMatch.Add(RequireStrongTag(stageTag));

        UploadResourceReadback? previous = null;
        if (predecessor is null)
        {
            var status = await ReadUploadHeadAsync(original.Href, context, transport, source.Require, cancellationToken).ConfigureAwait(false);
            if (status == HttpStatusCode.OK)
            {
                journal.RecordPublicationAdmission(intent.Stage, original.Href, stageTag, HttpMethod.Head, status);
                return;
            }
            if (status != HttpStatusCode.NotFound) throw new InvalidDataException("dav_original_upload_final_not_free");
        }
        else
        {
            if (stageTag.IndexOfAny(['[', ']']) >= 0 || predecessor.StrongETag.IndexOfAny(['[', ']']) >= 0)
                throw new InvalidDataException("dav_nextcloud_upload_invalid_tagged_condition");
            move.Headers.Add("If", $"<{intent.Stage.AbsoluteUri}> ([{stageTag}]) <{original.Href.AbsoluteUri}> ([{predecessor.StrongETag}])");
            previous = await ReadUploadResourceAsync(original.Href, predecessor.Bytes, predecessor.StrongETag, context, transport,
                source.Require, cancellationToken).ConfigureAwait(false);
            if (previous.Sha256 != predecessor.Sha256) throw new InvalidDataException("dav_original_upload_predecessor_changed");
        }
        var stage = await ReadUploadResourceAsync(intent.Stage, original.Source.Size, stageTag, context, transport,
            source.Require, cancellationToken).ConfigureAwait(false);
        if (stage.Sha256 != original.Sha256) throw new InvalidDataException("dav_nextcloud_upload_stage_changed");

        source.Require();
        if (previous is null)
            journal.RecordPublicationAdmission(intent.Stage, original.Href, stageTag, HttpMethod.Head, HttpStatusCode.NotFound);
        else
            journal.RecordReplacementStarted(intent.Stage, original.Href, stageTag, previous.Method, previous.Status,
                previous.Bytes, previous.Sha256, previous.StrongETag);
        source.Require();
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        inactivity.CancelAfter(UploadInactivity);
        using var response = await transport.SendAsync(move, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(response, move);
        inactivity.Token.ThrowIfCancellationRequested();
        source.Require();
        var expected = predecessor is null ? HttpStatusCode.Created : HttpStatusCode.NoContent;
        journal.RecordPublicationResponse(intent.Stage, original.Href, move.Method, response.StatusCode,
            response.StatusCode == expected ? StrongUploadTag(response) : null);
    }

    private static async Task MoveNextcloudAssemblyAsync(DavFileFolderStore folders, DavFileUploadIntent intent, DavNextcloudUploadParts parts,
        NextcloudMailboxContext context, HttpClient transport, DavNextcloudUploadJournal journal, CancellationToken cancellationToken)
    {
        var original = intent.Original;
        var grant = RequireFileGrant(folders, original.AccountRevision, original.Direction, original.GrantRevision, cancellationToken);
        using var directory = grant.Local.OpenCurrent(original.Direction);
        void RequireCurrent()
        {
            _ = journal.ReadAssembly();
            if (directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_source_changed");
        }
        using var source = directory.OpenDavUploadSource(original.Name, RequireCurrent);
        if (source.ObserveCollection() != original.Source || HashNativeUploadSource(source) != original.Sha256)
            throw new InvalidDataException("dav_original_upload_source_changed");
        var observed = await ObserveNextcloudUploadPartsAsync(intent, parts, null, context, transport, source.Require, cancellationToken)
            .ConfigureAwait(false);
        if (observed is null || observed.Count != parts.PartCount)
            throw new InvalidDataException("dav_nextcloud_upload_assembly_parts_missing");
        foreach (var (number, current) in observed)
        {
            if (journal.ReadPart(number) is not { Phase: DavNextcloudPartPhase.Verified } saved ||
                saved.ReadbackETag != current.StrongETag)
                throw new InvalidDataException("dav_nextcloud_upload_assembly_part_changed");
        }

        if (await ReadUploadHeadAsync(intent.Stage, context, transport, source.Require, cancellationToken).ConfigureAwait(false)
            != HttpStatusCode.NotFound)
            throw new InvalidDataException("dav_nextcloud_upload_stage_not_free");
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var move = NextcloudUploadRequest(UploadMove, parts.AssemblySource, context, intent);
        move.Headers.Add("Overwrite", "F");
        source.Require();
        journal.RecordAssemblyStarted(parts.AssemblySource, intent.Stage);
        source.Require();
        inactivity.CancelAfter(UploadInactivity);
        using var response = await transport.SendAsync(move, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(response, move);
        inactivity.Token.ThrowIfCancellationRequested();
        source.Require();
        journal.RecordAssemblyCreated(parts.AssemblySource, intent.Stage, move.Method, response.StatusCode, StrongUploadTag(response));
    }

    private static async Task CreateNextcloudUploadCollectionAsync(DavFileUploadIntent intent, DavNextcloudUploadParts parts,
        NextcloudMailboxContext context, HttpClient transport, DavNextcloudUploadJournal journal, Action requireCurrent, CancellationToken cancellationToken)
    {
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var mkcol = NextcloudUploadRequest(UploadMkcol, parts.Collection, context, intent);
        requireCurrent();
        journal.RecordCollectionStarted(parts.Collection);
        requireCurrent();
        inactivity.CancelAfter(UploadInactivity);
        using var response = await transport.SendAsync(mkcol, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(response, mkcol);
        inactivity.Token.ThrowIfCancellationRequested();
        requireCurrent();
        journal.RecordCollectionCreated(parts.Collection, mkcol.Method, response.StatusCode);
    }

    private static async Task PutNextcloudUploadPartAsync(DavFileUploadIntent intent, DavNextcloudUploadParts.Part part, int number,
        NextcloudMailboxContext context, HttpClient transport, DavNextcloudUploadJournal journal,
        DeviceFileNativeDirectory.ManagedSource source, CancellationToken cancellationToken)
    {
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var body = new OriginalUploadBody(source, inactivity, part.Offset, part.Bytes);
        using var put = NextcloudUploadRequest(HttpMethod.Put, part.Href, context, intent);
        put.Version = HttpVersion.Version11;
        put.VersionPolicy = HttpVersionPolicy.RequestVersionExact;
        put.Headers.ConnectionClose = true;
        put.Headers.IfNoneMatch.Add(EntityTagHeaderValue.Any);
        put.Content = body;
        journal.RecordPartStarted(number, part.Href, PropFind, HttpStatusCode.NotFound);
        source.Require();
        inactivity.CancelAfter(UploadInactivity);
        try
        {
            using var response = await transport.SendAsync(put, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
                .ConfigureAwait(false);
            RequireExactUploadResponse(response, put);
            if (response.StatusCode != HttpStatusCode.Created)
                throw new InvalidDataException("dav_nextcloud_upload_part_unconfirmed");
            var sent = body.RequireCompletedWrite();
            inactivity.Token.ThrowIfCancellationRequested();
            source.Require();
            journal.RecordPartCreated(number, part.Href, put.Method, response.StatusCode, checked((int)sent.Bytes),
                sent.Sha256, StrongUploadTag(response));
        }
        finally { await body.StopAndDrainAsync().ConfigureAwait(false); }
    }

    private static async Task ConfirmNextcloudUploadPartAsync(DavFileUploadIntent intent, DavNextcloudUploadParts parts,
        int number, string? inventoryTag, NextcloudMailboxContext context, HttpClient transport,
        DavNextcloudUploadJournal journal, Action requireCurrent, CancellationToken cancellationToken)
    {
        var readback = await ObserveNextcloudUploadPartsAsync(intent, parts, number, context, transport, requireCurrent, cancellationToken)
            .ConfigureAwait(false);
        if (readback is null || !readback.TryGetValue(number, out var observed) ||
            (inventoryTag is not null && observed.StrongETag != inventoryTag))
            throw new InvalidDataException("dav_nextcloud_upload_part_changed");
        journal.RecordPartReadback(number, parts.GetPart(number).Href, PropFind, HttpStatusCode.MultiStatus, observed.Bytes, observed.StrongETag);
    }

    private static HttpRequestMessage NextcloudUploadRequest(HttpMethod method, Uri resource, NextcloudMailboxContext context,
        DavFileUploadIntent intent)
    {
        var request = Request(method, resource, context);
        request.Headers.Add("Destination", intent.Stage.AbsoluteUri);
        request.Headers.Add("OC-Total-Length", intent.Original.Source.Size.ToString(CultureInfo.InvariantCulture));
        return request;
    }

    private static async Task<Dictionary<int, NextcloudPartEvidence>?> ObserveNextcloudUploadPartsAsync(DavFileUploadIntent intent,
        DavNextcloudUploadParts parts, int? number, NextcloudMailboxContext context, HttpClient transport, Action requireCurrent,
        CancellationToken cancellationToken)
    {
        var target = number is int index ? parts.GetPart(index).Href : parts.Collection;
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var request = NextcloudUploadRequest(PropFind, target, context, intent);
        request.Headers.Add("Depth", number is null ? "1" : "0");
        request.Headers.AcceptEncoding.Add(new StringWithQualityHeaderValue("identity"));
        request.Content = XmlContent("<d:propfind xmlns:d=\"DAV:\"><d:prop><d:resourcetype/><d:getcontentlength/><d:getetag/></d:prop></d:propfind>");
        requireCurrent();
        inactivity.CancelAfter(UploadInactivity);
        using var response = await transport.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(response, request);
        inactivity.Token.ThrowIfCancellationRequested();
        requireCurrent();
        if (number is not null && response.StatusCode == HttpStatusCode.NotFound) return null;
        if (response.StatusCode != HttpStatusCode.MultiStatus || !IsIdentityEncoding(response.Content))
            throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
        var encoded = await ReadLimitedAsync(response, UploadInventoryLimit, inactivity.Token).ConfigureAwait(false);
        requireCurrent();
        return ParseNextcloudUploadParts(ParseXml(encoded), parts, number, cancellationToken);
    }

    private static Dictionary<int, NextcloudPartEvidence> ParseNextcloudUploadParts(XDocument xml, DavNextcloudUploadParts parts,
        int? requested, CancellationToken cancellationToken)
    {
        if (xml.Root?.Name != UploadDav + "multistatus") throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
        var limit = requested is null ? parts.PartCount + 3 : 1;
        var rows = Responses(xml).Take(limit + 1).ToArray();
        if (rows.Length == 0 || rows.Length > limit) throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
        var observed = new Dictionary<int, NextcloudPartEvidence>();
        var virtualNames = new HashSet<string>(StringComparer.Ordinal);
        var sawCollection = false;
        foreach (var row in rows)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var hrefs = row.Elements(UploadDav + "href").Take(2).ToArray();
            if (row.Parent != xml.Root || hrefs.Length != 1 || hrefs[0].HasElements)
                throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
            var href = hrefs[0].Value;
            if (ExactUploadHref(href, parts.Collection, allowMissingSlash: true))
            {
                if (requested is not null || sawCollection ||
                    !NextcloudUploadProperties(row).TryGetValue(UploadDav + "resourcetype", out var type) ||
                    type.Elements().Count() != 1 || type.Element(UploadDav + "collection") is null)
                    throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
                sawCollection = true;
                continue;
            }

            var leaf = href.AsSpan(href.LastIndexOf('/') + 1);
            if (requested is null && (leaf.SequenceEqual(".file") || leaf.SequenceEqual(".target")) &&
                ExactUploadHref(href, new Uri(parts.Collection, leaf.ToString())))
            {
                if (!virtualNames.Add(leaf.ToString())) throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
                continue;
            }
            if (leaf.Length != 5 || !int.TryParse(leaf, NumberStyles.None, CultureInfo.InvariantCulture, out var index) ||
                index < 1 || index > parts.PartCount || (requested is not null && requested != index))
                throw new InvalidDataException("dav_nextcloud_upload_part_scope_changed");
            var part = parts.GetPart(index);
            if (!ExactUploadHref(href, part.Href))
                throw new InvalidDataException("dav_nextcloud_upload_part_scope_changed");
            var properties = NextcloudUploadProperties(row);
            if (!properties.TryGetValue(UploadDav + "resourcetype", out var kind) || kind.HasElements || kind.Value.Length != 0 ||
                !properties.TryGetValue(UploadDav + "getcontentlength", out var size) || size.HasElements ||
                size.Value.Trim() != part.Bytes.ToString(CultureInfo.InvariantCulture) ||
                !properties.TryGetValue(UploadDav + "getetag", out var tag) || tag.HasElements)
                throw new InvalidDataException("dav_nextcloud_upload_part_changed");
            var strongTag = RequireStrongTag(tag.Value.Trim()).ToString();
            if (strongTag.Length > 1_024 || !observed.TryAdd(index, new(part.Bytes, strongTag)))
                throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
        }
        if (requested is null ? !sawCollection : observed.Count != 1)
            throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
        return observed;
    }

    private static bool ExactUploadHref(string href, Uri resource, bool allowMissingSlash = false) =>
        href == resource.AbsoluteUri || href == resource.AbsolutePath ||
        (allowMissingSlash && (href == resource.AbsoluteUri.TrimEnd('/') || href == resource.AbsolutePath.TrimEnd('/')));

    private static Dictionary<XName, XElement> NextcloudUploadProperties(XElement row)
    {
        if (row.Elements(UploadDav + "status").Any()) throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
        var seen = new HashSet<XName>();
        var success = new Dictionary<XName, XElement>();
        foreach (var stats in row.Elements(UploadDav + "propstat"))
        {
            var statuses = stats.Elements(UploadDav + "status").Take(2).ToArray();
            var props = stats.Elements(UploadDav + "prop").Take(2).ToArray();
            if (statuses.Length != 1 || statuses[0].HasElements || props.Length != 1)
                throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
            var tokens = statuses[0].Value.Split(' ', 3);
            if (tokens is not { Length: 3 } ||
                !tokens[0].StartsWith("HTTP/", StringComparison.Ordinal) || tokens[1] is not ("200" or "404"))
                throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
            foreach (var property in props[0].Elements())
            {
                if (!seen.Add(property.Name)) throw new InvalidDataException("dav_nextcloud_upload_inventory_invalid");
                if (tokens[1] == "200") success.Add(property.Name, property);
            }
        }
        return success;
    }
}
