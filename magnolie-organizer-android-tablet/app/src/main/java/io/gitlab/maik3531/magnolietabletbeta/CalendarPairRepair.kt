package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

internal data class CalendarPairRepair(
    val book: JSONObject, val alarmState: CalendarPairRepairAlarmState,
    val retainedId: String, val removedId: String
)

private val detachedCalendarUid = Regex(".+-magnolie-instanz-[0-9a-f]{16}")

/** A read-only native proposal. The caller must bind and authorize the preimage before committing. */
internal fun proposeCalendarPairRepair(book: JSONObject, alarms: JSONArray, delivered: JSONObject): CalendarPairRepair? {
    val appointments = book.getJSONArray("termine")
    val rows = (0 until appointments.length()).map(appointments::getJSONObject)
    val detached = rows.filter { it.optString("uid").isNotEmpty() && it.optJSONArray("icsRoundtrip") != null }
    val historical = if (detached.count { detachedCalendarUid.matches(it.optString("uid")) } >= 2) {
        detached.mapNotNull { row -> ICalendarImport.storedAliasPair(row)?.let { it to row } }
            .groupBy({ it.first }, { it.second }).mapNotNull { (identity, matches) ->
                if (matches.size != 2) return@mapNotNull null
                val old = matches.singleOrNull { it.optString("uid") == identity.legacyUid } ?: return@mapNotNull null
                val current = matches.singleOrNull { it.optString("uid") == identity.canonicalUid } ?: return@mapNotNull null
                old to current
            }
    } else emptyList()
    val sameUid = detached.groupBy { it.optString("uid") }.values.mapNotNull { matches ->
        if (matches.size != 2) return@mapNotNull null
        val first = ICalendarImport.detachedOccurrence(matches[0]) ?: return@mapNotNull null
        if (first != ICalendarImport.detachedOccurrence(matches[1])) return@mapNotNull null
        matches[0] to matches[1]
    }
    val (retained, removed) = (historical + sameUid).singleOrNull() ?: return null
    val keptUid = retained.getString("uid")
    val removedUid = removed.getString("uid")
    val sharedUid = keptUid == removedUid
    val source = retained.getString("icsQuelleId")
    val retainedId = (retained.opt("id") as? String)?.takeIf(String::isNotEmpty) ?: return null
    val removedId = (removed.opt("id") as? String)?.takeIf(String::isNotEmpty) ?: return null
    val ids = setOf(retainedId, removedId)
    val aliases = setOf(keptUid, removedUid)
    if (retainedId == removedId || rows.any { row ->
            row !== retained && row !== removed && (row.optString("id") in ids || row.optString("uid") in aliases)
        }) return null
    val recurrence = retained.getJSONArray("icsRoundtrip")
    val wireUid = retained.getString("icsSerienUid")
    val rawRid = if (sharedUid) ICalendarImport.detachedOccurrence(retained)?.rawRid else null
    // A malformed third row from the same series may be unclassifiable.
    // Positive identification is required before treating it as independent.
    if (rows.any { row ->
            row !== retained && row !== removed && row.opt("icsQuelleId") == source &&
                row.opt("icsSerienUid") == wireUid && run {
                    val third = row.optJSONArray("icsRoundtrip")
                    third == null || BookRestore.canonical(third) == BookRestore.canonical(recurrence) ||
                        (0 until third.length()).any { index ->
                            val line = third.opt(index) as? String
                            line?.substringBefore(':')?.substringBefore(';')?.equals("RECURRENCE-ID", true) == true
                        } && if (rawRid != null) {
                            val other = ICalendarImport.detachedOccurrence(row)
                            other == null || other.rawRid == rawRid
                        } else ICalendarImport.storedAliasPair(row) == null
                }
        }) return null
    if (externallyBoundCalendarRow(retained) || externallyBoundCalendarRow(removed)) return null
    val ignored = setOf("id", "uid", "aufgaben")
    if ((retained.keys().asSequence().toSet() + removed.keys().asSequence().toSet() - ignored).any { key ->
            retained.has(key) != removed.has(key) ||
                BookRestore.canonical(retained.opt(key)) != BookRestore.canonical(removed.opt(key))
        }) return null

    val retainedLinks = calendarPairTaskLinks(retained) ?: return null
    val removedLinks = calendarPairTaskLinks(removed) ?: return null
    val links = retainedLinks + removedLinks
    val next = JSONObject(book.toString())
    val tasks = next.getJSONArray("aufgaben")
    val taskRows = (0 until tasks.length()).map(tasks::getJSONObject)
    val referenced = taskRows.filter { it.optString("id") in links }.groupBy { it.optString("id") }
    if (referenced.keys != links || referenced.values.any { it.size != 1 }) return null
    for (task in taskRows) {
        val id = task.optString("id")
        val backlink = task.opt("vonTermin")
        if (id in removedLinks && backlink != null && backlink != JSONObject.NULL && backlink != "" && backlink !in ids)
            return null
        if (backlink == removedId) {
            if (id !in removedLinks) return null
            task.put("vonTermin", retainedId)
        }
    }
    val appointmentsNext = next.getJSONArray("termine")
    val kept = appointmentsNext.getJSONObject(rows.indexOf(retained))
    if (retained.has("aufgaben") || removed.has("aufgaben")) kept.put("aufgaben", JSONArray(links))
    appointmentsNext.remove(rows.indexOf(removed))
    if (containsCalendarPairReference(next, removedId, removedUid.takeUnless { sharedUid })) return null
    val alarmState = try {
        val exactDigest = if (sharedUid) ICalendarImport.detachedCopyDigest(retained)
            ?.takeIf { it == ICalendarImport.detachedCopyDigest(removed) } else null
        repairCalendarPairAlarms(alarms, delivered, source, retainedId, removedId, sharedUid, exactDigest)
    } catch (_: JSONException) {
        return null
    } catch (_: IllegalArgumentException) {
        return null
    }
    return CalendarPairRepair(next, alarmState, retainedId, removedId)
}

private fun externallyBoundCalendarRow(row: JSONObject): Boolean {
    val link = row.opt("sync")
    val sources = row.opt("syncQuellen")
    val calendar = row.opt("kalenderQuelle")
    return link != null && link != JSONObject.NULL && link != false ||
        row.optString("syncKalenderUid").isNotEmpty() ||
        sources != null && sources != JSONObject.NULL && (sources !is JSONObject || sources.length() != 0) ||
        calendar != null && calendar != JSONObject.NULL &&
        (calendar !is JSONObject || calendar.opt("anbieter") != "ICS")
}

private fun calendarPairTaskLinks(row: JSONObject): Set<String>? {
    if (!row.has("aufgaben")) return emptySet()
    val array = row.optJSONArray("aufgaben") ?: return null
    val links = linkedSetOf<String>()
    for (index in 0 until array.length()) {
        val id = array.opt(index) as? String ?: return null
        if (id.isEmpty() || !links.add(id)) return null
    }
    return links
}

private fun containsCalendarPairReference(value: Any?, id: String, uid: String?): Boolean = when (value) {
    is String -> value.contains(id) || uid != null && value.contains(uid)
    is JSONArray -> (0 until value.length()).any { containsCalendarPairReference(value.opt(it), id, uid) }
    is JSONObject -> value.keys().asSequence().any { key ->
        containsCalendarPairReference(key, id, uid) || containsCalendarPairReference(value.opt(key), id, uid)
    }
    else -> false
}
