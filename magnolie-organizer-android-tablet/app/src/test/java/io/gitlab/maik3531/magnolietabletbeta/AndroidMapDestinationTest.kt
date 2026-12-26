package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AndroidMapDestinationTest {
    @Test fun pointDestinations() {
        fun request() = JSONObject("""{"route":false,"land":"DE","dienst":"auto",
            "kontakt":{"position":{"lat":51.17,"lon":-14.42}}}""")
        val lat = "51.17000000"
        val lon = "-14.42000000"
        for ((service, expected) in mapOf(
            "auto" to "geo:$lat,$lon?q=$lat,$lon",
            "gnome-maps" to "geo:$lat,$lon?q=$lat,$lon",
            "google" to "https://www.google.com/maps/search/?api=1&query=$lat%2C$lon",
            "openstreetmap" to "https://www.openstreetmap.org/?mlat=$lat&mlon=$lon"
        )) assertEquals(expected, AndroidMapDestination.pointUri(request().put("dienst", service)))
        fun reject(change: (JSONObject) -> Unit) {
            val msg = request().also(change)
            assertTrue(runCatching { AndroidMapDestination.pointUri(msg) }.isFailure)
        }
        reject { it.put("route", true) }
        reject { it.put("dienst", "file:") }
        reject { it.getJSONObject("kontakt").put("ort", "Hidden") }
        for (invalid in listOf("51", true, 91, -91, JSONObject.NULL))
            reject { it.getJSONObject("kontakt").getJSONObject("position").put("lat", invalid) }
        reject { it.getJSONObject("kontakt").getJSONObject("position").put("lon", 181) }
        reject { it.getJSONObject("kontakt").getJSONObject("position").put("uri", "file:") }
    }
}
