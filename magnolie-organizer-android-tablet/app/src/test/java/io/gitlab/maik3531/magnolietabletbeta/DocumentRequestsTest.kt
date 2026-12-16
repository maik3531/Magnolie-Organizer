package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.Timeout
import java.nio.file.Files
import javax.crypto.KeyGenerator

class DocumentRequestsTest {
    @get:Rule val deadline: Timeout = Timeout.seconds(30)
    private val pageA = DocumentSession("page-A","revision-A")
    private val pageB = DocumentSession("page-B","revision-B")

    @Test fun lateCancelledPickerDoesNotConsumeNewPagesPicker() {
        val requests=DocumentRequests()
        val old=requests.begin(false,1,pageA)
        requests.cancel()
        val current=requests.begin(false,2,pageB)
        assertNull(requests.take(old.code,2,pageB))
        assertEquals(current,requests.take(current.code,2,pageB))
        assertNull(requests.take(current.code,2,pageB))
    }

    @Test fun resultRejectsChangedPageRevisionAndDestroyedHost() {
        for (format in listOf(ImportFormat.JSON, ImportFormat.CONTACT_PHOTO)) {
            for ((generation, session) in listOf(2 to pageA, 1 to pageB,
                1 to pageA.copy(revision = "saved-again"), 1 to null)) {
                val requests = DocumentRequests()
                val request = requests.begin(false, 1, pageA, format)
                assertNull(requests.take(request.code, generation, session))
                assertNull(requests.take(request.code, 1, pageA))
            }
        }
    }

    @Test fun onlyAccountChooserSurvivesBookSaveWithinTheSamePage() {
        val requests = DocumentRequests()
        val revised = pageA.copy(revision = "saved-again")
        val request = requests.begin(false, 1, pageA, accountScoped = true)
        assertEquals(request, requests.take(request.code, 1, revised))
        assertTrue(requests.isActive(request))
        assertTrue(requests.finish(request.code))
        for ((generation, page) in listOf(2 to revised, 1 to pageB, 1 to null)) {
            val next = requests.begin(false, 1, pageA, accountScoped = true)
            assertNull(requests.take(next.code, generation, page))
            assertFalse(requests.isActive(next))
        }
    }

    @Test fun recreatedActivityNeverReusesPendingRequestCode() {
        val old=DocumentRequests()
        val request=old.begin(true,1,pageA)
        val recreated=DocumentRequests(old.nextCode)
        val current=recreated.begin(false,1,pageB)
        assertNotEquals(request.code,current.code)
        assertNull(recreated.take(request.code,1,pageB))
        assertFalse(recreated.take(current.code,1,pageB)!!.export)
    }

    @Test fun backgroundCalendarSelectionCannotOutliveNewPickerOrBeFinishedTwice() {
        val requests=DocumentRequests()
        val first=requests.begin(false,1,pageA,ImportFormat.ICS,"ics-first")
        assertEquals(ImportFormat.ICS,first.format)
        assertEquals(first,requests.take(first.code,1,pageA))
        assertTrue(requests.isActive(first))
        val second=requests.begin(false,1,pageA,ImportFormat.JSON,"json-second")
        assertFalse(requests.isActive(first)); assertFalse(requests.finish(first.code))
        assertNull(requests.take(first.code,1,pageA))
        assertEquals(second,requests.take(second.code,1,pageA))
        assertTrue(requests.finish(second.code)); assertFalse(requests.finish(second.code))
        assertNull(requests.active())
    }
    @Test fun restoreOrReloadCancellationInvalidatesAlreadySelectedCalendarBytes() {
        val requests=DocumentRequests()
        val picker=requests.begin(false,1,pageA,ImportFormat.ICS,"ics-selected")
        requests.take(picker.code,1,pageA)
        requests.cancel()
        assertFalse(requests.isActive(picker)); assertFalse(requests.finish(picker.code))
        assertNull(requests.take(picker.code,1,pageA))
        try { requests.begin(true,1,pageA,ImportFormat.ICS); fail("ICS export is not part of this import route") }
        catch (_: IllegalStateException) { }
    }

    @Test fun selectedImportCannotBeReauthorizedAgainstNewVaultPage() {
        val dir=Files.createTempDirectory("tablet-picker-fence").toFile()
        try {
            val key=KeyGenerator.getInstance("AES").apply {init(256)}.generateKey()
            val vault=Vault(dir,{key})
            val original=vault.openSession().session.also {vault.activate(it)}
            val data=JSONObject().put("version",6).put("termine",JSONArray()).put("aufgaben",JSONArray())
                .put("kontakte",JSONArray()).put("notizen",JSONArray()).put("einstellungen",JSONObject().put("regional",JSONObject()))
            val saved=vault.save(original,data.toString(),JSONArray())
            val page=DocumentSession(original.id,saved.getString("revision"))
            val requests=DocumentRequests()
            val picker=requests.begin(false,1,page)
            val selected=requests.take(picker.code,1,page)!!
            val next=vault.openSession().session.also {vault.activate(it)}
            assertNotEquals(page.id,next.id)
            try {
                vault.prepareImport(selected.session,data.toString())
                fail("Late provider bytes must not authorize an import on the replacement page")
            } catch (_: IllegalStateException) { }
            assertTrue(vault.isWritable(next))
            assertTrue(jsonValuesEqual(data,vault.read()!!.getJSONObject("data")))
        } finally {dir.deleteRecursively()}
    }
}
