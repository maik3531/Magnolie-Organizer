package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class CalendarPairRepairAlarmsTest {
    private val source = "fixture/ics"
    private val retained = "fixture-legacy"
    private val removed = "fixture-canonical"
    private val at = 1_900_000_000_000L

    private fun alarm(id: String, instant: Long = at, withKey: Boolean = true, section: String = "kalender") =
        JSONObject().put("id", "$section:$id:absolute:$instant").put("section", section)
            .put("at", instant).put("title", "Test").put("custom", false).also {
                if (withKey) {
                    val identity = listOf(section, source, id).joinToString(",", transform = CalendarIdentity::quote)
                    it.put("deliveryKey", "[$identity,$instant]")
                }
            }

    private fun repair(rows: JSONArray, receipts: JSONObject) =
        repairCalendarPairAlarms(rows, receipts, source, retained, removed)

    @Test fun deliveredAlarmRemainsSuppressedWithEitherStoredKeyFormat() {
        for (explicit in listOf(false, true)) {
            val drop = alarm(removed, withKey = explicit)
            val keep = alarm(retained)
            val next = alarm(retained, at + 60_000)
            val otherSection = alarm(removed, section = "aufgaben")
            val rows = JSONArray().put(drop).put(keep).put(otherSection).put(next)
            val receipt = JSONObject().put(alarmDeliveryKey(drop), at).put(alarmDeliveryKey(otherSection), at)
            val result = repair(rows, receipt)
            assertEquals(3, result.alarms.length())
            assertEquals(4, rows.length())
            assertTrue(receipt.has(alarmDeliveryKey(drop)))
            assertEquals(at, result.delivered.getLong(alarmDeliveryKey(keep)))
            assertEquals(at, result.delivered.getLong(alarmDeliveryKey(otherSection)))
            assertFalse(result.delivered.has(alarmDeliveryKey(drop)))
            val restored = JSONObject().put("enabled", true).put("alarms", result.alarms).put("delivered", result.delivered)
            assertEquals(listOf(alarmDeliveryKey(next)), eligibleAlarms(restored, at).map(::alarmDeliveryKey))
        }
    }

    @Test fun loneRemovedAlarmIsPreservedUnderTheRetainedId() {
        val drop = alarm(removed)
        val result = repair(JSONArray().put(drop), JSONObject())
        assertEquals(1, result.alarms.length())
        assertEquals(BookRestore.canonical(alarm(retained)), BookRestore.canonical(result.alarms[0]))
        assertEquals(0, result.delivered.length())
    }

    @Test fun ambiguousSourceTimeAndReceiptsNeverModifyInputs() {
        val drop = alarm(removed)
        val keep = alarm(retained)
        val variants = listOf(
            JSONArray().put(JSONObject(drop.toString()).put("deliveryKey", drop.getString("deliveryKey").replace(source, "other"))) to JSONObject(),
            JSONArray().put(JSONObject(drop.toString()).put("at", at + 1)) to JSONObject(),
            JSONArray().put(drop).put(JSONObject(keep.toString()).put("title", "Different")) to JSONObject(),
            JSONArray().put(drop).put(keep) to JSONObject().put(alarmDeliveryKey(drop), at).put(alarmDeliveryKey(keep), at + 1),
            JSONArray() to JSONObject().put(alarmDeliveryKey(drop), at),
            JSONArray().put(drop) to JSONObject().put(" " + alarmDeliveryKey(drop), at),
        )
        for ((rows, receipts) in variants) {
            val original = rows.toString() to receipts.toString()
            val rejected = runCatching { repair(rows, receipts) }
            assertTrue(rejected.exceptionOrNull() is IllegalArgumentException)
            assertEquals(original, rows.toString() to receipts.toString())
        }
    }
}
