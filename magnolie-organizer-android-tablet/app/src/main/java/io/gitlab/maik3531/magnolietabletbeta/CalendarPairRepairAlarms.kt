package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject

internal data class CalendarPairRepairAlarmState(val alarms: JSONArray, val delivered: JSONObject)

/** Rebind only alarm identities proven to belong to the independently qualified pair. */
internal fun repairCalendarPairAlarms(
    alarms: JSONArray, delivered: JSONObject, source: String, retainedId: String, removedId: String,
    sharedUid: Boolean = false, exactDigest: String? = null
): CalendarPairRepairAlarmState {
    require(source.isNotEmpty() && retainedId.isNotEmpty() && removedId.isNotEmpty() && retainedId != removedId)
    fun nativeId(id: String, at: Long, mode: String?) = "kalender:$id:${mode ?: "absolute"}:$at"
    fun key(id: String, at: Long, mode: String?) = alarmKey("kalender", source, id, at, mode)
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

    fun localId(row: JSONObject, id: String, at: Long, mode: String?) = row.getString("id") == nativeId(id, at, mode)
    fun alarmMode(row: JSONObject): String? {
        val value = row.optString("deliveryKey")
        if (!sharedUid || !value.startsWith('[')) return null
        val parts = JSONArray(value)
        if (parts.length() != 5) return null
        return parts.getString(4).also { require(isDetachedRelativeMode(it)) }
    }

    val receipts = JSONObject(delivered.toString())
    val rows = (0 until alarms.length()).map { index ->
        val row = alarms.getJSONObject(index)
        val aliases = row.optJSONArray("deliveryAliases") ?: return@map row
        if ((0 until aliases.length()).none { mentionsRemoved(aliases.getString(it)) }) return@map row
        val digest = requireNotNull(exactDigest)
        val at = row.getLong("at")
        val mode = alarmMode(row)
        val group = alarmKey("kalender", DETACHED_COPY_ALARM_SOURCE, digest, at, mode)
        val target = key(retainedId, at, mode)
        require(row.getString("section") == "kalender" && !row.getBoolean("custom") && at > 0 &&
            (localId(row, retainedId, at, mode) || localId(row, removedId, at, mode)) &&
            alarmDeliveryKey(row) == group && aliases.length() == 2 &&
            (0 until aliases.length()).map(aliases::getString).toSet() == setOf(target, key(removedId, at, mode)))
        if (receipts.has(group)) {
            val receipt = receipts.remove(group)
            require(!receipts.has(target) || BookRestore.canonical(receipts.get(target)) == BookRestore.canonical(receipt))
            receipts.put(target, receipt)
        }
        JSONObject(row.toString()).put("id", nativeId(retainedId, at, mode)).put("deliveryKey", target)
            .also { it.remove("deliveryAliases") }
    }
    val removedTimes = mutableSetOf<Pair<Long, String?>>()
    for (row in rows) {
        val at = row.getLong("at")
        val id = row.getString("id")
        val encoded = row.optString("deliveryKey")
        if (mentionsRemoved(id) || mentionsRemoved(encoded)) {
            val mode = alarmMode(row)
            require(row.getString("section") == "kalender" && localId(row, removedId, at, mode))
            require(!row.has("deliveryKey") || encoded == key(removedId, at, mode))
            removedTimes.add(at to mode)
        }
    }

    val output = JSONArray()
    val normalized = mutableMapOf<Pair<Long, String?>, JSONObject>()
    val modesAt = removedTimes.groupBy({ it.first }, { it.second })
    for (row in rows) {
        val at = row.getLong("at")
        val id = row.getString("id")
        val prefixMatches = id.startsWith("kalender:$retainedId:") || id.startsWith("kalender:$removedId:")
        if (!prefixMatches && modesAt[at]?.any { row.optString("deliveryKey") == key(retainedId, at, it) } != true) {
            output.put(row)
            continue
        }
        val mode = alarmMode(row)
        val coordinate = at to mode
        if (coordinate !in removedTimes) {
            output.put(row)
            continue
        }
        require(localId(row, retainedId, at, mode) || localId(row, removedId, at, mode))
        val originalId = if (localId(row, removedId, at, mode)) removedId else retainedId
        val originalKey = key(originalId, at, mode)
        val targetKey = key(retainedId, at, mode)
        require(row.getString("section") == "kalender" && !row.getBoolean("custom") && at > 0)
        require(!row.has("deliveryKey") || row.getString("deliveryKey") == originalKey)
        val candidate = JSONObject(row.toString()).put("id", nativeId(retainedId, at, mode)).put("deliveryKey", targetKey)
        val existing = normalized.putIfAbsent(coordinate, candidate)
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
