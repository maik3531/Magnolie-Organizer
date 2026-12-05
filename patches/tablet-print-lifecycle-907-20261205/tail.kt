}
fun main(){
    var passed=0; var failed=0
    fun test(name:String,block:()->Unit){try{block();println("PASS $name");passed++}catch(e:Throwable){println("FAIL $name: ${e.message}");failed++}}
    fun assert(value:Boolean,message:String){check(value){message}}
    fun gone(v:WebView)=v.webViewClient.onRenderProcessGone(v,RenderProcessGoneDetail())
    fun finished(v:WebView)=v.webViewClient.onPageFinished(v,v.url)
    for(point in listOf("create","settings","load")) test("retry after $point failure"){
        val h=Harness();h.failAt=point; assert(runCatching{h.start()}.isFailure,"failure injection did not fire")
        assert(!h.busy && h.count==0,"printing remained busy or retained view")
        h.failAt="";h.start();assert(h.busy && h.count==1,"retry failed")
    }
    test("renderer loss before print begins"){
        val h=Harness();h.start();val v=h.last!!
        assert(gone(v),"renderer termination not handled")
        assert(v.destroyed && v.destroyCalls==1 && !h.busy && h.count==0 && h.errors==listOf("error"),"renderer cleanup wrong")
        h.start();val next=h.last!!;assert(gone(v) && h.last===next && h.busy && h.count==1 && h.errors.size==1,"stale renderer callback changed new print")
    }
    test("renderer loss after manager receives adapter"){
        val h=Harness();h.start();val v=h.last!!;finished(v);val a=h.manager.adapter!!
        a.onStart();assert(gone(v),"renderer termination not handled")
        val layout=PrintDocumentAdapter.LayoutResultCallback();val write=PrintDocumentAdapter.WriteResultCallback()
        a.onStart();a.onLayout(null,null,null,layout,null);a.onWrite(null,null,null,write);a.onFinish()
        assert(layout.failed && write.failed && v.delegateCalls==1 && v.destroyCalls==1 && !h.busy && h.count==0,"dead renderer delegate invoked or callback not failed")
        h.start();a.onFinish();assert(h.busy && h.count==1,"old finish cleared new print")
    }
    test("adapter creation failure"){
        val h=Harness();h.start();val v=h.last!!;h.failAt="adapter";finished(v)
        assert(!h.busy && h.count==0 && v.destroyed && h.errors==listOf("error"),"failed adapter did not release print")
    }
    test("normal print and repeated finish"){
        val h=Harness();h.start();val v=h.last!!;finished(v);val a=h.manager.adapter!!;a.onStart();a.onLayout(null,null,null,null,null);a.onWrite(null,null,null,null);a.onFinish();a.onFinish()
        assert(v.delegateCalls==4 && v.destroyCalls==1 && !h.busy && h.count==0,"normal/repeated finish wrong")
    }
    test("normal main document only; javascript off"){
        val h=Harness();h.start();val v=h.last!!;val client=v.webViewClient
        assert(!v.settings.javaScriptEnabled,"javascript enabled")
        assert(client.shouldInterceptRequest(v,WebResourceRequest(url=v.url))!!.status==200,"main HTML blocked")
        assert(client.shouldInterceptRequest(v,WebResourceRequest(false,url=v.url))!!.status==403,"subresource escaped")
        assert(client.shouldInterceptRequest(v,WebResourceRequest(method="POST",url=v.url))!!.status==403,"POST escaped")
        assert(client.shouldInterceptRequest(v,WebResourceRequest(url="https://example.invalid"))!!.status==403,"external escaped")
    }
    test("main document failure"){
        val h=Harness();h.start();val v=h.last!!;v.webViewClient.onReceivedError(v,WebResourceRequest(),WebResourceError())
        assert(!h.busy && h.count==0 && v.destroyed && h.errors==listOf("error"),"HTTP failure cleanup wrong")
    }
    test("manager failure"){
        val h=Harness();h.manager.fail=true;h.start();val v=h.last!!;finished(v)
        assert(!h.busy && h.count==0 && v.destroyed && h.errors==listOf("error"),"manager failure cleanup wrong")
    }
    println("RESULT $passed passed / $failed failed");if(failed!=0) kotlin.system.exitProcess(1)
}
