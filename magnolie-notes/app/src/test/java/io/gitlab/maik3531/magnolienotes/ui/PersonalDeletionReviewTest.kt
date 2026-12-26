package io.gitlab.maik3531.magnolienotes.ui

import io.gitlab.maik3531.magnolienotes.daten.Anhang
import io.gitlab.maik3531.magnolienotes.daten.Aufgabe
import io.gitlab.maik3531.magnolienotes.daten.Bestand
import io.gitlab.maik3531.magnolienotes.daten.Notiz
import io.gitlab.maik3531.magnolienotes.daten.Notizbuch
import io.gitlab.maik3531.magnolienotes.daten.PersonalDeletionProposal
import io.gitlab.maik3531.magnolienotes.daten.PersonalSyncState
import org.junit.Assert.assertEquals
import org.junit.Test

class PersonalDeletionReviewTest {
    private val item = PersonalDeletionProposal("run", "proposal", "task", "target",
        clock = emptyList(), prior_hash = "", deleted_ms = 1, label = "Untrusted remote title")

    @Test fun currentLocalLabelsIncludeMappedNotesAndTheCorrectAttachmentParent() {
        val book = Bestand(
            aufgaben = listOf(Aufgabe("target", "Lokal geändert")),
            notizen = listOf(
                Notiz("other", anhaenge = listOf(Anhang("target", "wrong.pdf"))),
                Notiz("local", "日記", anhaenge = listOf(Anhang("target", "Übersicht.pdf")))),
            notizbuecher = listOf(Notizbuch("book", "Archiv")),
            personalSync = PersonalSyncState(note_ids = mapOf("local" to "target"),
                notebook_ids = mapOf("book" to "target")))
        assertEquals("Lokal geändert", item.reviewTitle(book))
        assertEquals("日記", item.copy(kind = "note").reviewTitle(book))
        assertEquals("Übersicht.pdf", item.copy(kind = "attachment", parent_id = "target").reviewTitle(book))
        assertEquals("Archiv", item.copy(kind = "notebook").reviewTitle(book))
    }

    @Test fun ambiguousMissingAndForeignCopiesNeverFallBackToThePeerLabel() {
        val task = Aufgabe("target", "Private task")
        for (tasks in listOf(emptyList(), listOf(task, task), listOf(task.copy(fremdId = "external"))))
            assertEquals(item.id, item.reviewTitle(Bestand(aufgaben = tasks)))
        val note = item.copy(kind = "note")
        assertEquals(item.id, note.reviewTitle(Bestand(notizen = listOf(Notiz("target", "Other", baumQuelle = "peer")))))
        assertEquals(item.id, note.reviewTitle(Bestand(notizen = listOf(Notiz("target", "One"), Notiz("local", "Two")),
            personalSync = PersonalSyncState(note_ids = mapOf("local" to "target")))))
    }
}
