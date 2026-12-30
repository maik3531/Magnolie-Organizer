package io.gitlab.maik3531.magnolietabletbeta

import android.Manifest
import android.app.Activity
import android.app.NotificationManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings

/** Navigation is never a substitute for granting a permission. */
internal enum class ReminderAccess {
    READY, ASK, APP_SETTINGS, CHANNEL_SETTINGS;

    fun confirmedBy(shown: ReminderAccess, enabled: Boolean, current: Boolean): Boolean =
        enabled && current && this != READY && this == shown

    companion object {
        private const val CHANNEL = "tablet-beta-reminders"

        fun decide(api: Int, granted: Boolean, appEnabled: Boolean, channelBlocked: Boolean,
                   denied: Boolean, canExplain: Boolean): ReminderAccess = when {
            api >= 33 && !granted -> if (!denied || canExplain) ASK else APP_SETTINGS
            !appEnabled -> APP_SETTINGS
            channelBlocked -> CHANNEL_SETTINGS
            else -> READY
        }

        fun read(activity: Activity, denied: Boolean): ReminderAccess {
            val api = Build.VERSION.SDK_INT
            val granted = api < 33 || activity.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED
            val manager = activity.getSystemService(NotificationManager::class.java)
            return decide(api, granted, notificationPermission(activity),
                manager?.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE,
                denied, !granted && denied && activity.shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS))
        }
    }

    fun openSettings(activity: Activity): Boolean {
        check(this == CHANNEL_SETTINGS || this == APP_SETTINGS)
        val intent = if (this == CHANNEL_SETTINGS)
            Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_CHANNEL_ID, CHANNEL)
        else Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
        return try {
            activity.startActivity(intent.putExtra(Settings.EXTRA_APP_PACKAGE, activity.packageName))
            true
        } catch (_: android.content.ActivityNotFoundException) {
            false
        } catch (_: SecurityException) {
            false
        }
    }
}
