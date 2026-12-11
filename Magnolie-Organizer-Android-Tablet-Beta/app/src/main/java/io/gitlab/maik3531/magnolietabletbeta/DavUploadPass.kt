package io.gitlab.maik3531.magnolietabletbeta

/** Counts describe verified states and never claim that a byte was newly sent. */
internal data class DavUploadPassResult(val acknowledged: Int, val matched: Int, val held: Int)
internal data class DavDeletionPassResult(val acknowledged: Int, val absentWithoutAck: Int, val held: Int)

/** One pass over candidates from the same native upload selection. */
internal fun <Candidate> runDavUploadPass(
    candidates: List<Candidate>,
    cancellation: DavCancellation,
    publish: (Candidate) -> DavUploadJournal.Publication,
): DavUploadPassResult {
    var acknowledged = 0
    var matched = 0
    var held = 0
    for (candidate in candidates) {
        cancellation.check()
        try {
            if (publish(candidate).acknowledged) acknowledged++ else matched++
        } catch (error: DavAccountException) {
            if (error.code != "dav_original_source_changed") throw error
            held++
        } catch (error: DavException) {
            if (!davUploadFileHeld(error)) throw error
            held++
        }
    }
    cancellation.check()
    return DavUploadPassResult(acknowledged, matched, held)
}

private fun davUploadFileHeld(error: DavException): Boolean = when (error.code) {
    "dav_original_target_exists", "dav_original_changed", "dav_original_size_changed",
    "dav_original_etag_pending", "dav_original_etag_unavailable", "dav_original_move_uncertain",
    "dav_original_stage_busy", "dav_original_stage_held", "dav_original_delete_uncertain", "dav_chunk_changed",
    "dav_chunk_journal_held", "dav_chunk_incomplete" -> true
    "dav_original_move_rejected", "dav_original_stage_put_rejected", "dav_chunk_put_rejected" -> error.status == 412
    "dav_original_head_rejected" -> error.status == 404
    else -> false
}

internal fun <Candidate> runDavDeletionPass(
    candidates: List<Candidate>,
    cancellation: DavCancellation,
    delete: (Candidate) -> DavUploadJournal.Deletion,
): DavDeletionPassResult {
    var acknowledged = 0
    var absent = 0
    var held = 0
    for (candidate in candidates) {
        cancellation.check()
        try {
            when (delete(candidate)) {
                DavUploadJournal.Deletion.ACKNOWLEDGED -> acknowledged++
                DavUploadJournal.Deletion.ABSENT_WITHOUT_ACK -> absent++
            }
        } catch (error: DavAccountException) {
            if (error.code !in setOf("dav_original_source_present", "dav_original_source_changed")) throw error
            held++
        } catch (error: DavException) {
            val rejected = error.code == "dav_original_delete_rejected" && error.status in setOf(404, 412)
            if (error.code != "dav_original_not_granted" && !rejected && !davUploadFileHeld(error)) throw error
            held++
        }
    }
    cancellation.check()
    return DavDeletionPassResult(acknowledged, absent, held)
}
