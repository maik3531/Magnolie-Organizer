package io.gitlab.maik3531.magnolienotes.ui

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.net.wifi.WifiManager
import android.provider.Settings
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.daten.ZeitEntwurf
import io.gitlab.maik3531.magnolienotes.daten.ZeiterfassungStand
import io.gitlab.maik3531.magnolienotes.zeit.ZeitWlanScan

internal enum class WlanAnlass { EINSCHALTEN, SUCHEN, FREIGABE }
internal enum class WlanRechteWeg { FRAGEN, APP }

internal data class WlanVoraussetzungen(
    val genau: Boolean, val rationale: Boolean?, val wlan: Boolean, val ort: Boolean
) {
    val bereit get() = genau && wlan && ort

    fun weg(aktiv: Boolean, abgelehnt: Boolean): WlanRechteWeg? = when {
        genau || (!aktiv && !abgelehnt) -> null
        abgelehnt && rationale == false -> WlanRechteWeg.APP
        else -> WlanRechteWeg.FRAGEN
    }

    fun nachAntwort(anlass: WlanAnlass?, einschalten: () -> Unit, suchen: () -> Unit) {
        if (!genau) return
        if (anlass == WlanAnlass.EINSCHALTEN) einschalten()
        if (bereit && (anlass == WlanAnlass.EINSCHALTEN || anlass == WlanAnlass.SUCHEN)) suchen()
    }
}

private tailrec fun Context.wlanActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.wlanActivity()
    else -> null
}

internal fun Context.wlanRationale() =
    wlanActivity()?.shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_FINE_LOCATION)

@Suppress("DEPRECATION")
private fun Context.wlanStand(): WlanVoraussetzungen {
    val wifi = applicationContext.getSystemService(WifiManager::class.java)
    val genau = ZeitWlanScan.permissionGranted(this)
    return WlanVoraussetzungen(genau, if (genau) null else wlanRationale(),
        wifi != null && (wifi.isWifiEnabled || wifi.isScanAlwaysAvailable), ZeitWlanScan.locationEnabled(this))
}

internal fun wlanAppSeite(context: Context) = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
    Uri.fromParts("package", context.packageName, null))

private fun Context.wlanSeite(intent: Intent) {
    try {
        startActivity(intent)
        return
    } catch (_: ActivityNotFoundException) {
        // Nicht alle Geräte bieten jede Einstellungsseite an.
    } catch (_: SecurityException) {
        // Geräteverwaltung kann den Aufruf sperren.
    }
    Toast.makeText(this, R.string.reminder_permission_unavailable, Toast.LENGTH_LONG).show()
}

@Composable
fun ZeitWlanOptionen(stand: ZeiterfassungStand, speichert: Boolean, speichern: ZeitSpeichern) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val original = stand.wifi
    val locale = context.resources.configuration.locales[0]
    var enabled by rememberSaveable(original.enabled) { mutableStateOf(original.enabled) }
    var ssid by rememberSaveable(original.ssid) { mutableStateOf(original.ssid) }
    var cooldown by rememberSaveable(original.cooldownMinutes) { mutableStateOf("%d".format(locale, original.cooldownMinutes)) }
    var pending by rememberSaveable { mutableStateOf<WlanAnlass?>(null) }
    var denied by rememberSaveable { mutableStateOf(false) }
    var status by remember(context) { mutableStateOf(context.wlanStand()) }
    var visible by remember { mutableStateOf(emptyList<ZeitWlanScan.Observation>()) }
    fun refresh(results: Boolean = false) {
        status = context.wlanStand()
        if (status.genau) denied = false
        if (!status.bereit) visible = emptyList()
        else if (results) visible = ZeitWlanScan.observations(context)
    }
    fun search() {
        refresh(results = true)
        ZeitWlanScan.request(context)
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        val cause = pending
        pending = null
        refresh()
        if (!status.genau && result[Manifest.permission.ACCESS_FINE_LOCATION] == false) denied = true
        status.nachAntwort(cause, { enabled = true }, ::search)
    }
    fun requestPermission(cause: WlanAnlass) {
        if (pending != null || !owner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) return
        refresh()
        if (status.genau) {
            if (cause == WlanAnlass.EINSCHALTEN) enabled = true
            if (cause == WlanAnlass.SUCHEN) search()
            return
        }
        if (status.weg(enabled, denied) == WlanRechteWeg.APP) return
        pending = cause
        try {
            permission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
        } catch (_: RuntimeException) {
            pending = null
            denied = true
            refresh()
        }
    }
    DisposableEffect(context, owner) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                refresh(results = intent?.action == WifiManager.SCAN_RESULTS_AVAILABLE_ACTION)
            }
        }
        ContextCompat.registerReceiver(context, receiver, IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION).apply {
            addAction(WifiManager.WIFI_STATE_CHANGED_ACTION); addAction(android.location.LocationManager.MODE_CHANGED_ACTION)
        }, ContextCompat.RECEIVER_NOT_EXPORTED)
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) refresh(results = status.bereit)
        }
        owner.lifecycle.addObserver(observer)
        onDispose { context.unregisterReceiver(receiver); owner.lifecycle.removeObserver(observer) }
    }
    val candidate = runCatching { original.copy(enabled = enabled, ssid = ssid,
        cooldownMinutes = ZeitEntwurf.digits(cooldown).trim().toInt()).validate() }.getOrNull()
    val weg = status.weg(enabled, denied)
    val canRequest = !speichert && pending == null && weg != WlanRechteWeg.APP
    Abschnitt(stringResource(R.string.zeit_wlan_titel)) {
        val label = stringResource(R.string.zeit_wlan_titel)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(label, modifier = Modifier.weight(1f))
            Switch(checked = enabled, enabled = canRequest || (enabled && !speichert && pending == null), onCheckedChange = {
                if (it) requestPermission(WlanAnlass.EINSCHALTEN)
                else { enabled = false; denied = false }
            }, modifier = Modifier.semantics { contentDescription = label })
        }
        Text(stringResource(R.string.zeit_wlan_hinweis))
        Schreibfeld(ssid, "SSID", { ssid = it }, aktiv = !speichert)
        Papierknopf(stringResource(R.string.zeit_wlan_suchen), aktiv = canRequest) {
            requestPermission(WlanAnlass.SUCHEN)
        }
        visible.forEach { item -> Papierknopf(item.ssid, aktiv = !speichert, ausgewaehlt = item.ssid == ssid) { ssid = item.ssid } }
        Schreibfeld(cooldown, stringResource(R.string.zeit_wlan_sperre), { cooldown = it }, aktiv = !speichert)
        Text(stringResource(R.string.zeit_wlan_neustart))
        Text(stringResource(R.string.zeit_wlan_rechte))
        when (weg) {
            WlanRechteWeg.FRAGEN -> Papierknopf(stringResource(R.string.zeit_wlan_freigabe),
                aktiv = !speichert && pending == null) { requestPermission(WlanAnlass.FREIGABE) }
            WlanRechteWeg.APP -> Papierknopf(stringResource(R.string.zeit_systemrechte),
                aktiv = !speichert && pending == null) {
                refresh()
                if (status.weg(enabled, denied) == WlanRechteWeg.APP) context.wlanSeite(wlanAppSeite(context))
            }
            null -> Unit
        }
        if (!status.wlan) {
            Papierknopf(stringResource(R.string.zeit_wlan_system)) { context.wlanSeite(Intent(Settings.ACTION_WIFI_SETTINGS)) }
        }
        if (!status.ort) {
            Papierknopf(stringResource(R.string.zeit_wlan_ort)) { context.wlanSeite(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)) }
        }
        val saveLabel = stringResource(R.string.sichern) + " " + stringResource(R.string.zeit_wlan_titel)
        Papierknopf(stringResource(R.string.sichern), modifier = Modifier.semantics { contentDescription = saveLabel },
            aktiv = !speichert && candidate != null &&
            candidate != original && (!enabled || status.bereit)) {
            val chosen = candidate ?: return@Papierknopf
            speichern({ state ->
                check(state.wifi.enabled == original.enabled && state.wifi.ssid == original.ssid &&
                    state.wifi.cooldownMinutes == original.cooldownMinutes)
                state.copy(wifi = state.wifi.copy(enabled = chosen.enabled, ssid = chosen.ssid,
                    cooldownMinutes = chosen.cooldownMinutes)).validate()
            }, {})
        }
    }
}
