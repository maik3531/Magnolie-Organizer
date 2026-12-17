package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject

internal const val CALENDAR_COPY_ALARM_SOURCE = "\u0000calendar-copy"
internal const val DETACHED_COPY_ALARM_SOURCE = "\u0000detached-calendar-copy"
private val detachedDigest = Regex("^[a-f0-9]{64}$")

// Refs #161: a period receipt survives removal from the active alarm projection.
private val schoolHolidayKey = Regex("^school-holiday-once:[a-f0-9]{64}$")
internal fun isSchoolHolidayAlarmKey(key: String): Boolean = schoolHolidayKey.matches(key)

internal fun validateAlarmReceipts(value: JSONObject) {
    // Never repair a corrupted durable ledger into an empty one.
    val delivered = value.getJSONObject("delivered")
    require(delivered.length() <= 100000)
    for (key in delivered.keys().asSequence()) {
        val stamp = delivered.get(key)
        require(key.length in 1..4096 && stamp is Number && stamp !is Float && stamp !is Double && stamp.toLong() >= 0)
        if (key.startsWith("school-holiday-once:")) require(isSchoolHolidayAlarmKey(key))
    }
}

internal fun alarmDeliveryKey(alarm: JSONObject): String =
    if (alarm.has("deliveryKey")) alarm.getString("deliveryKey") else alarm.getString("id")

internal fun isDetachedCopyAlarm(alarm: JSONObject): Boolean {
    if (!alarm.has("deliveryAliases")) return false
    val parts = JSONArray(alarmDeliveryKey(alarm))
    return parts.optString(1) == DETACHED_COPY_ALARM_SOURCE && detachedDigest.matches(parts.optString(2))
}

private val legacyMode = Regex(":(absolute|early-[1-7])$")
private val detachedRelativeMode = Regex("^(standard|individual|alarm-(start|end)-[0-9]{1,6})$")

internal fun isDetachedRelativeMode(value: String): Boolean = detachedRelativeMode.matches(value)

internal fun alarmKey(section: String, source: String, id: String, at: Long, mode: String? = null): String {
    val parts = JSONArray().put(section).put(source).put(id).put(at)
    if (mode != null) parts.put(mode)
    // Match the WebView's JSON.stringify escaping for the durable key.
    return VaultJson.encode(JSONObject().put("key", parts), MAX_BYTES)
        .removePrefix("{\"key\":").removeSuffix("}").replace("\\/", "/")
}

internal fun coalesceDetachedAlarms(book: JSONObject, alarms: JSONArray, aliasBudget: Int): JSONArray {
    if (alarms.length() < 2 || aliasBudget < 2) return alarms
    val entries = book.optJSONArray("termine") ?: return alarms
    val byId = (0 until entries.length()).mapNotNull(entries::optJSONObject).groupBy { it.optString("id") }
    val digests = mutableMapOf<String, String?>()
    val groups = linkedMapOf<String, MutableList<Int>>()
    for (index in 0 until alarms.length()) {
        val alarm = alarms.getJSONObject(index)
        if (alarm.getString("section") != "kalender" || alarm.getBoolean("custom") ||
            !alarm.has("deliveryKey") || alarm.has("deliveryAliases") || isSchoolHolidayAlarmKey(alarmDeliveryKey(alarm))) continue
        val parts = JSONArray(alarmDeliveryKey(alarm))
        val id = parts.getString(2)
        val time = alarm.getLong("at")
        val mode = if (parts.length() == 5) parts.getString(4) else null
        if (alarm.getString("id") != "kalender:$id:${mode ?: "absolute"}:$time") continue
        val row = byId[id]?.singleOrNull() ?: continue
        val source = row.opt("icsQuelleId") as? String ?: continue
        if (alarmDeliveryKey(alarm) != alarmKey("kalender", source, id, time, mode)) continue
        val digest = if (digests.containsKey(id)) digests[id] else
            ICalendarImport.detachedCopyDigest(row).also { digests[id] = it }
        if (digest == null) continue
        val key = alarmKey("kalender", DETACHED_COPY_ALARM_SOURCE, digest, time, mode)
        groups.getOrPut(key) { mutableListOf() }.add(index)
    }

    val replacements = mutableMapOf<Int, JSONObject>()
    val redundant = mutableSetOf<Int>()
    var remaining = aliasBudget
    for ((key, indices) in groups) {
        val first = alarms.getJSONObject(indices.first())
        val title = first.getString("title")
        if (indices.any { alarms.getJSONObject(it).getString("title") != title }) continue
        val aliases = indices.map { alarmDeliveryKey(alarms.getJSONObject(it)) }.distinct()
        if (aliases.size !in 2..remaining) continue
        remaining -= aliases.size
        replacements[indices.first()] = JSONObject(first.toString())
            .put("deliveryKey", key).put("deliveryAliases", JSONArray(aliases))
        redundant.addAll(indices.drop(1))
    }
    if (replacements.isEmpty()) return alarms
    return JSONArray().apply {
        for (index in 0 until alarms.length()) if (index !in redundant) {
            put(replacements[index] ?: alarms.getJSONObject(index))
        }
    }
}

private fun alarmKeys(alarms: List<JSONObject>, book: JSONObject?): List<String> {
    if (alarms.all { it.has("deliveryKey") }) return alarms.map(::alarmDeliveryKey)
    val sources = mutableMapOf<String, MutableList<String>>()
    for ((section, collection) in listOf("kalender" to "termine", "aufgaben" to "aufgaben")) {
        val entries = book?.optJSONArray(collection) ?: continue
        for (index in 0 until entries.length()) {
            val item = entries.optJSONObject(index) ?: continue
            val id = item.optString("id")
            if (id.isEmpty()) continue
            val source = item.optString("icsQuelleId").ifEmpty { item.optString("syncKalenderUid") }
                .ifEmpty { item.optJSONObject("kalenderQuelle")?.optString("id").orEmpty() }
            sources.getOrPut("$section:$id") { mutableListOf() }.add(source)
        }
    }
    return alarms.map { alarm ->
        if (alarm.has("deliveryKey")) return@map alarmDeliveryKey(alarm)
        val legacyId = alarm.getString("id")
        val section = alarm.getString("section")
        val at = alarm.getLong("at")
        val suffix = ":$at"
        if (!legacyId.startsWith("$section:") || !legacyId.endsWith(suffix)) return@map legacyId
        val withMode = legacyId.removeSuffix(suffix)
        val withoutMode = withMode.replace(legacyMode, "")
        // An older row did not qualify the source. Resolve its local ID against
        // the book that produced it; don't infer equivalence across ambiguous IDs.
        val base = listOf(withMode, withoutMode).distinct().filter(sources::containsKey).singleOrNull()
        val custom = alarm.getBoolean("custom") && withoutMode.startsWith("$section:custom:")
        val cycle = section == "kalender" && (withoutMode.startsWith("kalender:cycle-estimate:") ||
            withoutMode.startsWith("kalender:cycle-deviation:"))
        val source = if (base == null) {
            if (sources.containsKey(withMode) || sources.containsKey(withoutMode) || !custom && !cycle) return@map legacyId
            ""
        } else {
            sources.getValue(base).singleOrNull() ?: return@map legacyId
        }
        val id = (base ?: withoutMode).removePrefix("$section:")
        alarmKey(section, source, id, at)
    }
}

private fun receipts(alarms: List<JSONObject>, keys: List<String>, delivered: JSONObject): JSONObject {
    val grouped = JSONObject()
    for ((index, alarm) in alarms.withIndex()) {
        val key = keys[index]
        val id = alarm.getString("id")
        when {
            delivered.has(key) -> grouped.put(key, delivered.get(key))
            !alarm.has("deliveryKey") && delivered.has(id) -> grouped.put(key, delivered.get(id))
        }
    }
    return grouped
}

internal fun retainAlarmReceipts(
    previous: JSONArray, previousBook: JSONObject?, active: JSONArray, delivered: JSONObject, activeBook: JSONObject
): JSONObject {
    if (delivered.length() == 0) return JSONObject()
    val oldAlarms = (0 until previous.length()).map(previous::getJSONObject)
    val oldReceipts = receipts(oldAlarms, alarmKeys(oldAlarms, previousBook), delivered)
    // A prior group can credit a surviving local row after an edit, provided
    // its source and exact stored occurrence still match the old book.
    fun appointments(book: JSONObject?): Map<String, List<JSONObject>> {
        val entries = book?.optJSONArray("termine") ?: return emptyMap()
        return (0 until entries.length()).mapNotNull(entries::optJSONObject).groupBy { it.optString("id") }
    }
    val oldRows by lazy { appointments(previousBook) }
    val newRows by lazy { appointments(activeBook) }
    val sameOccurrences = mutableMapOf<String, Boolean>()
    for (alarm in oldAlarms) {
        val key = alarmDeliveryKey(alarm)
        if (!oldReceipts.has(key) || !isDetachedCopyAlarm(alarm)) continue
        val aliases = alarm.getJSONArray("deliveryAliases")
        for (index in 0 until aliases.length()) {
            val local = aliases.getString(index)
            val id = JSONArray(local).getString(2)
            val same = sameOccurrences.getOrPut(id) {
                val before = oldRows[id]?.singleOrNull()?.let(ICalendarImport::detachedOccurrence)
                val after = newRows[id]?.singleOrNull()?.let(ICalendarImport::detachedOccurrence)
                before != null && before == after
            }
            if (same && !oldReceipts.has(local)) oldReceipts.put(local, oldReceipts.get(key))
        }
    }
    val retained = JSONObject()
    for (key in delivered.keys().asSequence()) {
        if (isSchoolHolidayAlarmKey(key)) retained.put(key, delivered.get(key))
    }
    for (index in 0 until active.length()) {
        val alarm = active.getJSONObject(index)
        val key = alarmDeliveryKey(alarm)
        if (oldReceipts.has(key)) {
            retained.put(key, oldReceipts.get(key))
        } else {
            val aliases = alarm.optJSONArray("deliveryAliases") ?: continue
            for (position in 0 until aliases.length()) {
                val oldKey = aliases.getString(position)
                if (!oldReceipts.has(oldKey)) continue
                retained.put(key, oldReceipts.get(oldKey))
                break
            }
        }
    }
    return retained
}

internal fun eligibleAlarms(value: JSONObject, now: Long): List<JSONObject> {
    if (!value.optBoolean("enabled")) return emptyList()
    val rows = value.optJSONArray("alarms") ?: JSONArray()
    val alarms = (0 until rows.length()).map(rows::getJSONObject)
    val keys = alarmKeys(alarms, value.optJSONObject("data"))
    val delivered = receipts(alarms, keys, value.optJSONObject("delivered") ?: JSONObject())
    val customEnabled = value.optBoolean("customEnabled")
    val selected = mutableSetOf<String>()
    return alarms.mapIndexedNotNull { index, alarm ->
        val key = keys[index]
        if (alarm.getBoolean("custom") && !customEnabled || delivered.has(key) ||
            alarm.getLong("at") < now - 24 * 60 * 60 * 1000 || !selected.add(key)) return@mapIndexedNotNull null
        if (key == alarmDeliveryKey(alarm)) alarm else JSONObject(alarm.toString()).put("deliveryKey", key)
    }.sortedBy { it.getLong("at") }
}
