package android.print
import android.os.*
class PrintAttributes
class PageRange
open class PrintDocumentAdapter {
    open class LayoutResultCallback { var failed = false; fun onLayoutFailed(msg: CharSequence?) { failed = true } }
    open class WriteResultCallback { var failed = false; fun onWriteFailed(msg: CharSequence?) { failed = true } }
    open fun onStart() {}
    open fun onLayout(old: PrintAttributes?, new: PrintAttributes?, signal: CancellationSignal?, callback: LayoutResultCallback?, extras: Bundle?) {}
    open fun onWrite(pages: Array<out PageRange>?, destination: ParcelFileDescriptor?, signal: CancellationSignal?, callback: WriteResultCallback?) {}
    open fun onFinish() {}
}
class Bundle
class PrintManager { var adapter: PrintDocumentAdapter? = null; var fail = false; fun print(name: String, adapter: PrintDocumentAdapter, attributes: PrintAttributes?) { if(fail) error("print manager"); this.adapter=adapter } }
