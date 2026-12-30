package io.gitlab.maik3531.magnolietabletbeta

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Insets
import android.net.Uri
import android.net.http.SslError
import android.os.Build
import android.os.Bundle
import android.print.PrintManager
import android.text.InputType
import android.view.WindowInsets
import android.webkit.*
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewAssetLoader
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import androidx.webkit.WebSettingsCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream

class MainActivity : Activity() {
    private val contributorBranding = ContributorBranding(BuildConfig.CONTRIBUTOR_HASH)
    private lateinit var web: WebView
    private var proxy: JavaScriptReplyProxy? = null
    @Volatile private var generation = 0
    @Volatile private var documentSession: DocumentSession? = null
    private var bootstrapStarted = false
    private data class CalendarRepairPrompt(val original: LoadedDocument, val token: String, val detail: String)
    private var calendarRepairPreview: CalendarRepairPrompt? = null
    private var calendarRepairDialog: AlertDialog? = null
    @Volatile private var restoreFenced = false
    private var exporting: String? = null
    private var calendarExportCount = 0
    private var importToken: String? = null
    private var documentBusy = false
    private var documentRequests = DocumentRequests()
    @Volatile private var startupUnsupportedWebView: String? = null
    @Volatile private var ready = false
    private var keyboardVisible = false
    @Volatile private var startupReadyAtElapsed = 0L
    private val startupOriginMs = android.os.SystemClock.elapsedRealtime()
    private enum class StartupPhase { CREATE_BEGIN, WEBVIEW_CREATE_BEGIN, WEBVIEW_CREATE_END,
        LOAD_URL, PAGE_STARTED, PAGE_VISIBLE, PAGE_FINISHED, BOOTSTRAP_REQUEST,
        VAULT_OPEN_BEGIN, VAULT_OPEN_END, INIT_REPLY, PAGE_ACKNOWLEDGED,
        ACTIVATION_BEGIN, ACTIVATION_END, NATIVE_READY, READY_REPLY }
    private fun startupMark(event: StartupPhase, epoch: Int = generation) {
        val now = android.os.SystemClock.elapsedRealtime()
        android.util.Log.d("MagnolieStartup", "event=${event.name} pid=${android.os.Process.myPid()} generation=$epoch elapsedRealtimeMs=$now sinceCreateMs=${now-startupOriginMs}")
    }
    private var printing = false
    private val network = java.util.concurrent.Executors.newSingleThreadExecutor()
    private val calendarImportWorker = java.util.concurrent.Executors.newSingleThreadExecutor()
    private val accountNetwork = java.util.concurrent.Executors.newSingleThreadExecutor()
    @Volatile private var accountCancellation: DavCancellation? = null
    private fun cancelAccountDiscovery() { accountCancellation?.cancel(); accountCancellation = null }
    private data class PendingDavTree(val document: DocumentRequests.Request, val request: DavAccountBridgeRequest,
        val folder: DavAccountService.VerifiedOriginalsFolder, val cancellation: DavCancellation)
    private var pendingDavTree: PendingDavTree? = null
    private val systemSourceWorker = java.util.concurrent.Executors.newSingleThreadExecutor()
    @Volatile private var systemSourceControl: AndroidSystemSources.Control? = null
    private class ImportRead(val request: SystemImportRequest, val control: AndroidSystemSources.Control)
    @Volatile private var importRead: ImportRead? = null
    private fun cancelImportRead() {
        val active = importRead ?: return
        importRead = null
        active.control.cancel()
    }
    private data class PendingSystemAccess(val request: SystemSourceRequest, val epoch: Int, val session: DocumentSession, val code: Int)
    private var systemPermissionGate = SystemPermissionGate.restore(currentProcess=SYSTEM_PERMISSION_PROCESS)
    private var pendingSystemAccess: PendingSystemAccess? = null
    private fun cancelSystemSources() {
        systemSourceControl?.cancel(); systemSourceControl = null
        cancelImportRead()
    }
    private fun dispatchSystemImport(message: JSONObject, epoch: Int, session: DocumentSession) {
        val request = SystemImportRequest.parse(message)
        cancelImportRead()
        val control = AndroidSystemSources.Control()
        val active = ImportRead(request, control).also { importRead = it }
        systemSourceWorker.execute {
            val payload = try {
                AndroidSystemRecords(applicationContext).read(request, control) {
                    check(currentPage(epoch, session) && ready && importRead === active) { "stale_request" }
                }
            } catch (_: SecurityException) { request.failure("permission_required") }
            catch (error: Exception) {
                val known = setOf("source_limit", "record_limit", "source_unavailable", "provider_changed", "stale_request", "provider_timeout")
                request.failure(if (error.message in known) error.message!!
                    else if (control.signal.isCanceled) "provider_timeout" else "provider_unavailable")
            } finally { control.close() }
            runOnUiThread {
                if (accountCurrent(epoch, session) && importRead === active) {
                    // Recheck at delivery: a permission revoked while the worker was finishing
                    // must not disclose the completed candidate to the old page.
                    val reply = when {
                        !currentPage(epoch, session) -> request.failure("stale_request")
                        checkSelfPermission(AndroidSystemSources.permission(request.kind)) != android.content.pm.PackageManager.PERMISSION_GRANTED -> request.failure("permission_required")
                        else -> payload
                    }
                    importRead = null
                    respond(SystemImportRequest.CALLBACK, reply, epoch)
                }
            }
        }
    }
    private fun dispatchAttachment(message: JSONObject, epoch: Int, session: DocumentSession) {
        val request = AttachmentLaunchRequest.parse(message)
        work({ error ->
            val reason = error.message?.takeIf { it in setOf("attachment_blocked", "attachment_not_saved", "invalid_url", "unsupported_action") }
                ?: "attachment_unavailable"
            respond(AttachmentLaunchRequest.CALLBACK, request.reply(false, reason), epoch)
        }) {
            val vault = AndroidStore.vault(this)
            vault.requireSession(session)
            val target = AttachmentLaunchPolicy.savedTarget(request, vault.read()?.getJSONObject("data") ?: error("attachment_not_saved"))
            runOnUiThread {
                if (!currentPage(epoch, session) || !ready) {
                    if (accountCurrent(epoch, session)) respond(AttachmentLaunchRequest.CALLBACK, request.reply(false, "stale_request"), epoch)
                    return@runOnUiThread
                }
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(target)).addCategory(Intent.CATEGORY_BROWSABLE))
                    // Acceptance by an Android handler is not a network/download success proof.
                    respond(AttachmentLaunchRequest.CALLBACK, request.reply(true), epoch)
                } catch (_: android.content.ActivityNotFoundException) {
                    respond(AttachmentLaunchRequest.CALLBACK, request.reply(false, "handler_unavailable"), epoch)
                } catch (_: SecurityException) {
                    respond(AttachmentLaunchRequest.CALLBACK, request.reply(false, "handler_denied"), epoch)
                } catch (_: Exception) {
                    respond(AttachmentLaunchRequest.CALLBACK, request.reply(false, "handler_failed"), epoch)
                }
            }
        }
    }
    private fun dispatchSystemSources(message: JSONObject, epoch: Int, session: DocumentSession) {
        val request = SystemSourceRequest.parse(message)
        if (pendingSystemAccess == null) systemPermissionGate.clearIfAlreadyGranted {
            checkSelfPermission(AndroidSystemSources.permission(it)) == android.content.pm.PackageManager.PERMISSION_GRANTED
        }
        if (request.kind != null && systemPermissionGate.pending != null) {
            respond("edsStatus",JSONObject().put("requestId",request.requestId).put("android",true)
                .put("systemAccountSyncImplemented",false).put("fehlerCode","permission_request_pending")
                .put("fehler",getString(R.string.unavailable)),epoch)
            return // Keep the original OS request until its correlated callback arrives.
        }
        val kind = request.kind
        if (kind != null) { systemSourceControl?.cancel(); systemSourceControl = null }
        if (kind != null && checkSelfPermission(AndroidSystemSources.permission(kind)) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            val code = systemPermissionGate.begin(kind)
            pendingSystemAccess = PendingSystemAccess(request,epoch,session,code)
            try { requestPermissions(arrayOf(AndroidSystemSources.permission(kind)),code) }
            catch (_: Exception) { systemPermissionGate.finish(code); pendingSystemAccess = null; readSystemSources(request,epoch,session) }
        } else readSystemSources(request,epoch,session)
    }
    private fun readSystemSources(request: SystemSourceRequest, epoch: Int, session: DocumentSession) {
        systemSourceControl?.cancel()
        val control = AndroidSystemSources.Control().also { systemSourceControl = it }
        systemSourceWorker.execute {
            try {
                if (!accountCurrent(epoch,session) || systemSourceControl !== control) return@execute
                var failed = false
                val snapshots = try { AndroidSystemSources(applicationContext).status(control) }
                    catch (_: Exception) { failed = true; emptyMap() }
                if (!accountCurrent(epoch,session) || systemSourceControl !== control) return@execute
                AndroidStore.io.execute sourceStatus@{
                    if (!accountCurrent(epoch,session) || systemSourceControl !== control) return@sourceStatus
                    val dav = try { DavAccountBridgeRequest.sources(AndroidDavAccounts.service(this).status(),request.requestId) }
                        catch (_: Exception) { JSONObject().put("android",true).put("systemAccountSyncImplemented",false)
                            .put("fehlerCode","account_unavailable").put("fehler",getString(R.string.unavailable)) }
                    val payload = SystemSourceBridge.merge(dav,snapshots,request.requestId)
                    if (failed) payload.put("fehlerCode","provider_unavailable").put("fehler",getString(R.string.unavailable))
                    runOnUiThread {
                        if (accountCurrent(epoch,session) && systemSourceControl === control) respond("edsStatus",payload,epoch)
                    }
                }
            } finally { control.close() }
        }
    }

    @Volatile private var holidayCancellation: DavCancellation? = null
    private fun cancelHolidayFetch() { holidayCancellation?.cancel(); holidayCancellation = null }
    private val printViews = mutableListOf<WebView>()
    private val handbook = TabletHandbook(this, ::secureSettings) { printDocument(it, true) }
    private val appName get() = applicationInfo.loadLabel(packageManager).toString()

    companion object {
        private val SYSTEM_PERMISSION_PROCESS = java.util.UUID.randomUUID().toString()
        const val ORIGIN = "https://appassets.androidplatform.net"
        const val START = "$ORIGIN/assets/web/index.html"
        fun allowedOrigin(uri: Uri): Boolean = trustedOrigin(uri.toString())
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        startupMark(StartupPhase.CREATE_BEGIN)
        documentRequests = DocumentRequests(savedInstanceState?.getInt("nextDocumentCode",100) ?: 100)
        systemPermissionGate = SystemPermissionGate.restore(savedInstanceState?.getInt("nextSystemAccessCode",1000) ?: 1000,
            savedInstanceState?.getInt("systemAccessPendingCode",-1)?.takeIf {it>=1000},
            savedInstanceState?.getString("systemAccessPendingKind"),savedInstanceState?.getString("systemAccessProcess"),SYSTEM_PERMISSION_PROCESS)
        window.setFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE,
            android.view.WindowManager.LayoutParams.FLAG_SECURE)
        startupMark(StartupPhase.WEBVIEW_CREATE_BEGIN)
        web = WebView(this)
        startupMark(StartupPhase.WEBVIEW_CREATE_END)
        val bookBackground = Color.rgb(38,55,46)
        web.setBackgroundColor(bookBackground)
        secureSettings(web)
        web.settings.javaScriptEnabled = true
        web.settings.builtInZoomControls = true
        web.settings.displayZoomControls = false
        web.settings.setSupportZoom(true)
        WebView.setWebContentsDebuggingEnabled(false)
        CookieManager.getInstance().setAcceptCookie(false)
        val loader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this)).build()
        web.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                if (!allowedOrigin(request.url)) return blocked()
                if (request.url.toString() == "$ORIGIN/assets/web/kaffee-qr.png") {
                    if (!ready || request.isForMainFrame || request.method != "GET") return blocked()
                    return try {
                        val png = assets.open("web/kaffee-qr.mga").use { ProtectedCoffeeQr.decode(it.readBytes()) }
                        WebResourceResponse("image/png", null, 200, "OK",
                            mapOf("Cache-Control" to "no-store", "X-Content-Type-Options" to "nosniff"),
                            ByteArrayInputStream(png))
                    } catch (_: Exception) { blocked() }
                }
                return loader.shouldInterceptRequest(request.url) ?: blocked()
            }
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
                !request.isForMainFrame || request.url.toString() != START
            override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) = handler.cancel()
            override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                cancelHolidayFetch(); cancelAccountDiscovery(); cancelSystemSources()
                clearCalendarRepairUi()
                generation++; proxy = null; ready = false; startupReadyAtElapsed = 0L
                documentSession = null; bootstrapStarted = false; restoreFenced = false
                exporting = null; importToken = null; documentBusy = false
                clearDavTree()
                startupMark(StartupPhase.PAGE_STARTED)
            }
            override fun onPageCommitVisible(view: WebView, url: String) { startupMark(StartupPhase.PAGE_VISIBLE) }
            override fun onPageFinished(view: WebView, url: String) { startupMark(StartupPhase.PAGE_FINISHED) }
            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                cancelHolidayFetch(); cancelAccountDiscovery(); cancelSystemSources()
                clearCalendarRepairUi()
                generation++; ready = false; startupReadyAtElapsed = 0L; proxy = null; documentSession = null
                clearDavTree(); view.destroy(); fatal(); return true
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                callback.onReceiveValue(null)
                respond("error",getString(R.string.unavailable))
                return true
            }
        }
        if (WebViewStartup.terminalReason(WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) != null) {
            unsupportedWebView(); return
        }
        WebViewCompat.addWebMessageListener(web, "TabletNative", setOf(ORIGIN)) { _, message, origin, mainFrame, reply ->
            if (!mainFrame || !allowedOrigin(origin) || web.url != START) return@addWebMessageListener
            proxy = reply
            try {
                val raw = message.data ?: error("String JSON required")
                require(raw.length <= MAX_BYTES)
                dispatch(parseObject(raw))
            } catch (_: Exception) { respond("error", getString(R.string.failed)) }
        }
        // Observe the IME before the decor fits or consumes the insets for its content.
        window.decorView.setOnApplyWindowInsetsListener { decor, insets ->
            val visible = WindowInsetsCompat.toWindowInsetsCompat(insets, decor)
                .isVisible(WindowInsetsCompat.Type.ime())
            if (keyboardVisible != visible) {
                keyboardVisible = visible
                if (ready) web.evaluateJavascript("window.Tablet.setKeyboardVisible($visible)", null)
            }
            decor.onApplyWindowInsets(insets)
        }
        // The padding belongs to the parent that measures the browser viewport.
        setContentView(FrameLayout(this).apply {
            setBackgroundColor(bookBackground)
            setOnApplyWindowInsetsListener { frame, insets ->
                if (Build.VERSION.SDK_INT >= 30) {
                    val handled = WindowInsets.Type.systemBars() or WindowInsets.Type.ime()
                    val occupied = insets.getInsets(handled)
                    frame.setPadding(occupied.left, occupied.top, occupied.right, occupied.bottom)
                    WindowInsets.Builder(insets).setInsets(handled, Insets.NONE).build()
                } else {
                    @Suppress("DEPRECATION")
                    frame.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop,
                        insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
                    @Suppress("DEPRECATION")
                    insets.replaceSystemWindowInsets(0, 0, 0, 0)
                }
            }
            addView(web)
        })
        window.decorView.requestApplyInsets()
        startupMark(StartupPhase.LOAD_URL)
        web.loadUrl(START)
        val app = applicationContext
        AndroidStore.io.execute { AndroidDavUploadJobs.restore(app) }
    }

    @Suppress("DEPRECATION")
    private fun secureSettings(view: WebView) {
        view.settings.apply {
            allowFileAccess = false; allowContentAccess = false
            allowFileAccessFromFileURLs = false; allowUniversalAccessFromFileURLs = false
            domStorageEnabled = false; databaseEnabled = false; saveFormData = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            javaScriptCanOpenWindowsAutomatically = false; setSupportMultipleWindows(false)
            mediaPlaybackRequiresUserGesture = true
            if (WebViewFeature.isFeatureSupported(WebViewFeature.SAFE_BROWSING_ENABLE))
                WebSettingsCompat.setSafeBrowsingEnabled(this,true)
            cacheMode = WebSettings.LOAD_NO_CACHE
        }
    }
    private fun blocked() = WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden", emptyMap(), ByteArrayInputStream(byteArrayOf()))
    private fun respond(callback: String, payload: Any, epoch: Int = generation) {
        runOnUiThread {
            if (!isDestroyed && epoch == generation) {
                val target = proxy
                target?.postMessage(JSONObject().put("callback", callback).put("payload", payload).toString())
                if (target != null && callback == "init") startupMark(StartupPhase.INIT_REPLY, epoch)
                if (target != null && callback == "ready") startupMark(StartupPhase.READY_REPLY, epoch)
            }
        }
    }
    private fun unsupportedWebView() {
        // This branch precedes LOAD_URL/bootstrap: no vault read or save occurred.
        val provider=try {WebViewCompat.getCurrentWebViewPackage(this)} catch (_: Exception) {null}
        val name=WebViewStartup.providerPackage(provider?.packageName)
        val version=WebViewStartup.providerVersion(provider?.versionName)
        val label=try {provider?.applicationInfo?.loadLabel(packageManager)?.toString()?.take(128)} catch (_: Exception) {null}
        UnsupportedWebViewScreen.show(this,appName,name,label,version) {recreate()}
        startupUnsupportedWebView=JSONObject().put("reason",WebViewStartup.TERMINAL_REASON)
            .put("requiredFeature",WebViewStartup.REQUIRED_FEATURE).put("supported",false)
            .put("providerPackage",name ?: JSONObject.NULL).put("providerVersion",version ?: JSONObject.NULL).toString()
    }
    private fun fatal() {
        setContentView(TextView(this).apply {
            text = "$appName\n\n${getString(R.string.save_failed)}\n${getString(R.string.unavailable)}"
            setPadding(32,32,32,32); textSize = 20f
        })
    }
    private fun currentPage(epoch: Int, session: DocumentSession): Boolean =
        !isDestroyed && epoch == generation && session == documentSession && !restoreFenced

    private fun openDocument(intent: Intent, export: Boolean, epoch: Int, session: DocumentSession,
                             format: ImportFormat = ImportFormat.JSON, requestId: String? = null) {
        if (!currentPage(epoch,session)) return
        try {
            val request = documentRequests.begin(export,epoch,session,format,requestId)
            startActivityForResult(intent,request.code)
        } catch (_: Exception) {
            if (format == ImportFormat.CONTACT_PHOTO) {
                documentRequests.cancel()
                documentBusy = false
                contactPhotoReply(session, epoch, requestId)
            } else {
                cancelDocument()
                respond("error",getString(R.string.unavailable),epoch)
            }
        }
    }
    private fun work(onError: (Exception) -> Unit = { error ->
        if (error is CommitFailure && error.outcome != "before-commit") {
            cancelAccountDiscovery(); cancelSystemSources(); ready = false; startupReadyAtElapsed = 0L; restoreFenced = true
            respond("storageBlocked",JSONObject().put("outcome",error.outcome).put("text",getString(R.string.save_failed)))
        } else respond("error",getString(R.string.failed))
    }, action: () -> Unit) {
        val epoch = generation
        AndroidStore.io.execute {
            if (epoch != generation || isDestroyed) return@execute
            try { action() } catch (error: Exception) {
                runOnUiThread { if (epoch == generation && !isDestroyed) onError(error) }
            }
        }
    }
    // Account revisions are independent from saves to this page's Organizer book.
    // Same-session authority survives a pending book-save ACK, but never a reload/restore.
    private fun accountCurrent(epoch: Int, session: DocumentSession): Boolean =
        !isDestroyed && epoch == generation && documentSession?.id == session.id && ready && !restoreFenced

    private fun accountReply(callback: String, payload: JSONObject, epoch: Int, session: DocumentSession,
                             cancellation: DavCancellation? = null) {
        runOnUiThread {
            if (accountCurrent(epoch,session) && (cancellation == null || accountCancellation === cancellation))
                respond(callback,payload,epoch)
        }
    }

    private fun accountFailure(command: String, requestId: String?, error: Exception, epoch: Int,
                               session: DocumentSession, cancellation: DavCancellation? = null) {
        if (error is java.util.concurrent.CancellationException || cancellation != null && accountCancellation !== cancellation) {
            if (command == DavAccountBridgeRequest.FILE_GRANT)
                accountReply(DavAccountBridgeRequest.callback(command), davTreeCancelled(requestId), epoch, session)
            return
        }
        // Never manufacture an empty provider snapshot to stand in for a failed read.
        AndroidStore.io.execute {
            if (!accountCurrent(epoch,session) || cancellation != null && accountCancellation !== cancellation) return@execute
            val code = DavAccountService.errorCode(error)
            val actual = try { AndroidDavAccounts.service(this).status() } catch (_: Exception) { null }
            val payload = DavAccountBridgeRequest.failure(command, requestId, actual, code,
                AndroidDavOriginalsTrees(contentResolver)::hasPermission)
            accountReply(DavAccountBridgeRequest.callback(command),payload,epoch,session,cancellation)
        }
    }

    private fun davTreeCancelled(requestId: String?) = JSONObject().put("requestId", requestId).put("cancelled", true)

    private fun davAccountPayload(status: DavAccountStatus, requestId: String? = null, persisted: Boolean? = null): JSONObject =
        DavAccountBridgeRequest.accountPayload(status, requestId, persisted, AndroidDavOriginalsTrees(contentResolver)::hasPermission,
            uploadScheduled = { direction, grant -> AndroidDavUploadJobs.isScheduled(applicationContext, direction, grant) })

    @Suppress("DEPRECATION")
    private fun chooseDavTree(request: DavAccountBridgeRequest, folder: DavAccountService.VerifiedOriginalsFolder,
                              epoch: Int, session: DocumentSession, cancellation: DavCancellation) {
        runOnUiThread {
            if (!accountCurrent(epoch, session)) return@runOnUiThread
            if (accountCancellation !== cancellation) {
                respond(request.callback, davTreeCancelled(request.requestId), epoch)
                return@runOnUiThread
            }
            if (documentBusy) {
                respond(request.callback, DavAccountBridgeRequest.failure(request.command, request.requestId, null, "document_busy"), epoch)
                return@runOnUiThread
            }
            try {
                val selection = documentRequests.begin(false, epoch, session, requestId = request.requestId, accountScoped = true)
                pendingDavTree = PendingDavTree(selection, request, folder, cancellation)
                documentBusy = true
                startActivityForResult(AndroidDavOriginalsTrees(contentResolver).chooser(requireNotNull(request.direction)), selection.code)
            } catch (_: Exception) {
                clearDavTree()
                respond(request.callback, DavAccountBridgeRequest.failure(request.command, request.requestId, null, "folder_chooser_unavailable"), epoch)
            }
        }
    }

    private fun clearDavTree() {
        pendingDavTree = null
        documentRequests.cancel()
        documentBusy = false
    }

    private fun finishDavTree(selection: PendingDavTree, resultCode: Int, data: Intent?) {
        val (document, request, folder, cancellation) = selection
        if (resultCode != RESULT_OK || data?.data == null) {
            clearDavTree()
            if (accountCurrent(document.generation, document.session))
                respond(request.callback, davTreeCancelled(request.requestId), document.generation)
            return
        }
        AndroidStore.io.execute {
            fun requireSelection() {
                cancellation.check()
                if (!accountCurrent(document.generation, document.session) || !documentRequests.isActive(document))
                    throw java.util.concurrent.CancellationException()
            }
            var payload: JSONObject? = null
            try {
                requireSelection()
                val service = AndroidDavAccounts.service(this)
                val before = service.status()
                if (before.revision != folder.revision) throw DavAccountException("conflict")
                val trees = AndroidDavOriginalsTrees(contentResolver)
                val direction = requireNotNull(request.direction)
                val saved = trees.persist(data, direction, before.configuration?.originals.orEmpty(), cancellation) { tree, owned, current ->
                    requireSelection()
                    service.saveOriginalsFolder(folder, direction, tree, request.applyDeletions, owned) {
                        requireSelection()
                        current()
                    }
                }
                AndroidDavUploadJobs.reconcile(applicationContext, saved)
                trees.releaseRemoved(before.configuration?.originals.orEmpty(), saved.configuration?.originals.orEmpty())
                payload = JSONObject().put("requestId", request.requestId).put("ok", true).put("status", davAccountPayload(saved))
            } catch (_: java.util.concurrent.CancellationException) {
                payload = davTreeCancelled(request.requestId)
            }
            catch (error: Exception) {
                payload = DavAccountBridgeRequest.failure(request.command, request.requestId, null, DavAccountService.errorCode(error))
            } finally {
                runOnUiThread {
                    if (pendingDavTree === selection) clearDavTree()
                    if (payload != null && accountCurrent(document.generation, document.session))
                        respond(request.callback, payload, document.generation)
                }
            }
        }
    }

    private fun dispatchAccount(message: JSONObject, epoch: Int, session: DocumentSession) {
        val command = message.getString("cmd")
        val requestId = (message.opt("requestId") as? String)?.takeIf { it.isNotEmpty() && it.toByteArray().size <= 1024 }
        val request = try { DavAccountBridgeRequest.parse(message) } catch (error: Exception) {
            accountFailure(command,requestId,error,epoch,session); return
        }
        if (request.discovery || command == "baum_briefkasten_speichern" || command == DavAccountBridgeRequest.FILE_GRANT)
            cancelAccountDiscovery()
        val cancellation = if (request.discovery) DavCancellation().also { accountCancellation = it } else null
        fun currentRequest(): Boolean {
            if (!accountCurrent(epoch, session)) return false
            if (cancellation == null || accountCancellation === cancellation) return true
            if (command == DavAccountBridgeRequest.FILE_GRANT)
                accountReply(request.callback, davTreeCancelled(requestId), epoch, session)
            return false
        }
        AndroidStore.io.execute {
            if (!currentRequest()) return@execute
            try {
                cancellation?.check()
                // Keystore/configuration initialization and mutations never run on the UI thread.
                val service = AndroidDavAccounts.service(this)
                if (request.discovery) {
                    accountNetwork.execute accountDiscovery@{
                        if (!currentRequest()) return@accountDiscovery
                        try {
                            cancellation!!.check()
                            val revision = requireNotNull(request.expectedRevision)
                            if (command == DavAccountBridgeRequest.FILE_GRANT) {
                                val folder = service.captureOriginalsFolder(revision, requireNotNull(request.remoteFolder), cancellation)
                                chooseDavTree(request, folder, epoch, session, cancellation)
                                return@accountDiscovery
                            }
                            val payload = if (command == DavAccountBridgeRequest.CHECK_FILE_FOLDER) {
                                service.verifyOriginalsFolder(revision, requireNotNull(request.remoteFolder), cancellation)
                                JSONObject().put("requestId", request.requestId).put("revision", revision)
                                    .put("ok", true).put("verifiedCollection", true)
                            } else {
                                val result = service.discover(revision, cancellation)
                                if (command == "baum_dav_pruefen")
                                    JSONObject(result.connectionTestPayload(requireNotNull(request.requestId)))
                                else davAccountPayload(result.status, request.requestId)
                            }
                            accountReply(request.callback,payload,epoch,session,cancellation)
                        } catch (error: Exception) { accountFailure(command,request.requestId,error,epoch,session,cancellation) }
                    }
                } else {
                    if (!accountCurrent(epoch,session)) return@execute
                    val payload = when (command) {
                        "baum_briefkasten_speichern" -> {
                            val before = service.status().configuration?.originals.orEmpty()
                            val saved = service.save(requireNotNull(request.expectedRevision), requireNotNull(request.configuration),
                                request.applicationPassword, request.clearPassword)
                            AndroidDavUploadJobs.reconcile(applicationContext, saved)
                            AndroidDavOriginalsTrees(contentResolver).releaseRemoved(before, saved.configuration?.originals.orEmpty())
                            davAccountPayload(saved, request.requestId, true)
                        }
                        DavAccountBridgeRequest.FILE_GRANT -> {
                            val before = service.status().configuration?.originals.orEmpty()
                            val saved = service.revokeOriginalsFolder(requireNotNull(request.expectedRevision), requireNotNull(request.direction))
                            AndroidDavUploadJobs.reconcile(applicationContext, saved)
                            AndroidDavOriginalsTrees(contentResolver).releaseRemoved(before, saved.configuration?.originals.orEmpty())
                            JSONObject().put("requestId", request.requestId).put("ok", true).put("status", davAccountPayload(saved))
                        }
                        "eds_status" -> DavAccountBridgeRequest.sources(service.status(),request.requestId)
                        else -> davAccountPayload(service.status(), request.requestId)
                    }
                    accountReply(request.callback,payload,epoch,session)
                }
            } catch (error: Exception) { accountFailure(command,request.requestId,error,epoch,session,cancellation) }
        }
    }

    private fun clearCalendarRepairUi() {
        calendarRepairPreview = null
        calendarRepairDialog?.dismiss()
        calendarRepairDialog = null
    }

    private fun initializePage(loaded: LoadedDocument, epoch: Int, calendarRepairDeclined: Boolean = false) {
        runOnUiThread {
            if (epoch != generation || isDestroyed || isFinishing) return@runOnUiThread
            documentSession = loaded.session
            respond("init", JSONObject().put("daten", loaded.value?.getJSONObject("data") ?: JSONObject.NULL)
                .put("calendarRepairDeclined", calendarRepairDeclined)
                .put("session", loaded.session.id).put("revision", loaded.session.revision)
                .put("contributorAktiv", contributorBranding.enabled), epoch)
        }
    }

    private fun previewCalendarRepair(loaded: LoadedDocument, epoch: Int) {
        val offer = loaded.calendarRepair ?: return initializePage(loaded, epoch)
        val rows = offer.preview.getJSONArray("termine")
        val retained = (0 until rows.length()).asSequence().map(rows::getJSONObject)
            .first { it.optString("id") == offer.retainedId }
        val detail = listOf(retained.optString("titel").take(150), retained.optString("datum").take(16),
            retained.optString("zeit").take(12)).joinToString(" ").filterNot(Char::isISOControl).trim()
        val prompt = CalendarRepairPrompt(loaded.copy(calendarRepair = null), offer.token, detail)
        runOnUiThread {
            if (epoch != generation || isDestroyed || isFinishing) return@runOnUiThread
            val session = loaded.session
            calendarRepairPreview = prompt
            respond("calendarRepairPreview", JSONObject().put("daten", offer.preview)
                .put("session", session.id).put("revision", session.revision)
                .put("retainedId", offer.retainedId), epoch)
            web.postDelayed({
                val pending = calendarRepairPreview
                if (epoch == generation && pending != null && pending.original.session == session) {
                    calendarRepairPreview = null
                    finishCalendarRepair(pending, epoch, false)
                }
            }, 10_000L)
        }
    }

    private fun receiveCalendarRepairPreview(message: JSONObject, epoch: Int, session: DocumentSession) {
        val prompt = calendarRepairPreview ?: return
        if (prompt.original.session != session || documentSession != null || restoreFenced) return
        calendarRepairPreview = null
        if (message.opt("valid") != true) {
            finishCalendarRepair(prompt, epoch, false)
            return
        }
        calendarRepairDialog = AlertDialog.Builder(this).setTitle(R.string.calendar_pair_repair_title)
            .setMessage(listOf(prompt.detail, getString(R.string.calendar_pair_repair_message))
                .filter(String::isNotEmpty).joinToString("\n\n"))
            .setNegativeButton(R.string.cancel) { _, _ -> finishCalendarRepair(prompt, epoch, false) }
            .setOnCancelListener { finishCalendarRepair(prompt, epoch, false) }
            .setPositiveButton(R.string.calendar_pair_repair_confirm) { _, _ -> finishCalendarRepair(prompt, epoch, true) }
            .show()
    }

    private fun finishCalendarRepair(prompt: CalendarRepairPrompt, epoch: Int, approved: Boolean) {
        if (epoch != generation || isDestroyed || isFinishing || documentSession != null) return
        val declined = !approved && calendarRepairDialog != null
        calendarRepairDialog = null
        work({ error ->
            respond("storageBlocked", JSONObject().put("text", getString(R.string.save_failed))
                .put("outcome", (error as? CommitFailure)?.outcome ?: "rejected"), epoch)
        }) {
            val vault = AndroidStore.vault(this)
            val session = prompt.original.session
            if (approved) {
                val repaired = vault.repairCalendarPair(session, prompt.token)
                initializePage(repaired, epoch)
                try { scheduleReminders(this, requireNotNull(repaired.value)) }
                catch (_: Exception) { respond("notice", getString(R.string.limits), epoch) }
            } else {
                vault.cancelCalendarPairRepair(session, prompt.token)
                initializePage(prompt.original, epoch, calendarRepairDeclined = declined)
            }
        }
    }

    private fun dispatch(message: JSONObject) {
        val epoch = generation
        val cmd = message.getString("cmd")
        val session = if (cmd == "bereit") null else DocumentSession(message.getString("session"),message.getString("revision"))
        // A save ACK can advance the document revision while the original read is pending.
        if (cmd == SystemImportRequest.CANCEL) {
            if (accountCurrent(epoch, requireNotNull(session)) && importRead?.request?.matchesCancel(message) == true)
                cancelImportRead()
            return
        }
        if (cmd == "tablet_calendar_repair_preview") {
            receiveCalendarRepairPreview(message, epoch, requireNotNull(session))
            return
        }
        if (cmd != "bereit") {
            // This timer only reschedules the current persisted state, never its supplied snapshot.
            // A save ACK may still be in transit when the same page's timer fires.
            if (cmd == "erinnerung_einrichten" || cmd == "tablet_calendar_import_done" ||
                cmd == "tablet_book_layout" || cmd == "tablet_book_tab_order" || cmd == "tablet_contact_photo" ||
                cmd in DavAccountBridgeRequest.commands || cmd in SystemSourceRequest.commands) check(session?.id == documentSession?.id)
            else check(session == documentSession)
            check(!restoreFenced && (ready || cmd == "tablet_loaded"))
        }
        if (cmd in SystemSourceRequest.commands) {
            dispatchSystemSources(message,epoch,requireNotNull(session)); return
        }
        if (cmd == SystemImportRequest.COMMAND) {
            dispatchSystemImport(message, epoch, requireNotNull(session)); return
        }
        if (cmd == "sozial") {
            dispatchAttachment(message, epoch, requireNotNull(session)); return
        }
        if (cmd in DavAccountBridgeRequest.commands) {
            dispatchAccount(message, epoch, requireNotNull(session)); return
        }
        when (cmd) {
            "bereit" -> {
                check(!bootstrapStarted); bootstrapStarted = true
                startupMark(StartupPhase.BOOTSTRAP_REQUEST, epoch)
                work({ fatal() }) {
                    startupMark(StartupPhase.VAULT_OPEN_BEGIN, epoch)
                    val loaded = AndroidStore.vault(this).openSession(offerCalendarRepair = true)
                    startupMark(StartupPhase.VAULT_OPEN_END, epoch)
                    previewCalendarRepair(loaded, epoch)
                }
            }
            "tablet_loaded" -> {
                startupMark(StartupPhase.PAGE_ACKNOWLEDGED, epoch)
                work({ fatal() }) {
                    startupMark(StartupPhase.ACTIVATION_BEGIN, epoch)
                    AndroidStore.vault(this).activate(requireNotNull(session))
                    startupMark(StartupPhase.ACTIVATION_END, epoch)
                    runOnUiThread { if (epoch == generation) {
                        startupReadyAtElapsed = android.os.SystemClock.elapsedRealtime()
                        ready = true
                        updateBookOrientation(resources.configuration)
                        if (keyboardVisible) web.evaluateJavascript("window.Tablet.setKeyboardVisible(true)", null)
                        startupMark(StartupPhase.NATIVE_READY, epoch)
                    } }
                    val layoutPreferences = getPreferences(MODE_PRIVATE)
                    val tabOrder = runCatching { JSONArray(layoutPreferences.getString("book-tab-order","[]")) }
                        .getOrElse { JSONArray() }
                    respond("ready",JSONObject().put("session",session.id).put("revision",session.revision)
                        .put("bookLayoutAutomatic",layoutPreferences.getBoolean("book-layout-automatic",true))
                        .put("bookLayoutCompact",layoutPreferences.getBoolean("book-layout-compact",false))
                        .put("bookTabOrder",tabOrder),epoch)
                }
            }
            "contributor_pruefen" -> {
                respond("contributorGeprueft", JSONObject()
                    .put("session", requireNotNull(session).id)
                    .put("ok", contributorBranding.verifies(message.opt("key") as? String)), epoch)
            }
            "speichern" -> {
                val id = message.getLong("id")
                work({ error ->
                    val reload = !AndroidStore.vault(this).isWritable(requireNotNull(session))
                    if (reload) { cancelAccountDiscovery(); cancelSystemSources(); ready = false; startupReadyAtElapsed = 0L; restoreFenced = true }
                    respond("gespeichert",JSONObject().put("id",id).put("ok",false)
                        .put("session",session!!.id).put("expectedRevision",session.revision)
                        .put("reloadRequired",reload).put("outcome",(error as? CommitFailure)?.outcome ?: "rejected")
                        .put("fehler",getString(R.string.save_failed)),epoch)
                }) {
                    val state = AndroidStore.vault(this).save(requireNotNull(session),message.getString("text"),message.getJSONArray("alarms"))
                    runOnUiThread { if (epoch == generation) documentSession = DocumentSession(session.id,state.getString("revision")) }
                    respond("gespeichert",JSONObject().put("id",id).put("ok",true).put("session",session.id)
                        .put("expectedRevision",session.revision).put("revision",state.getString("revision")),epoch)
                    try { scheduleReminders(this,state) } catch (_: Exception) { respond("notice",getString(R.string.limits),epoch) }
                }
            }
            "mutations_snapshot" -> {
                val document = requireNotNull(session)
                val token = message.get("token")
                require(token is String && token.matches(Regex("[a-z0-9]{1,32}")))
                val reason = message.getString("reason")
                val kind = requireNotNull(ContactCheckpoint.entries.find { it.reason == reason })
                fun reply(ok: Boolean) {
                    respond("mutationsSnapshot", JSONObject().put("token", token).put("ok", ok)
                        .put("session", document.id).put("revision", document.revision), epoch)
                }
                work({ reply(false) }) {
                    AndroidStore.vault(this).checkpointContacts(document, kind)
                    reply(true)
                }
            }
            "tablet_book_layout" -> {
                val automatic = message.get("automatic")
                val compact = message.get("compact")
                require(automatic is Boolean && compact is Boolean)
                getPreferences(MODE_PRIVATE).edit().putBoolean("book-layout-automatic",automatic)
                    .putBoolean("book-layout-compact",compact).apply()
            }
            "tablet_book_tab_order" -> {
                val order = message.getJSONArray("order")
                val sections = setOf("kalender","aufgaben","adressen","notizen","jahrestage","planer","gesundheit","custom")
                require(order.length() == sections.size)
                val names = (0 until order.length()).map { order.get(it) }
                require(names.toSet() == sections)
                getPreferences(MODE_PRIVATE).edit().putString("book-tab-order",order.toString()).apply()
            }
            "feiertage" -> {
                val authority = requireNotNull(session)
                val requestId = message.opt("requestId") as? String
                require(requestId == null || (requestId.isNotEmpty() && requestId.toByteArray().size <= 1024))
                cancelHolidayFetch()
                val cancellation = DavCancellation().also { holidayCancellation = it }
                val failure: (Exception) -> Unit = {
                    val payload = JSONObject().put("fehler",getString(R.string.failed))
                    if (requestId != null) payload.put("requestId",requestId)
                    if (holidayCancellation === cancellation && documentSession?.id == authority.id && !restoreFenced)
                        respond("feiertageErgebnis",payload,epoch)
                }
                // Obtain persisted preferences on the storage queue; HTTP never blocks saves.
                work(failure) {
                    val vault = AndroidStore.vault(this)
                    vault.requireSession(authority)
                    val selected = vault.read()?.getJSONObject("data")?.optJSONObject("einstellungen")
                        ?.optJSONObject("regional")?.optString("language","system") ?: "system"
                    val language = if (selected == "system") java.util.Locale.getDefault().language else selected
                    val query = HolidayService.Query.fromMessage(message,language)
                    network.execute {
                        try {
                            val payload = HolidayService().fetch(query,cancellation).callbackValue()
                            runOnUiThread {
                                if (holidayCancellation === cancellation && documentSession?.id == authority.id && !restoreFenced)
                                    respond("feiertageErgebnis",payload,epoch)
                            }
                        } catch (error: Exception) { runOnUiThread { failure(error) } }
                    }
                }
            }
            "tablet_contact_photo" -> {
                val document = requireNotNull(session)
                val id = message.getString("requestId")
                require(java.util.UUID.fromString(id).toString() == id)
                if (documentBusy || !currentPage(epoch, document)) contactPhotoReply(document, epoch, id)
                else {
                    documentBusy = true
                    openDocument(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "image/*"
                        putExtra(Intent.EXTRA_MIME_TYPES, ContactPhotoInput.mimeTypes)
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }, false, epoch, document, ImportFormat.CONTACT_PHOTO, id)
                }
            }
            "tablet_import" -> {
                check(!documentBusy)
                val format = when (message.opt("format")) { "json" -> ImportFormat.JSON; "ics" -> ImportFormat.ICS; else -> error("Explicit import format required") }
                val requestId = message.opt("requestId") as? String
                check(format != ImportFormat.ICS || requestId != null && requestId.isNotEmpty() && requestId.toByteArray().size <= 1024)
                documentBusy = true
                openDocument(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = if (format == ImportFormat.ICS) "*/*" else "application/json"
                    if (format == ImportFormat.ICS) putExtra(Intent.EXTRA_MIME_TYPES,arrayOf("text/calendar","application/ics","text/plain","application/octet-stream"))
                },false,epoch,requireNotNull(session),format,requestId)
            }
            "tablet_calendar_import_done" -> {
                val active = documentRequests.active()
                check(active != null && active.format == ImportFormat.ICS && active.session.id == session?.id &&
                    active.requestId == message.opt("requestId") && active.code == message.getInt("pickerToken"))
                check(documentRequests.finish(active.code)); documentBusy = false
            }
            "tablet_export_ics" -> {
                check(!documentBusy)
                val selected = try { CalendarExportRequest.parse(message) } catch (_: Exception) {
                    val id = (message.opt("requestId") as? String)?.takeIf { it.isNotEmpty() && it.toByteArray().size <= 1024 }
                    respond("exportErgebnis",JSONObject().put("requestId",id).put("session",session?.id).put("ok",false),epoch)
                    return
                }
                documentBusy = true
                val request = documentRequests.begin(true,epoch,requireNotNull(session),requestId=selected.requestId,exportFormat=ExportFormat.ICS)
                prepareCalendarExport(selected,request)
            }
            "tablet_export" -> {
                check(!documentBusy); documentBusy=true
                password { chars -> work({ cancelDocument(); respond("error",getString(R.string.failed)) }) {
                    try {
                        AndroidStore.vault(this).requireSession(requireNotNull(session))
                        val data = AndroidStore.vault(this).read()?.getJSONObject("data") ?: error("No data")
                         val sealed = Portable.seal(data.toString(),chars)
                         runOnUiThread {
                             if (!currentPage(epoch,session)) return@runOnUiThread
                             exporting=sealed
                             openDocument(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                                 addCategory(Intent.CATEGORY_OPENABLE); type="application/json"
                                  putExtra(Intent.EXTRA_TITLE,"Magnolie-Organizer-Android-Tablet-encrypted.json")
                             },true,epoch,session)
                        }
                    } finally { chars.fill('\u0000') }
                } }
            }
            "tablet_replace" -> {
                check(documentBusy && importToken != null && message.getString("token") == importToken)
                val token = requireNotNull(importToken)
                AlertDialog.Builder(this).setTitle(R.string.restore)
                    .setMessage(getString(R.string.replacement).replace("%(path)s","JSON")+"\n\n"+getString(R.string.limits))
                    .setNegativeButton(R.string.cancel) { _,_ -> cancelDocument() }
                    .setOnCancelListener { cancelDocument() }
                    .setPositiveButton(R.string.restore) { _,_ ->
                        if (epoch == generation && session == documentSession && !restoreFenced) {
                            cancelHolidayFetch(); cancelAccountDiscovery(); cancelSystemSources()
                            restoreFenced = true; ready = false; startupReadyAtElapsed = 0L
                            work({ error -> respond("restoreFailed",JSONObject().put("token",token)
                                .put("outcome",(error as? CommitFailure)?.outcome ?: "before-commit")
                                .put("text",getString(R.string.import_failed)),epoch) }) {
                                val restored = AndroidStore.vault(this).replace(requireNotNull(session),token)
                                // Storage success is final. Scheduling is a separate, non-transactional follow-up.
                                respond("replaced",JSONObject().put("token",token),epoch)
                                try { scheduleReminders(this,restored) }
                                catch (_: Exception) { respond("notice",getString(R.string.limits),epoch) }
                            }
                        }
                    }.show()
            }
            "tablet_import_cancel" -> {
                check(importToken == message.getString("token")); cancelDocument()
            }
            "tablet_notifications" -> notifications(requireNotNull(session))
            "karte" -> {
                check(hasWindowFocus())
                val destination = AndroidMapDestination.from(message)
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, destination).addCategory(Intent.CATEGORY_BROWSABLE))
                } catch (_: ActivityNotFoundException) {
                    respond("error", getString(R.string.unavailable), epoch)
                }
            }
            "mail", "tablet_contact_website" -> {
                check(hasWindowFocus())
                val intent = if (cmd == "mail") {
                    val email = message.getString("email")
                    require(email.length <= 254 && android.util.Patterns.EMAIL_ADDRESS.matcher(email).matches())
                    Intent(Intent.ACTION_SENDTO, Uri.fromParts("mailto", email, null))
                } else {
                    val url = message.getString("url")
                    require(url.length <= 2048)
                    val parsed = java.net.URI(url)
                    require(parsed.scheme == "https" && !parsed.host.isNullOrBlank() && parsed.rawUserInfo == null)
                    Intent(Intent.ACTION_VIEW, Uri.parse(url)).addCategory(Intent.CATEGORY_BROWSABLE)
                }
                try {
                    startActivity(intent)
                } catch (_: ActivityNotFoundException) {
                    respond("error", getString(R.string.unavailable), epoch)
                }
            }
            "erinnerung_einrichten" -> work {
                val state = AndroidStore.vault(this).read() ?: error("No saved reminder state")
                scheduleReminders(this,state)
                respond("notice",getString(R.string.limits),epoch)
            }
            "tablet_about" -> AlertDialog.Builder(this).setTitle(appName).setMessage(R.string.limits)
                .setPositiveButton(R.string.close,null).show()
            "handbuch_oeffnen" -> handbook.show(message.getString("language"))
            "drucken" -> printDocument(message.getString("html"))
            "ablage_kopieren" -> {
                val clip = ClipData.newPlainText(appName,message.getString("text"))
                if (Build.VERSION.SDK_INT >= 33) clip.description.extras = android.os.PersistableBundle().apply {
                    putBoolean(android.content.ClipDescription.EXTRA_IS_SENSITIVE,true)
                }
                getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
            }
            "ablage_holen" -> {
                val clip = getSystemService(ClipboardManager::class.java).primaryClip
                respond("clipboard",clip?.getItemAt(0)?.text?.toString() ?: "")
            }
            "beenden_bereit" -> finish()
            "beenden_abgebrochen" -> Unit // Explicit cancellation, not an operation ACK.
            else -> respond("error",getString(R.string.unavailable)+" "+cmd)
        }
    }

    private fun password(next: (CharArray) -> Unit) {
        val epoch = generation
        val field = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            hint = getString(R.string.password)
            if (Build.VERSION.SDK_INT >= 26) importantForAutofill = android.view.View.IMPORTANT_FOR_AUTOFILL_NO
        }
        val dialog = AlertDialog.Builder(this).setTitle(R.string.password).setView(field)
            .setNegativeButton(R.string.cancel) { _,_ -> field.text.clear(); if (epoch == generation) cancelDocument() }
            .setOnCancelListener { field.text.clear(); if (epoch == generation) cancelDocument() }
            .setPositiveButton(android.R.string.ok,null).create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (epoch != generation || isDestroyed) { field.text.clear(); dialog.dismiss(); return@setOnClickListener }
                if (field.length() !in 8..1024) { field.error = "8 - 1024"; return@setOnClickListener }
                val chars = field.text.toString().toCharArray(); field.text.clear(); dialog.dismiss(); next(chars)
            }
        }
        dialog.show()
    }
    private fun cancelDocument(requestIdOverride: String? = null) {
        pendingDavTree?.let { tree ->
            clearDavTree()
            tree.cancellation.cancel()
            if (accountCurrent(tree.document.generation, tree.document.session))
                respond(tree.request.callback, davTreeCancelled(tree.request.requestId), tree.document.generation)
            return
        }
        runOnUiThread {
            if (restoreFenced) return@runOnUiThread
            val token = importToken; val session = documentSession
            val requestId = requestIdOverride ?: documentRequests.active()?.requestId
             exporting=null; importToken=null; documentBusy=false
             documentRequests.cancel()
            if (token != null && session != null) work {
                AndroidStore.vault(this).cancelImport(session,token)
                respond("cancelled",JSONObject().put("token",token))
            } else respond("cancelled",JSONObject().also { if (requestId != null) it.put("requestId",requestId) })
        }
    }
    @Deprecated("Platform Activity result API is sufficient for this isolated host")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        pendingDavTree?.takeIf { it.document.code == requestCode }?.let { tree ->
            val document = documentRequests.take(requestCode, generation, documentSession)
            if (document != null && document == tree.document && accountCurrent(document.generation, document.session))
                finishDavTree(tree, resultCode, data)
            else {
                clearDavTree()
                if (accountCurrent(tree.document.generation, tree.document.session))
                    respond(tree.request.callback, davTreeCancelled(tree.request.requestId), tree.document.generation)
            }
            return
        }
        val matched = documentRequests.matches(requestCode)
        val pendingRequest = if (matched) documentRequests.active() else null
        val selectedRequestId = pendingRequest?.requestId
        val request = documentRequests.take(requestCode,generation,documentSession)
        val uri = data?.data
        if (pendingRequest?.format == ImportFormat.CONTACT_PHOTO) {
            if (request == null) {
                documentBusy = false
                contactPhotoReply(pendingRequest.session, pendingRequest.generation, pendingRequest.requestId)
            } else if (resultCode != RESULT_OK || uri == null) {
                finishContactPhoto(request, cancelled = resultCode == RESULT_CANCELED)
            } else {
                readContactPhoto(uri, request)
            }
            return
        }
        if (request == null) {
            if (matched) {
                cancelDocument(selectedRequestId)
                if (pendingRequest?.exportFormat == ExportFormat.ICS) calendarExportReply(pendingRequest,false,true)
            }
            return
        }
        if (!documentBusy || !currentPage(request.generation,request.session)) return
        if (resultCode != RESULT_OK || uri == null) {
            cancelDocument()
            if (request.exportFormat == ExportFormat.ICS) calendarExportReply(request,false,true)
            return
        }
        if (request.export) {
            val text = exporting ?: run { cancelDocument(); return }
            val count = calendarExportCount
            val write: () -> Unit = {
                check(currentPage(request.generation,request.session) && documentRequests.isActive(request))
                // Success is emitted only after write, flush and close all return.
                CalendarExportRequest.write(contentResolver.openOutputStream(uri,"wt"),text)
                runOnUiThread {
                    if (currentPage(request.generation,request.session) && documentRequests.isActive(request)) {
                        exporting=null; documentBusy=false; documentRequests.finish(request.code)
                        if (request.exportFormat == ExportFormat.ICS) calendarExportReply(request,true,count=count)
                        else respond("notice",getString(R.string.saved),request.generation)
                    } else if (request.exportFormat == ExportFormat.ICS) calendarExportFailed(request)
                }
            }
            if (request.exportFormat == ExportFormat.ICS) {
                try { calendarImportWorker.execute {
                    try { write() } catch (_: Exception) { calendarExportFailed(request) }
                } } catch (_: java.util.concurrent.RejectedExecutionException) { calendarExportFailed(request) }
            } else work({cancelDocument();respond("error",getString(R.string.failed))},write)
        } else if (request.format == ImportFormat.ICS) {
            readCalendar(uri,request)
        } else work({cancelDocument();respond("error",getString(R.string.import_failed))}) {
            val bytes = contentResolver.openInputStream(uri)?.use { input ->
                val output = java.io.ByteArrayOutputStream(); val buffer = ByteArray(8192)
                while (true) { val n = input.read(buffer); if (n < 0) break
                    require(output.size()+n <= MAX_BYTES); output.write(buffer,0,n) }
                output.toByteArray()
            } ?: error("No input stream")
            val text = decodeUtf8(bytes)
            val obj = parseObject(text)
            if (obj.has("ciphertext")) runOnUiThread {
                if (currentPage(request.generation,request.session)) password { chars ->
                    work({cancelDocument();respond("error",getString(R.string.import_failed))}) {
                        try { offerImport(Portable.open(text,chars),request) } finally { chars.fill('\u0000') }
                    }
                }
            } else { validateData(obj); offerImport(text,request) }
        }
    }
    private fun contactPhotoReply(session: DocumentSession, epoch: Int, id: String?,
                                 photo: ContactPhotoInput.Photo? = null, cancelled: Boolean = false) {
        if (!accountCurrent(epoch, session)) return
        val currentPhoto = photo?.takeIf { currentPage(epoch, session) }
        val payload = JSONObject().put("requestId", id).put("session", session.id)
            .put("revision", session.revision).put("ok", currentPhoto != null).put("cancelled", cancelled)
        if (currentPhoto != null) payload.put("mimeType", currentPhoto.mimeType).put("base64", currentPhoto.base64)
        respond("contactPhotoPicked", payload, epoch)
    }

    private fun finishContactPhoto(request: DocumentRequests.Request, photo: ContactPhotoInput.Photo? = null,
                                   cancelled: Boolean = false) {
        runOnUiThread {
            if (!documentRequests.finish(request.code)) return@runOnUiThread
            documentBusy = false
            contactPhotoReply(request.session, request.generation, request.requestId, photo, cancelled)
        }
    }

    private fun readContactPhoto(uri: Uri, request: DocumentRequests.Request) {
        try {
            calendarImportWorker.execute {
                val photo = try {
                    fun checkCurrent() {
                        check(currentPage(request.generation, request.session) &&
                            documentRequests.isActive(request) && !Thread.currentThread().isInterrupted)
                    }
                    checkCurrent()
                    require(uri.scheme == "content" && !uri.authority.isNullOrEmpty())
                    val mime = contentResolver.getType(uri)
                    val input = contentResolver.openInputStream(uri) ?: error("No photo input")
                    ContactPhotoInput.read(input, mime, ::checkCurrent)
                } catch (_: Exception) { null }
                finishContactPhoto(request, photo)
            }
        } catch (_: java.util.concurrent.RejectedExecutionException) { finishContactPhoto(request) }
    }

    private fun calendarExportReply(request: DocumentRequests.Request, ok: Boolean, cancelled: Boolean = false, count: Int = 0) {
        runOnUiThread {
            if (!accountCurrent(request.generation,request.session)) return@runOnUiThread
            respond("exportErgebnis",JSONObject().put("requestId",request.requestId).put("session",request.session.id)
                .put("ok",ok).put("abgebrochen",cancelled).put("anzahl",count),request.generation)
        }
    }
    private fun calendarExportFailed(request: DocumentRequests.Request) {
        runOnUiThread {
            if (!accountCurrent(request.generation,request.session) || !documentRequests.isActive(request)) return@runOnUiThread
            documentRequests.cancel(); exporting=null; documentBusy=false
            calendarExportReply(request,false)
        }
    }
    private fun prepareCalendarExport(selected: CalendarExportRequest, request: DocumentRequests.Request) {
        AndroidStore.io.execute {
            if (!calendarCurrent(request)) return@execute
            try {
                AndroidStore.vault(this).requireSession(request.session)
                val book = AndroidStore.vault(this).read()?.getJSONObject("data") ?: error("No saved book")
                val records = selected.records(book)
                val zone = book.optJSONObject("einstellungen")?.optJSONObject("regional")?.optString("timeZone","system") ?: "system"
                calendarImportWorker.execute {
                    try {
                        val text = ICalendarExport.encode(records,selected.kind,zone) {
                            check(calendarCurrent(request) && documentSession == request.session) { "Calendar export authority changed" }
                        }
                        runOnUiThread {
                            if (!calendarCurrent(request)) return@runOnUiThread
                            if (documentSession != request.session) { calendarExportFailed(request); return@runOnUiThread }
                            exporting=text; calendarExportCount=records.size
                            try { startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                                addCategory(Intent.CATEGORY_OPENABLE); type="text/calendar"; putExtra(Intent.EXTRA_TITLE,selected.fileName)
                            },request.code) } catch (_: Exception) { calendarExportFailed(request) }
                        }
                    } catch (_: Exception) { calendarExportFailed(request) }
                }
            } catch (_: Exception) { calendarExportFailed(request) }
        }
    }

    private fun calendarCurrent(request: DocumentRequests.Request): Boolean =
        accountCurrent(request.generation,request.session) && documentRequests.isActive(request)

    private fun readCalendar(uri: Uri, request: DocumentRequests.Request) {
        // Obtain the saved display zone on book IO, then stream/decode independently of saves.
        AndroidStore.io.execute {
            if (!calendarCurrent(request)) return@execute
            val zone = try {
                AndroidStore.vault(this).requireSession(request.session)
                AndroidStore.vault(this).read()?.getJSONObject("data")?.optJSONObject("einstellungen")
                    ?.optJSONObject("regional")?.optString("timeZone","system") ?: "system"
            } catch (_: Exception) { calendarImportFailure(request); return@execute }
            try { calendarImportWorker.execute calendarRead@{
                try {
                    fun checkCurrent() {
                        if (!calendarCurrent(request) || Thread.currentThread().isInterrupted)
                            throw java.util.concurrent.CancellationException()
                        check(documentSession == request.session) { "Book changed during calendar import; retry the selected file" }
                    }
                    checkCurrent()
                    val bytes = contentResolver.openInputStream(uri)?.use { input ->
                        val output = java.io.ByteArrayOutputStream(); val buffer = ByteArray(8192)
                        while (true) {
                            checkCurrent(); val count = input.read(buffer); if (count < 0) break
                            require(output.size().toLong() + count <= ICalendarImport.maximumBytes)
                            output.write(buffer,0,count)
                        }
                        output.toByteArray()
                    } ?: error("No calendar input stream")
                    checkCurrent()
                    val name = contentResolver.query(uri,arrayOf(android.provider.OpenableColumns.DISPLAY_NAME),null,null,null)?.use { cursor ->
                        if (cursor.moveToFirst()) cursor.getString(0)?.takeIf { it.toByteArray().size <= 4096 } else null
                    } ?: "calendar.ics"
                    val result = ICalendarImport.decode(bytes,displayTimeZone=zone,sourceName=name,checkCancelled=::checkCurrent).document
                    require(result.toString().toByteArray(Charsets.UTF_8).size <= 8 * 1024 * 1024)
                    require(listOf("termine","aufgaben","jahrestage").sumOf { result.getJSONArray(it).length() } <= 5000)
                    val payload = JSONObject().put("requestId",request.requestId).put("pickerToken",request.code)
                        .put("session",request.session.id).put("revision",request.session.revision).put("data",result)
                    // Serialize large DTOs off UI; the UI only hands the completed message to WebView.
                    val envelope = JSONObject().put("callback","calendarImport").put("payload",payload).toString()
                    require(envelope.toByteArray(Charsets.UTF_8).size <= 8 * 1024 * 1024 + 4096)
                    runOnUiThread {
                        if (calendarCurrent(request)) {
                            if (documentSession == request.session) proxy?.postMessage(envelope)
                            else calendarImportFailure(request)
                        }
                    }
                } catch (_: java.util.concurrent.CancellationException) { /* Stale bytes never become an import candidate. */ }
                catch (_: Exception) { calendarImportFailure(request) }
            } } catch (_: java.util.concurrent.RejectedExecutionException) { calendarImportFailure(request) }
        }
    }
    private fun calendarImportFailure(request: DocumentRequests.Request) {
        runOnUiThread {
            if (!calendarCurrent(request)) return@runOnUiThread
            documentRequests.finish(request.code); documentBusy = false
            respond("calendarImport",JSONObject().put("requestId",request.requestId)
                .put("session",request.session.id).put("revision",request.session.revision)
                .put("fehler",getString(R.string.import_failed)),request.generation)
        }
    }

    private fun offerImport(text: String, request: DocumentRequests.Request) {
        val epoch = request.generation
        val session = request.session
        if (!currentPage(epoch,session)) return
        val token = AndroidStore.vault(this).prepareImport(session,text)
        runOnUiThread {
            if (currentPage(epoch,session)) {
                importToken=token
                respond("importCandidate",JSONObject().put("token",token).put("text",text),epoch)
            }
        }
    }
    private var reminderDenied = false
    private var reminderRequest: Pair<Int, DocumentSession>? = null
    private var reminderUiResumed = false

    private fun notifications(session: DocumentSession) = work {
        val epoch = generation
        AndroidStore.vault(this).requireSession(session)
        val state = AndroidStore.vault(this).read() ?: error("No state")
        runOnUiThread {
            if (epoch != generation || session != documentSession || restoreFenced || isDestroyed) return@runOnUiThread
            val enabled = CheckBox(this).apply { text=getString(R.string.notifications); isChecked=state.optBoolean("enabled") }
            val custom = CheckBox(this).apply { text=getString(R.string.custom); isChecked=state.optBoolean("customEnabled") }
            val access = ReminderAccess.read(this, reminderDenied)
            val hint = TextView(this)
            val layout = LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; setPadding(24,12,24,12)
                addView(TextView(context).apply { text=getString(R.string.limits) })
                addView(enabled); addView(hint); addView(custom) }
            val dialog = AlertDialog.Builder(this).setTitle(R.string.notifications)
                .setView(android.widget.ScrollView(this).apply { addView(layout) })
                .setNegativeButton(R.string.cancel,null).setPositiveButton(android.R.string.ok) { _,_ ->
                    if (!currentPage(epoch,session) || !ready || isFinishing) return@setPositiveButton
                    val allow = enabled.isChecked
                    val allowCustom = custom.isChecked
                    work {
                        val vault = AndroidStore.vault(this)
                        vault.requireSession(session)
                        val current = vault.read() ?: error("No state")
                        current.put("enabled",allow).put("customEnabled",allowCustom)
                        vault.write(current)
                        scheduleReminders(this,current)
                        respond("notificationConsent",JSONObject().put("enabled",allow)
                            .put("session",session.id).put("revision",session.revision),epoch)
                        runOnUiThread afterSave@{
                            if (!currentPage(epoch,session) || !ready || isFinishing) return@afterSave
                            val actual = ReminderAccess.read(this, reminderDenied)
                            fun notice(id: Int) = respond("notice",getString(id),epoch)
                            // Never replace a displayed "Allow" with a settings launch or vice versa.
                            if (!allow || actual == ReminderAccess.READY) notice(R.string.saved)
                            else if (!actual.confirmedBy(access, allow, reminderUiResumed) ||
                                reminderRequest != null || pendingSystemAccess != null) {
                                notice(R.string.reminder_permission_settings_hint)
                            } else if (actual == ReminderAccess.ASK && Build.VERSION.SDK_INT >= 33) {
                                reminderRequest = epoch to session
                                try {
                                    requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS),12)
                                } catch (_: RuntimeException) {
                                    reminderRequest = null
                                    reminderDenied = true
                                    notice(R.string.reminder_permission_settings_hint)
                                }
                            } else if (actual != ReminderAccess.ASK && !actual.openSettings(this)) {
                                notice(R.string.reminder_permission_unavailable)
                            }
                        }
                    }
                }.create()
            fun showAction() {
                val offer = enabled.isChecked && access != ReminderAccess.READY
                val ask = access == ReminderAccess.ASK
                hint.visibility = if (offer) android.view.View.VISIBLE else android.view.View.GONE
                if (offer) hint.setText(if (ask) R.string.reminder_permission_question else R.string.reminder_permission_settings_hint)
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setText(when {
                    !offer -> android.R.string.ok
                    ask -> R.string.reminder_permission_allow
                    else -> R.string.reminder_permission_settings
                })
            }
            dialog.setOnShowListener {
                showAction()
                enabled.setOnCheckedChangeListener { _,_ -> showAction() }
            }
            dialog.show()
        }
    }
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode,permissions,grantResults)
        val pending = pendingSystemAccess
        // A restored slot may be cleared, but has no request object and cannot reply.
        val matched = systemPermissionGate.finish(requestCode)
        if (matched && pending != null && requestCode == pending.code) {
            pendingSystemAccess = null
            if (accountCurrent(pending.epoch,pending.session)) readSystemSources(pending.request,pending.epoch,pending.session)
        }
        if (requestCode == 12) {
            val request = reminderRequest
            reminderRequest = null
            // A cancellation can have an empty result. Only the current Android state grants access.
            if (request != null && permissions.singleOrNull() == Manifest.permission.POST_NOTIFICATIONS &&
                grantResults.size == 1) reminderDenied = !notificationPermission(this)
            work {
                AndroidStore.vault(this).read()?.let { scheduleReminders(this,it) }
                if (request != null) runOnUiThread {
                    if (accountCurrent(request.first,request.second)) {
                        val active = ReminderAccess.read(this,reminderDenied) == ReminderAccess.READY
                        respond("notice",getString(if (active) R.string.saved else R.string.reminder_permission_settings_hint),request.first)
                    }
                }
            }
        }
    }
    private fun printDocument(html: String, fromHandbook: Boolean = false) {
        require(html.length <= MAX_BYTES)
        val document = html.toByteArray(Charsets.UTF_8)
        require(document.size <= MAX_BYTES)
        check(!printing)
        val view = WebView(this)
        printing = true
        val printRoot = if (fromHandbook) TabletHandbook.CONTENT else "$ORIGIN/print/"
        val documentUrl = "$printRoot${java.util.UUID.randomUUID()}"
        printViews.add(view)
        var printStarted = false
        val tracePrint = applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE != 0
        val traceId = documentUrl.substringAfterLast('/')
        fun trace(event: String) {
            if (tracePrint) android.util.Log.d("MagnoliePrint",
                "job=$traceId event=$event elapsedNs=${android.os.SystemClock.elapsedRealtimeNanos()}")
        }
        fun release() {
            if (!printViews.remove(view)) return
            try { view.destroy() } finally {
                printing = false
                trace("owner-released")
            }
        }
        fun documentFailed(request: WebResourceRequest) {
            if (request.isForMainFrame && !printStarted && view in printViews) {
                release()
                respond("error", getString(R.string.failed))
            }
        }
        try {
            secureSettings(view); view.settings.javaScriptEnabled=false
            view.webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest): WebResourceResponse =
                    if (r.isForMainFrame && r.method == "GET" && r.url.toString() == documentUrl)
                        WebResourceResponse("text/html", "UTF-8", 200, "OK", mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(document))
                    else (if (fromHandbook) handbook.imageOrAsset(r) else null) ?: blocked()
                override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest) = true
                override fun onReceivedError(v: WebView, r: WebResourceRequest, error: WebResourceError) = documentFailed(r)
                override fun onReceivedHttpError(v: WebView, r: WebResourceRequest, response: WebResourceResponse) = documentFailed(r)
                override fun onRenderProcessGone(v: WebView, detail: RenderProcessGoneDetail): Boolean {
                    if (v !== view) return false
                    if (v in printViews) {
                        trace("renderer-gone")
                        release()
                        respond("error", getString(R.string.failed))
                    }
                    return true
                }
                override fun onPageFinished(v: WebView, url: String) {
                    if (url != documentUrl || printStarted || v !in printViews) return
                    printStarted = true
                    val delegate = try { v.createPrintDocumentAdapter(appName) } catch (_: Exception) {
                        release(); respond("error", getString(R.string.failed)); return
                    }
                    val adapter = object : android.print.PrintDocumentAdapter() {
                        override fun onStart() { if (view in printViews) delegate.onStart() }
                        override fun onLayout(old: android.print.PrintAttributes?, new: android.print.PrintAttributes?,
                            signal: android.os.CancellationSignal?, callback: LayoutResultCallback?, extras: Bundle?) {
                            if (view in printViews) {
                                trace("layout-owned")
                                delegate.onLayout(old,new,signal,callback,extras)
                            } else callback?.onLayoutFailed(getString(R.string.failed))
                        }
                        override fun onWrite(pages: Array<out android.print.PageRange>?, destination: android.os.ParcelFileDescriptor?,
                            signal: android.os.CancellationSignal?, callback: WriteResultCallback?) {
                            if (view in printViews) {
                                trace("write-owned")
                                delegate.onWrite(pages,destination,signal,callback)
                            } else if (callback != null) {
                                trace("write-retired")
                                callback.onWriteFailed(getString(R.string.failed))
                                trace("write-rejected")
                            }
                        }
                        override fun onFinish() {
                            if (view !in printViews) {
                                trace("finish-retired")
                                return
                            }
                            trace("finish-owned")
                            try { delegate.onFinish() } finally { release() }
                        }
                    }
                    try {
                        val attributes = if (fromHandbook) android.print.PrintAttributes.Builder()
                            .setMediaSize(android.print.PrintAttributes.MediaSize.ISO_A4.asLandscape()).build()
                            else null
                        getSystemService(PrintManager::class.java).print(appName, adapter, attributes)
                    } catch (_: Exception) {
                        trace("submission-failed")
                        try { adapter.onFinish() } finally { respond("error",getString(R.string.failed)) }
                    }
                }
            }
            // No bridge, JavaScript, external resources or automatic success message in print documents.
            view.loadUrl(documentUrl)
        } catch (error: Exception) {
            release()
            throw error
        }
    }
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        if (ready) updateBookOrientation(newConfig)
    }

    private fun updateBookOrientation(configuration: Configuration) {
        val portrait = when (configuration.orientation) {
            Configuration.ORIENTATION_PORTRAIT -> "true"
            Configuration.ORIENTATION_LANDSCAPE -> "false"
            else -> "undefined"
        }
        web.evaluateJavascript("window.Tablet.setBookOrientation($portrait)", null)
    }

    override fun onPause() {
        reminderUiResumed = false
        if (ready) web.evaluateJavascript("window.Tablet.flush()",null)
        super.onPause()
    }
    override fun onResume() {
        super.onResume()
        reminderUiResumed = true
        if (ready) work { AndroidStore.vault(this).read()?.let {scheduleReminders(this,it)} }
    }
    @Deprecated("Delegate back to the canonical unsaved-editor guard")
    override fun onBackPressed() {
        if (ready) web.evaluateJavascript("if (!window.Tablet.backFromDrawingFocus()) window.App.vorBeenden()", null)
        else super.onBackPressed()
    }
    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("nextDocumentCode",documentRequests.nextCode)
        outState.putInt("nextSystemAccessCode",systemPermissionGate.nextCode)
        systemPermissionGate.pending?.let {
            outState.putInt("systemAccessPendingCode",it.code);outState.putString("systemAccessPendingKind",it.kind.wire)
        }
        outState.putString("systemAccessProcess",SYSTEM_PERMISSION_PROCESS)
        super.onSaveInstanceState(outState)
    }
    override fun onDestroy() {
        handbook.close()
        clearCalendarRepairUi()
        cancelHolidayFetch(); cancelAccountDiscovery(); cancelSystemSources(); network.shutdownNow(); accountNetwork.shutdownNow(); systemSourceWorker.shutdownNow(); calendarImportWorker.shutdownNow()
        generation++; ready=false; startupReadyAtElapsed=0L; proxy=null; documentSession=null; clearDavTree()
        val closingPrintViews = printViews.toList()
        printViews.clear()
        printing = false
        closingPrintViews.forEach { it.destroy() }; web.destroy(); super.onDestroy()
    }
}
