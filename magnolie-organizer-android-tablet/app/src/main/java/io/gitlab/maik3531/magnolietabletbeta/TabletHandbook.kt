package io.gitlab.maik3531.magnolietabletbeta

import android.annotation.SuppressLint
import android.app.Activity
import android.app.Dialog
import android.content.Intent
import android.net.Uri
import android.net.http.SslError
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.RenderProcessGoneDetail
import android.webkit.SslErrorHandler
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.Toast
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewCompat
import java.io.ByteArrayInputStream

/** Separate local origin and print-only message listener: no access to the organizer session. */
internal class TabletHandbook(
    private val activity: Activity,
    private val configure: (WebView) -> Unit,
    private val print: (String) -> Unit,
) {
    companion object {
        private const val HOST = "magnolie-handbuch.invalid"
        private const val ORIGIN = "https://$HOST"
        const val CONTENT = "$ORIGIN/assets/manual/"
        private val ASSET_NAME = Regex("[A-Za-z0-9._/-]+")
        private val LANGUAGE = Regex("[A-Za-z]{2,3}([_-][A-Za-z]{2,4})?")
    }

    private val assets by lazy {
        WebViewAssetLoader.Builder().setDomain(HOST)
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(activity)).build()
    }
    private var dialog: Dialog? = null

    private fun isLocal(uri: Uri): Boolean =
        uri.scheme == "https" && uri.encodedAuthority == HOST

    fun imageOrAsset(request: WebResourceRequest): WebResourceResponse? {
        val uri = request.url
        if (request.isForMainFrame || request.method != "GET" || !isLocal(uri) ||
            uri.encodedQuery != null || uri.fragment != null) return null
        val path = uri.encodedPath ?: return null
        if (!path.startsWith("/assets/manual/")) return null
        val name = path.removePrefix("/assets/manual/")
        if (!ASSET_NAME.matches(name) || name.split('/').any { it.isEmpty() || it == "." || it == ".." } ||
            name.endsWith(".mga") || name.endsWith(".html")) return null
        val protectedImage = when (name) {
            "kaffee-qr.png" -> "kaffee-qr.mga" to "image/png"
            "maik-walter.jpg" -> "maik-walter.mga" to "image/jpeg"
            else -> return assets.shouldInterceptRequest(uri)
        }
        return runCatching {
            val container = activity.assets.open("manual/${protectedImage.first}").use { it.readBytes() }
            val data = if (protectedImage.second == "image/png") ProtectedCoffeeQr.decode(container)
                else ProtectedCoffeeQr.decodePortrait(container)
            WebResourceResponse(protectedImage.second, null, 200, "OK",
                mapOf("Cache-Control" to "no-store", "X-Content-Type-Options" to "nosniff"),
                ByteArrayInputStream(data))
        }.getOrNull()
    }

    @SuppressLint("SetJavaScriptEnabled")
    fun show(language: String) {
        if (dialog != null) return
        val url = Uri.parse("${CONTENT}index.html").buildUpon()
            .appendQueryParameter("language", language.takeIf(LANGUAGE::matches) ?: "en").build()
        val window = Dialog(activity, android.R.style.Theme_Material_Light_NoActionBar)
        val reader = WebView(activity)
        val content = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            addView(Button(activity).apply {
                setText(R.string.close)
                setOnClickListener { window.dismiss() }
            }, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            addView(reader, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        }
        dialog = window
        window.setOnDismissListener {
            if (dialog === window) dialog = null
            content.removeView(reader)
            reader.destroy()
        }
        try {
            configure(reader)
            reader.settings.javaScriptEnabled = true
            reader.webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
                    if (request.isForMainFrame && request.method == "GET" && request.url == url) {
                        assets.shouldInterceptRequest(request.url) ?: blocked()
                    } else imageOrAsset(request) ?: blocked()

                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (!request.isForMainFrame) return true
                    if (request.url == url && request.method == "GET") return false
                    if (request.hasGesture() && request.method == "GET" && !isLocal(request.url) &&
                        request.url.scheme in setOf("https", "http", "mailto")) {
                        runCatching {
                            activity.startActivity(Intent(Intent.ACTION_VIEW, request.url)
                                .addCategory(Intent.CATEGORY_BROWSABLE))
                        }.onFailure { notifyFailure() }
                    }
                    return true
                }

                override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) =
                    handler.cancel()

                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    window.dismiss()
                    notifyFailure()
                    return true
                }
            }
            WebViewCompat.addWebMessageListener(reader, "HandbookPrint", setOf(ORIGIN)) { _, message, origin, mainFrame, _ ->
                if (mainFrame && isLocal(origin) && reader.url == url.toString() && dialog === window) {
                    runCatching { print(requireNotNull(message.data)) }.onFailure { notifyFailure() }
                }
            }
            window.setContentView(content)
            window.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
            window.show()
            window.window?.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            reader.loadUrl(url.toString())
        } catch (error: Exception) {
            if (window.isShowing) window.dismiss()
            else {
                window.setOnDismissListener(null)
                dialog = null
                content.removeView(reader)
                reader.destroy()
            }
            throw error
        }
    }

    fun close() { dialog?.dismiss() }

    private fun notifyFailure() =
        Toast.makeText(activity, R.string.failed, Toast.LENGTH_SHORT).show()

    private fun blocked() = WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden",
        emptyMap(), ByteArrayInputStream(byteArrayOf()))
}
