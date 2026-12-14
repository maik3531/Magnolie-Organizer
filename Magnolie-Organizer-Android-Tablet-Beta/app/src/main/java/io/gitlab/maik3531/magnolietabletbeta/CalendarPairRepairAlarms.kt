package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject

internal data class CalendarPairRepairAlarmState(val alarms: JSONArray, val delivered: JSONObject)

/** Rebind only absolute alarms for an independently qualified ICS occurrence pair. */
internal fun repairCalendarPairAlarms(
    alarms: JSONArray, delivered: JSONObject, source: String, retainedId: String, removedId: String
): CalendarPairRepairAlarmState {
    require(source.isNotEmpty() && retainedId.isNotEmpty() && removedId.isNotEmpty() && retainedId != removedId)
    fun nativeId(id: String, at: Long) = "kalender:$id:absolute:$at"
    fun key(id: String, at: Long) =
        "[\"kalender\",${CalendarIdentity.quote(source)},${CalendarIdentity.quote(id)},$at]"
    fun mentionsRemoved(value: String): Boolean {
        if (value.startsWith("kalender:$removedId:")) return true
        val encoded = value.trimStart()
        if (!encoded.startsWith('[')) return false
        return try {
            val parts = JSONArray(encoded)
            parts.opt(0) == "kalender" && parts.opt(2) == removedId
        } catch (_: Exception) {
            value.contains(CalendarIdentity.quote(removedId))
        }
    }

    val rows = (0 until alarms.length()).map(alarms::getJSONObject)
    val removedTimes = mutableSetOf<Long>()
    for (row in rows) {
        val at = row.getLong("at")
        val id = row.getString("id")
        val encoded = row.optString("deliveryKey")
        if (mentionsRemoved(id) || mentionsRemoved(encoded)) {
            require(row.getString("section") == "kalender" && id == nativeId(removedId, at))
            require(!row.has("deliveryKey") || encoded == key(removedId, at))
            removedTimes.add(at)
        }
    }

    val output = JSONArray()
    val receipts = JSONObject(delivered.toString())
    val normalized = mutableMapOf<Long, JSONObject>()
    for (row in rows) {
        val at = row.getLong("at")
        val id = row.getString("id")
        val retained = id.startsWith("kalender:$retainedId:") || row.optString("deliveryKey") == key(retainedId, at)
        if (at !in removedTimes || !retained && id != nativeId(removedId, at)) {
            output.put(row)
            continue
        }
        require(id == nativeId(retainedId, at) || id == nativeId(removedId, at))
        val originalId = if (id == nativeId(removedId, at)) removedId else retainedId
        val originalKey = key(originalId, at)
        val targetKey = key(retainedId, at)
        require(row.getString("section") == "kalender" && !row.getBoolean("custom") && at > 0)
        require(!row.has("deliveryKey") || row.getString("deliveryKey") == originalKey)
        val candidate = JSONObject(row.toString()).put("id", nativeId(retainedId, at)).put("deliveryKey", targetKey)
        val existing = normalized.putIfAbsent(at, candidate)
        require(existing == null || BookRestore.canonical(existing) == BookRestore.canonical(candidate))
        if (existing == null) output.put(candidate)
        for (alias in listOf(originalKey, id)) {
            if (!receipts.has(alias)) continue
            val receipt = receipts.get(alias)
            require(!receipts.has(targetKey) || BookRestore.canonical(receipts.get(targetKey)) == BookRestore.canonical(receipt))
            receipts.put(targetKey, receipt)
            if (alias != targetKey) receipts.remove(alias)
        }
    }
    require(receipts.keys().asSequence().none(::mentionsRemoved)) { "Unresolved delivery receipt" }
    return CalendarPairRepairAlarmState(output, receipts)
}
