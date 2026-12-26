package io.gitlab.maik3531.magnolienotes.ui

import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.daten.Bestand
import io.gitlab.maik3531.magnolienotes.daten.PersonalDeletionProposal
import io.gitlab.maik3531.magnolienotes.telefon.PersonalDeletionQueueFailure
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.*
import org.junit.Assert.*
import org.junit.Test

class PersonalReviewWorkTest {
    private val book = Bestand()
    private val item = PersonalDeletionProposal("run", "p", "task", "id",
        clock = emptyList(), prior_hash = "", deleted_ms = 1, source_device = "peer")

    @Test fun bindsBeforeDispatchAndReportsOnceOnCaller() = runBlocking {
        val caller = Thread.currentThread()
        val items = mutableListOf(item)
        val messages = mutableListOf<Int>()
        val release = CountDownLatch(1)
        coroutineScope {
            try {
                PersonalReviewWork.submit(this, book, "key", items, "delete", { snapshot, key, list, action ->
                    assertNotSame(caller, Thread.currentThread())
                    assertTrue(release.await(5, TimeUnit.SECONDS))
                    assertSame(book, snapshot)
                    assertEquals("key", key)
                    assertEquals(listOf(item), list)
                    assertEquals("delete", action)
                    throw PersonalDeletionQueueFailure(Exception())
                }) {
                    assertSame(caller, Thread.currentThread())
                    messages.add(it)
                }
                items.clear()
                assertTrue(PersonalReviewWork.running.value)
                PersonalReviewWork.submit(this, book, "key", listOf(item), "restore",
                    { _, _, _, _ -> throw AssertionError("duplicate") }) { fail() }
            } finally {
                release.countDown()
            }
        }
        assertEquals(listOf(R.string.personal_sync_group_pending), messages)
        assertFalse(PersonalReviewWork.running.value)
    }

    @Test fun disposalKeepsGateUntilBlockingWorkReturnsWithoutReplayingOrToasting() = runBlocking {
        val owner = Job(coroutineContext.job)
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        try {
            PersonalReviewWork.submit(CoroutineScope(coroutineContext + owner), book, "key",
                listOf(item), "restore", { _, _, _, _ ->
                    started.countDown()
                    assertTrue(release.await(5, TimeUnit.SECONDS))
                    false
                }) { fail() }
            assertTrue(started.await(5, TimeUnit.SECONDS))
            owner.cancel()
            assertTrue(PersonalReviewWork.running.value)
        } finally {
            owner.cancel()
            release.countDown()
            owner.join()
        }
        assertFalse(PersonalReviewWork.running.value)
        var calls = 0
        coroutineScope {
            PersonalReviewWork.submit(this, book, "key", listOf(item), "restore",
                { _, _, _, _ -> calls++; true }) { fail() }
        }
        assertEquals(1, calls)
        assertFalse(PersonalReviewWork.running.value)
    }
}
