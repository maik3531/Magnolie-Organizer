package io.gitlab.maik3531.magnolienotes.ui

import android.Manifest
import android.app.Activity
import android.app.AlarmManager
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.viewmodel.compose.viewModel
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.zeit.ZeitWecker

// Blattwechsel und Rotation dürfen eine Ablehnung nicht zur Erstanfrage machen.
internal class ErinnerungsAnfrage(private val state: SavedStateHandle) : ViewModel() {
    var gefragt: Boolean
        get() = state["gefragt"] ?: false
        set(value) { state["gefragt"] = value }
}

internal enum class FreigabeWeg { FRAGEN, APP, KANAL }

private tailrec fun Context.activityFuerFreigabe(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.activityFuerFreigabe()
    else -> null
}

internal fun freigabeWeg(context: Context, kanal: String?, gefragt: Boolean): FreigabeWeg? {
    val manager = context.getSystemService(NotificationManager::class.java) ?: return null
    if (Build.VERSION.SDK_INT >= 33 &&
        context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
    ) {
        val activity = context.activityFuerFreigabe()
        return if (activity != null &&
            (!gefragt || activity.shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS))
        ) FreigabeWeg.FRAGEN else FreigabeWeg.APP
    }
    if (!manager.areNotificationsEnabled()) return FreigabeWeg.APP
    return if (kanal != null &&
        manager.getNotificationChannel(kanal)?.importance == NotificationManager.IMPORTANCE_NONE
    ) FreigabeWeg.KANAL else null
}

internal fun benachrichtigungsSeite(context: Context, kanal: String?): Intent =
    Intent(if (kanal == null) Settings.ACTION_APP_NOTIFICATION_SETTINGS else Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
        .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        .apply { if (kanal != null) putExtra(Settings.EXTRA_CHANNEL_ID, kanal) }

internal fun oeffneBenachrichtigungen(context: Context, starten: () -> Unit) {
    try {
        starten()
        return
    } catch (_: ActivityNotFoundException) {
        // Nicht alle Geräte bieten die Android-Seite an.
    } catch (_: SecurityException) {
        // Geräteverwaltung kann den Aufruf sperren.
    }
    Toast.makeText(context, R.string.reminder_permission_unavailable, Toast.LENGTH_LONG).show()
}

@Composable
internal fun ErinnerungsFreigabe(kanal: String? = null, modifier: Modifier = Modifier, aktiv: Boolean = true) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val anfrage: ErinnerungsAnfrage = viewModel()
    var dialogFehlt by remember { mutableStateOf(false) }
    fun lesen() = freigabeWeg(context, kanal, anfrage.gefragt)?.let {
        if (dialogFehlt && it == FreigabeWeg.FRAGEN) FreigabeWeg.APP else it
    }
    var weg by remember(context, kanal) { mutableStateOf(lesen()) }
    var wartet by remember { mutableStateOf(false) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        wartet = false
        weg = lesen()
        if (weg == null || weg == FreigabeWeg.KANAL) anfrage.gefragt = false
    }
    DisposableEffect(lifecycle, context, kanal, anfrage) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) weg = lesen()
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }

    val ziel = weg ?: return
    val fragen = ziel == FreigabeWeg.FRAGEN
    Column(modifier) {
        Text(
            stringResource(if (fragen) R.string.reminder_permission_question else R.string.reminder_permission_settings_hint),
            color = Magnolie.tinte, fontSize = 13.sp
        )
        if (fragen) {
            Papierknopf(stringResource(R.string.reminder_permission_allow), aktiv = aktiv && !wartet) {
                if (aktiv && !wartet && lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED) && Build.VERSION.SDK_INT >= 33) {
                    weg = lesen()
                    if (weg == FreigabeWeg.FRAGEN) {
                        wartet = true
                        anfrage.gefragt = true
                        try {
                            launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
                        } catch (_: RuntimeException) {
                            wartet = false
                            dialogFehlt = true
                            weg = lesen()
                        }
                    }
                }
            }
        } else if (kanal != null) {
            // Ohne Kanal steht direkt darunter bereits der Knopf im Einstellungsblatt.
            Papierknopf(stringResource(R.string.reminder_permission_settings), aktiv = aktiv) {
                weg = lesen()
                if (aktiv && weg == ziel && lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
                    oeffneBenachrichtigungen(context) {
                        context.startActivity(benachrichtigungsSeite(context, kanal.takeIf { ziel == FreigabeWeg.KANAL }))
                    }
                }
            }
        }
    }
}

@Composable
internal fun ZeitWeckerFreigabe(aktiv: Boolean) {
    ErinnerungsFreigabe(ZeitWecker.CHANNEL, aktiv = aktiv)
    GenaueWeckerFreigabe(aktiv) { oeffnen ->
        Text(stringResource(R.string.aufgabe_wecker_hinweis))
        Papierknopf(stringResource(R.string.aufgabe_wecker_erlauben), aktiv = aktiv) { oeffnen() }
    }
}

@Composable
internal fun GenaueWeckerFreigabe(aktiv: Boolean, hinweis: @Composable (() -> Unit) -> Unit) {
    if (Build.VERSION.SDK_INT < 31) return
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val manager = remember(context) { context.getSystemService(AlarmManager::class.java) } ?: return
    var fehlt by remember(manager) { mutableStateOf(!manager.canScheduleExactAlarms()) }
    DisposableEffect(lifecycle, manager) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) fehlt = !manager.canScheduleExactAlarms()
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }
    if (fehlt) hinweis {
        if (aktiv && lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
            fehlt = !manager.canScheduleExactAlarms()
            if (fehlt) oeffneBenachrichtigungen(context) {
                context.startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                    Uri.fromParts("package", context.packageName, null)))
            }
        }
    }
}
