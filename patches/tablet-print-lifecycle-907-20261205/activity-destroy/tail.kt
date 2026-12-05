}
fun main(){
    var passed=0; var failed=0
    fun test(name:String,block:()->Unit){try{block();println("PASS $name");passed++}catch(e:Throwable){println("FAIL $name: ${e.message}");failed++}}
    fun finished(v:WebView)=v.webViewClient.onPageFinished(v,v.url)
    fun gone(v:WebView)=v.webViewClient.onRenderProcessGone(v,RenderProcessGoneDetail())
    test("destroy while document loading detaches ownership"){
        val h=Harness();h.start();val v=h.last!!;h.onDestroy()
        check(v.destroyCalls==1 && h.count==0 && !h.busy){"destroyed view still registered / busy"}
    }
    test("late page finished does not create adapter or report error"){
        val h=Harness();h.start();val v=h.last!!;h.onDestroy();finished(v)
        check(v.adapterCreations==0 && h.manager.adapter==null && v.destroyCalls==1 && h.errors.isEmpty()){ "late page callback touched destroyed view: creations=${v.adapterCreations} destroys=${v.destroyCalls} errors=${h.errors}" }
    }
    test("late renderer callback is handled without second destroy or response"){
        val h=Harness();h.start();val v=h.last!!;h.onDestroy();check(gone(v))
        check(v.destroyCalls==1 && h.errors.isEmpty()){ "late renderer callback touched destroyed view: destroys=${v.destroyCalls} errors=${h.errors}" }
    }
    test("late load error does not destroy twice or respond"){
        val h=Harness();h.start();val v=h.last!!;h.onDestroy();v.webViewClient.onReceivedError(v,WebResourceRequest(),WebResourceError())
        check(v.destroyCalls==1 && h.errors.isEmpty()){ "late load error touched destroyed view: destroys=${v.destroyCalls} errors=${h.errors}" }
    }
    test("late adapter start/layout/write/finish after destroy"){
        val h=Harness();h.start();val v=h.last!!;finished(v);val a=h.manager.adapter!!;a.onStart();h.onDestroy()
        val l=PrintDocumentAdapter.LayoutResultCallback();val w=PrintDocumentAdapter.WriteResultCallback()
        val results=listOf(runCatching{a.onStart()},runCatching{a.onLayout(null,null,null,l,null)},runCatching{a.onWrite(null,null,null,w)},runCatching{a.onFinish()})
        check(results.all{it.isSuccess} && l.failed && w.failed && v.delegateCalls==1 && v.destroyCalls==1 && h.count==0 && h.errors.isEmpty()){ "late adapter results=${results.map{it.isSuccess}} layoutFailed=${l.failed} writeFailed=${w.failed} delegateCalls=${v.delegateCalls} destroys=${v.destroyCalls}" }
    }
    test("ordinary completed print before destroy"){
        val h=Harness();h.start();val v=h.last!!;finished(v);val a=h.manager.adapter!!;a.onStart();a.onLayout(null,null,null,null,null);a.onWrite(null,null,null,null);a.onFinish();h.onDestroy()
        check(v.delegateCalls==4 && v.destroyCalls==1 && !h.busy && h.count==0 && h.errors.isEmpty())
    }
    test("ordinary activity teardown without print retains other cleanup"){
        val h=Harness();h.onDestroy()
        check(h.web.destroyCalls==1 && h.superDestroyed && h.cancels==3 && h.generation==1 && !h.ready && h.startupReadyAtElapsed==0L && h.proxy==null && h.documentSession==null && h.documentRequests.cancelled && listOf(h.network,h.accountNetwork,h.systemSourceWorker,h.calendarImportWorker).all{it.stopped} && !h.busy && h.count==0)
    }
    println("RESULT $passed passed / $failed failed");if(failed!=0) kotlin.system.exitProcess(1)
}
