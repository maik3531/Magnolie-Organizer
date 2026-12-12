namespace MagnolieOrganizer.Windows;

internal enum DavFileUploadOutcome { AwaitingProof, MissingStage, Conflict, Matched, Published }

internal sealed partial class NextcloudDavClient
{
    internal Task<DavFileUploadOutcome> RunPreparedFileUploadAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        intent.Nextcloud is null
            ? RunPreparedGenericUploadAsync(folders, intent, privateRoot, protector, cancellationToken)
            : RunPreparedNextcloudUploadAsync(folders, intent, privateRoot, protector, cancellationToken);

    private async Task<DavFileUploadOutcome> RunPreparedGenericUploadAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        bool replace;
        using (var journal = OpenGenericUploadJournal(folders, intent, privateRoot, protector, cancellationToken, openExisting: true))
            replace = journal.ReadPredecessor() is not null;

        var stage = await PutAndReadBackGenericOriginalAsync(folders, intent, privateRoot, protector, cancellationToken).ConfigureAwait(false);
        if (stage.Phase == DavGenericPutPhase.Missing) return DavFileUploadOutcome.MissingStage;
        if (stage is not { Phase: DavGenericPutPhase.ReadBack, ReadbackETag: not null }) return DavFileUploadOutcome.AwaitingProof;

        var publication = await PublishGenericStageAsync(folders, intent, privateRoot, protector, replace, cancellationToken)
            .ConfigureAwait(false);
        return publication.Phase switch
        {
            DavGenericMovePhase.Verified => DavFileUploadOutcome.Published,
            DavGenericMovePhase.Matched => DavFileUploadOutcome.Matched,
            DavGenericMovePhase.Conflict => DavFileUploadOutcome.Conflict,
            _ => DavFileUploadOutcome.AwaitingProof
        };
    }

    private async Task<DavFileUploadOutcome> RunPreparedNextcloudUploadAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        bool replace;
        DavNextcloudAssemblyStatus? assembly;
        DavNextcloudPublicationStatus? publication;
        using (var journal = OpenNextcloudUploadJournal(folders, intent, privateRoot, protector, cancellationToken, openExisting: true))
        {
            replace = journal.ReadPredecessor() is not null;
            assembly = journal.ReadAssembly();
            publication = journal.ReadPublication();
            if (journal.ReadCollection() == DavNextcloudCollectionPhase.Started) return DavFileUploadOutcome.AwaitingProof;
        }

        if (publication is null)
        {
            if (assembly is null)
                await TransferNextcloudUploadPartsAsync(folders, intent, privateRoot, protector, cancellationToken).ConfigureAwait(false);
            if (assembly is null || assembly.Phase is DavNextcloudAssemblyPhase.Started or DavNextcloudAssemblyPhase.Acknowledged)
                assembly = await AssembleNextcloudUploadAsync(folders, intent, privateRoot, protector, cancellationToken).ConfigureAwait(false);
            if (assembly is not { Phase: DavNextcloudAssemblyPhase.Verified, ReadbackETag: not null })
                return DavFileUploadOutcome.AwaitingProof;
        }

        publication = await PublishNextcloudStageAsync(folders, intent, privateRoot, protector, replace, cancellationToken)
            .ConfigureAwait(false);
        return publication.Phase switch
        {
            DavNextcloudPublicationPhase.Verified => DavFileUploadOutcome.Published,
            DavNextcloudPublicationPhase.Matched => DavFileUploadOutcome.Matched,
            DavNextcloudPublicationPhase.Conflict => DavFileUploadOutcome.Conflict,
            _ => DavFileUploadOutcome.AwaitingProof
        };
    }
}
