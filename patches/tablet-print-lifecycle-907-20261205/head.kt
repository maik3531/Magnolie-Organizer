import android.print.*
import java.io.ByteArrayInputStream
class R { object string { const val failed=1 } }
class WebResourceRequest(val isForMainFrame: Boolean=true, val method:String="GET", val url:String="")
class WebResourceError
class RenderProcessGoneDetail
class WebResourceResponse(val mime:String, val charset:String, val status:Int, val reason:String, val headers:Map<String,String>, val stream:ByteArrayInputStream)
open class WebViewClient {
    open fun shouldInterceptRequest(v:WebView,r:WebResourceRequest):WebResourceResponse?=null
    open fun shouldOverrideUrlLoading(v:WebView,r:WebResourceRequest)=false
    open fun onReceivedError(v:WebView,r:WebResourceRequest,error:WebResourceError){}
    open fun onReceivedHttpError(v:WebView,r:WebResourceRequest,response:WebResourceResponse){}
    open fun onPageFinished(v:WebView,url:String){}
    // Android API's documented default unhandled result; not an actual Android runtime.
    open fun onRenderProcessGone(v:WebView,detail:RenderProcessGoneDetail)=false
}
class WebView(val owner:Harness) {
    class Settings { var javaScriptEnabled=true }
    val settings=Settings(); var webViewClient=WebViewClient(); var url=""; var destroyed=false
    var delegateCalls=0; var destroyCalls=0
    init { if(owner.failAt=="create") error("create WebView"); owner.last=this }
    fun loadUrl(url:String) { if(owner.failAt=="load") error("load URL"); this.url=url }
    fun destroy() { destroyCalls++; destroyed=true }
    fun createPrintDocumentAdapter(name:String):PrintDocumentAdapter {
        if(owner.failAt=="adapter") error("adapter creation")
        fun called(){ check(!destroyed){"delegate used after destroy"}; delegateCalls++ }
        return object:PrintDocumentAdapter(){
            override fun onStart()=called()
            override fun onLayout(old:PrintAttributes?,new:PrintAttributes?,signal:android.os.CancellationSignal?,callback:LayoutResultCallback?,extras:Bundle?)=called()
            override fun onWrite(pages:Array<out PageRange>?,destination:android.os.ParcelFileDescriptor?,signal:android.os.CancellationSignal?,callback:WriteResultCallback?)=called()
            override fun onFinish()=called()
        }
    }
}
class Harness {
    var failAt=""; var last:WebView?=null; val manager=PrintManager(); val errors=mutableListOf<String>()
    private var printing=false; private val printViews=mutableListOf<WebView>()
    val busy get()=printing; val count get()=printViews.size
    private val MAX_BYTES=1000000; private val ORIGIN="https://appassets.androidplatform.net"; private val appName="Magnolie"
    private fun secureSettings(view:WebView){ if(failAt=="settings") error("settings") }
    private fun respond(callback:String,payload:Any){errors.add(callback)}
    private fun getString(id:Int)="failed"
    private fun blocked()=WebResourceResponse("text/plain","UTF-8",403,"Forbidden",emptyMap(),ByteArrayInputStream(byteArrayOf()))
    private fun <T> getSystemService(type:Class<T>):T=type.cast(manager)
    fun start(){ printDocument("<p>test</p>") }
