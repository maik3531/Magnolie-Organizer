package io.gitlab.maik3531.magnolietabletbeta

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.app.Instrumentation
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationManager
import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.os.PowerManager
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONObject
import java.io.OutputStream
import java.security.DigestOutputStream
import java.security.MessageDigest

/** #680: real SystemUI redaction, only in the owner's fresh API-35 debug emulator.
 * This never posts a replacement notification or changes the app's FLAG_SECURE.
 * A signed production APK still needs its separate non-instrumented acceptance.
 */
internal class NativeReminderLockscreenSmoke(
    private val instrumentation:Instrumentation,
    private val record:(String,Any)->Unit
) {
    data class Fixture(val at:Long,val id:Int,val delivered:()->Boolean)
    private data class UiObservation(val systemUiActive:Boolean,val matchingNode:Boolean,val privateTextVisible:Boolean)
    private data class ScreenshotProof(val width:Int,val height:Int,val sha256:String) {
        fun metadata()=JSONObject().put("width",width).put("height",height).put("pngSha256",sha256)
    }
    private val context get()=instrumentation.targetContext
    private val automation get()=instrumentation.uiAutomation
    private val keyguard get()=context.getSystemService(KeyguardManager::class.java)
    private val manager get()=context.getSystemService(NotificationManager::class.java)
    private val pin="681359" // Disposable fixture credential, never an existing device's PIN.
    private val systemUi="com.android.systemui"
    private var deadline=0L

    fun run(seed:(String)->Fixture,cleanupFixture:()->Unit) {
        deadline=SystemClock.elapsedRealtime()+105_000
        check(Build.VERSION.SDK_INT==35) {"Lock-screen suite requires its explicit API-35 runtime"}
        check(context.packageName=="io.gitlab.maik3531.magnolieorganizer.tablet.beta") {"Debug test target required"}
        check(!keyguard.isDeviceSecure && !keyguard.isKeyguardSecure && !keyguard.isKeyguardLocked) {
            "Refusing to replace an existing device lock"
        }
        check(manager.activeNotifications.isEmpty()) {"Fresh notification state required"}
        val disabled=shell("locksettings get-disabled").trim()
        check(disabled in setOf("true","false")) {"Cannot read the original keyguard policy"}
        val settings=listOf("lock_screen_show_notifications","lock_screen_allow_private_notifications")
            .associateWith(::readSetting)
        val flags=automation.serviceInfo.flags
        val marker="Private680-"+java.util.UUID.randomUUID().toString().take(8)
        var pinAttempted=false
        var seedAttempted=false
        var fixture:Fixture?=null
        var failure:Throwable?=null
        try {
            automation.serviceInfo=automation.serviceInfo.apply {
                this.flags=flags or AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS or
                    AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
            }
            seedAttempted=true
            fixture=seed(marker)
            check(SystemClock.elapsedRealtime()<deadline) {"Lock-screen fixture exhausted the stage budget"}
            check(System.currentTimeMillis()<fixture.at) {"Fixture became due before the lock was established"}
            writeSetting("lock_screen_show_notifications","1")
            writeSetting("lock_screen_allow_private_notifications","0")
            check(shell("locksettings set-disabled false").trim()=="Lock screen disabled set to false")
            // Set before the command: even a partially successful operation must
            // be cleaned up if its output/state validation subsequently fails.
            pinAttempted=true
            check(shell("locksettings set-pin $pin").trim()=="Pin set to '$pin'") {"Cannot set the disposable test PIN"}
            await("secure test credential",3_000) {keyguard.isDeviceSecure && keyguard.isKeyguardSecure}
            check(automation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME))
            check(automation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_LOCK_SCREEN))
            await("secure locked device",5_000) {securelyLocked()}
            val lockedAt=System.currentTimeMillis()
            check(lockedAt<fixture.at) {"Notification was not scheduled after secure locking"}
            shell("input keyevent KEYCODE_WAKEUP")
            await("awake secure lock screen",5_000) {securelyLocked() && interactive()}
            await("real reminder delivery while securely locked",55_000) {
                check(securelyLocked()) {"Device became unlocked before reminder delivery"}
                val active=manager.activeNotifications
                check(active.size<=1) {"Unexpected additional app notification"}
                active.singleOrNull()?.let {it.id==fixture.id && it.postTime>=fixture.at &&
                    it.postTime>=lockedAt && it.notification.extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()==marker &&
                    fixture.delivered()}==true
            }
            val posted=manager.activeNotifications.single()
            val notification=posted.notification
            val label=context.applicationInfo.loadLabel(context.packageManager).toString()
            check(label.isNotBlank() && !label.contains(marker))
            check(posted.packageName==context.packageName && posted.id==fixture.id)
            check(notification.channelId=="tablet-beta-reminders" && notification.visibility==Notification.VISIBILITY_PRIVATE)
            check(manager.getNotificationChannel(notification.channelId)?.importance==NotificationManager.IMPORTANCE_DEFAULT)
            val public=requireNotNull(notification.publicVersion) {"Public lock-screen version missing"}
            check(public.extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()==label) {
                "Public notification title differs from the installed application label"
            }
            for(key in listOf(Notification.EXTRA_TEXT,Notification.EXTRA_BIG_TEXT,Notification.EXTRA_SUB_TEXT,
                Notification.EXTRA_INFO_TEXT,Notification.EXTRA_SUMMARY_TEXT,Notification.EXTRA_TITLE_BIG)) {
                check(public.extras.getCharSequence(key).isNullOrEmpty()) {"Unexpected public notification text: $key"}
            }
            check(public.extras.getCharSequenceArray(Notification.EXTRA_TEXT_LINES).isNullOrEmpty())
            check(public.tickerText.isNullOrEmpty() && !bundleText(public.extras).any {it.contains(marker)}) {
                "Private fixture text leaked into the public notification"
            }
            record("actual receiver notification has the installed label and no private public-version text",
                JSONObject().put("notificationId",posted.id).put("postTime",posted.postTime).put("lockedAt",lockedAt)
                    .put("publicTitleMatchesInstalledLabel",true).put("privateTextPresentInMainVersion",true)
                    .put("channelImportance",NotificationManager.IMPORTANCE_DEFAULT))

            // The keyguard may have turned its display off while waiting for
            // the alarm. Waking it must not dismiss the secure credential gate.
            shell("input keyevent KEYCODE_WAKEUP")
            await("awake locked notification",3_000) {securelyLocked() && interactive()}
            await("visible public notification on secure lock screen",10_000) {
                check(securelyLocked() && interactive()) {"Secure visible lock screen lost"}
                val observation=observeUi(marker,"android:id/title",label)
                check(!observation.privateTextVisible) {"Private reminder is visible on the lock screen"}
                observation.systemUiActive && observation.matchingNode
            }
            // Recheck the state on both sides of the actual SystemUI screenshot.
            check(securelyLocked() && manager.activeNotifications.single().id==fixture.id)
            val locked=capture()
            check(securelyLocked())
            record("secure SystemUI shows the public content title and hides every visible private marker",locked.metadata())

            // A real bouncer/PIN interaction proves the following marker is in
            // the unlocked notification shade, not merely in our app's WebView.
            val (width,height)=locked
            shell("input swipe ${width/2} ${height*3/4} ${width/2} ${height/4} 200")
            await("PIN bouncer",5_000) {observeUi(marker,"$systemUi:id/pinEntry").matchingNode}
            for(digit in pin) clickSystemControl("$systemUi:id/key$digit")
            if(keyguard.isDeviceLocked) clickSystemControl("$systemUi:id/key_enter")
            await("normal PIN unlock",5_000) {!keyguard.isDeviceLocked && !keyguard.isKeyguardLocked}
            check(automation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_NOTIFICATIONS))
            await("private text visible after unlocking",5_000) {
                check(!keyguard.isDeviceLocked && !keyguard.isKeyguardLocked)
                val observation=observeUi(marker,"android:id/text",marker)
                observation.systemUiActive && observation.matchingNode
            }
            check(manager.activeNotifications.single().id==fixture.id)
            val unlocked=capture()
            check(!keyguard.isDeviceLocked && !keyguard.isKeyguardLocked)
            record("same notification reveals the private marker only after normal PIN unlock",unlocked.metadata())
        } catch(t:Throwable) {
            failure=t
        } finally {
            fun cleanup(action:()->Unit) {
                try {action()} catch(t:Throwable) {if(failure==null) failure=t else failure.addSuppressed(t)}
            }
            // Clear a potentially partial PIN operation before restoring policy.
            cleanup {
                if(pinAttempted && keyguard.isDeviceSecure) {
                    check(shell("locksettings clear --old $pin").trim()=="Lock credential cleared") {"Cannot clear the disposable PIN"}
                }
                awaitCleanup("disposable PIN removed") {!keyguard.isDeviceSecure && !keyguard.isKeyguardSecure}
            }
            cleanup {
                check(shell("locksettings set-disabled $disabled").trim()=="Lock screen disabled set to $disabled")
                check(shell("locksettings get-disabled").trim()==disabled) {"Original keyguard policy not restored"}
            }
            for((name,value) in settings) cleanup {writeSetting(name,value)}
            // Drain/cancel the fixture's real scheduler before removing only our
            // notification, so a queued receiver cannot post it after cleanup.
            cleanup {if(seedAttempted) cleanupFixture()}
            cleanup {
                for(item in manager.activeNotifications.filter {it.id==fixture?.id ||
                    it.notification.extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()==marker}) {
                    manager.cancel(item.tag,item.id)
                }
                awaitCleanup("synthetic notification removed") {
                    manager.activeNotifications.none {it.id==fixture?.id ||
                        it.notification.extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()==marker}
                }
            }
            cleanup {automation.serviceInfo=automation.serviceInfo.apply {this.flags=flags}}
            cleanup {
                if(!keyguard.isDeviceSecure) {
                    shell("input keyevent KEYCODE_WAKEUP")
                    shell("wm dismiss-keyguard")
                    automation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME)
                }
            }
        }
        failure?.let {throw it}
        record("temporary PIN, lock-screen settings, synthetic alarm and notification cleaned up",true)
    }

    private fun securelyLocked()=keyguard.isDeviceSecure && keyguard.isKeyguardSecure &&
        keyguard.isDeviceLocked && keyguard.isKeyguardLocked
    private fun interactive()=context.getSystemService(PowerManager::class.java).isInteractive
    private fun shell(command:String)=automation.executeShellCommand(command).use {
        ParcelFileDescriptor.AutoCloseInputStream(it).bufferedReader().readText()
    }
    private fun readSetting(name:String):String=shell("settings --user current get secure $name").trim().also {
        check(it in setOf("null","0","1")) {"Unexpected lock-screen setting: $name"}
    }
    private fun writeSetting(name:String,value:String) {
        if(value=="null") shell("settings --user current delete secure $name")
        else shell("settings --user current put secure $name $value")
        check(readSetting(name)==value) {"Lock-screen setting did not persist: $name"}
    }
    private fun await(name:String,milliseconds:Long,condition:()->Boolean) {
        val end=minOf(deadline,SystemClock.elapsedRealtime()+milliseconds)
        while(SystemClock.elapsedRealtime()<end) {if(condition()) return; SystemClock.sleep(100)}
        error("Timeout: $name (lock-screen suite budget)")
    }
    private fun awaitCleanup(name:String,condition:()->Boolean) {
        // The successful work budget may already be exhausted. Cleanup still
        // gets a small independent window for asynchronous Android state changes.
        val end=SystemClock.elapsedRealtime()+2_000
        while(SystemClock.elapsedRealtime()<end) {if(condition()) return; SystemClock.sleep(50)}
        error("Timeout during cleanup: $name")
    }
    @Suppress("DEPRECATION")
    private fun bundleText(value:Any?):List<String> = when(value) {
        is CharSequence -> listOf(value.toString())
        is Bundle -> value.keySet().flatMap {bundleText(value.get(it))}
        is Array<*> -> value.flatMap(::bundleText)
        is List<*> -> value.flatMap(::bundleText)
        else -> emptyList()
    }
    private fun observeUi(marker:String,id:String,expectedText:String?=null):UiObservation {
        val active=automation.rootInActiveWindow
        val systemUiActive=active?.packageName?.toString()==systemUi
        var matchingNode=false
        var privateTextVisible=false
        fun visit(node:AccessibilityNodeInfo?) {
            if(node==null) return
            try {
                if(node.isVisibleToUser) {
                    val text=node.text?.toString()
                    if(text?.contains(marker)==true || node.contentDescription?.contains(marker)==true) {
                        privateTextVisible=true
                    }
                    if(node.packageName?.toString()==systemUi && node.viewIdResourceName==id &&
                        (expectedText==null || text==expectedText)) {
                        matchingNode=true
                    }
                }
                for(index in 0 until node.childCount) visit(node.getChild(index))
            } finally {@Suppress("DEPRECATION") node.recycle()}
        }
        visit(active)
        for(window in automation.windows) visit(window.root)
        return UiObservation(systemUiActive,matchingNode,privateTextVisible)
    }
    private fun clickSystemControl(id:String) {
        var clicked=false
        await("SystemUI control $id",2_000) {
            fun find(node:AccessibilityNodeInfo?):Boolean {
                if(node==null) return false
                try {
                    if(node.isVisibleToUser && node.packageName?.toString()==systemUi && node.viewIdResourceName==id) {
                        return node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
                    }
                    for(index in 0 until node.childCount) if(find(node.getChild(index))) return true
                    return false
                } finally {@Suppress("DEPRECATION") node.recycle()}
            }
            clicked=find(automation.rootInActiveWindow)
            clicked
        }
        check(clicked)
    }
    private fun capture():ScreenshotProof {
        val active=automation.rootInActiveWindow
        try {
            check(active?.packageName?.toString()==systemUi) {"SystemUI capture requires a SystemUI window"}
        } finally {@Suppress("DEPRECATION") active?.recycle()}
        val bitmap=requireNotNull(automation.takeScreenshot()) {"SystemUI screenshot unavailable"}
        try {
            val digest=MessageDigest.getInstance("SHA-256")
            DigestOutputStream(OutputStream.nullOutputStream(),digest).use {
                check(bitmap.compress(Bitmap.CompressFormat.PNG,100,it))
            }
            return ScreenshotProof(bitmap.width,bitmap.height,digest.digest().joinToString("") {"%02x".format(it)})
        } finally {bitmap.recycle()}
    }
}
