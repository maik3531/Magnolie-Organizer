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
        val address = listOf(text(contact, "strasse", 512), locality)
            .filter(String::isNotEmpty).joinToString(", ")
        require(address.isNotEmpty())
        val country = text(message, "land", 128)
        val fullAddress = if (country.isEmpty() || address.equals(country, ignoreCase = true) ||
            address.endsWith(", $country", ignoreCase = true)) address else "$address, $country"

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

    private fun text(objectValue: JSONObject, field: String, limit: Int): String {
        val raw = objectValue.opt(field) ?: return ""
        require(raw is String && raw.length <= limit && raw.none(Char::isISOControl))
        return raw.trim()
    }
}
