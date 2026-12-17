package io.gitlab.maik3531.magnolietabletbeta

import android.net.Uri
import org.json.JSONObject

/** Project a selected postal address into an Android map intent, never a caller-provided URI. */
internal object AndroidMapDestination {
    fun from(message: JSONObject): Uri {
        require(message.opt("route") == false)
        val contact = message.getJSONObject("kontakt")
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
