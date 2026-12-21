package io.gitlab.maik3531.magnolietabletbeta

import android.net.Uri
import org.json.JSONObject
import java.util.Locale

/** Project a postal address or a WGS84 point into a fixed Android map destination. */
internal object AndroidMapDestination {
    fun from(message: JSONObject): Uri {
        require(message.opt("route") == false)
        val contact = message.getJSONObject("kontakt")
        if (contact.has("position")) return Uri.parse(pointUri(message))
        val locality = listOf(text(contact, "plz", 64), text(contact, "ort", 256))
            .filter(String::isNotEmpty).joinToString(" ")
        val street = text(contact, "strasse", 2048, formatted = true)
        val address = appendAddressPart(appendAddressPart(street, locality), text(contact, "region", 256))
        require(address.isNotEmpty())
        val country = text(message, "land", 128)
        val fullAddress = appendAddressPart(address, country)

        return when (message.getString("dienst")) {
            "auto", "gnome-maps" -> Uri.parse("geo:0,0?q=${Uri.encode(fullAddress)}")
            "openstreetmap" -> Uri.Builder().scheme("https").authority("www.openstreetmap.org")
                .path("/search").appendQueryParameter("query", fullAddress).build()
            "google" -> Uri.Builder().scheme("https").authority("www.google.com")
                .path("/maps/search/").appendQueryParameter("api", "1")
                .appendQueryParameter("query", fullAddress).build()
            else -> throw IllegalArgumentException("Invalid Android map provider")
        }
    }

    internal fun pointUri(message: JSONObject): String {
        require(message.opt("route") == false)
        val contact = message.getJSONObject("kontakt")
        val point = contact.getJSONObject("position")
        require(contact.length() == 1 && point.length() == 2)
        fun coordinate(key: String, limit: Double): String {
            val raw = point.get(key)
            require(raw is Number)
            val n = raw.toDouble()
            require(n.isFinite() && n in -limit..limit)
            return String.format(Locale.ROOT, "%.8f", n)
        }
        val lat = coordinate("lat", 90.0)
        val lon = coordinate("lon", 180.0)
        return when (message.get("dienst")) {
            "auto", "gnome-maps" -> "geo:$lat,$lon?q=$lat,$lon"
            "openstreetmap" -> "https://www.openstreetmap.org/?mlat=$lat&mlon=$lon"
            "google" -> "https://www.google.com/maps/search/?api=1&query=$lat%2C$lon"
            else -> throw IllegalArgumentException("Invalid Android map provider")
        }
    }

    private fun appendAddressPart(address: String, part: String): String =
        if (part.isEmpty() || address.split(',').any { it.trim().equals(part, ignoreCase = true) }) address
        else listOf(address, part).filter(String::isNotEmpty).joinToString(", ")

    private fun text(objectValue: JSONObject, field: String, limit: Int, formatted: Boolean = false): String {
        val raw = objectValue.opt(field) ?: return ""
        require(raw is String && raw.length <= limit)
        val normalized = if (formatted) raw.lineSequence().map { it.trim() }
            .filter(String::isNotEmpty).joinToString(", ") else raw.trim()
        require(normalized.none(Char::isISOControl))
        return normalized
    }
}
