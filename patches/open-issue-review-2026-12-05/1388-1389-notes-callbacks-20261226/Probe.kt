// Controlled JVM host, no Compose/Android or actual data persistence.
// Copied OK/back handler bodies, completion methods and Save callback from source;
// synthetic Context, permission, storage and editor dispatch. Object names split for two refs.
class Preferences {
    var done = false
    var commitAllowed = true
    fun getBoolean(key: String, fallback: Boolean): Boolean {
        check(key == "onboarding_completed_v1"); check(!fallback); return done
    }
    fun edit() = Editor(this)
    class Editor(val p: Preferences) {
        private var value = false
        fun putBoolean(key: String, v: Boolean): Editor { check(key == "onboarding_completed_v1"); value = v; return this }
        fun commit(): Boolean { if (!p.commitAllowed) return false; p.done = value; return true }
    }
}
class Context(val prefs: Preferences, val notificationsGranted: Boolean = false) {
    companion object { const val MODE_PRIVATE = 0 }
    fun getSharedPreferences(name: String, mode: Int): Preferences { check(name == "magnolie_ui_settings" && mode == MODE_PRIVATE); return prefs }
}
object Manifest { object permission { const val POST_NOTIFICATIONS = "post" } }
object Build { object VERSION { var SDK_INT = 33 }; object VERSION_CODES { const val TIRAMISU = 33 } }
object PackageManager { const val PERMISSION_GRANTED = 0 }
object ContextCompat { fun checkSelfPermission(c: Context, p: String): Int { check(p == Manifest.permission.POST_NOTIFICATIONS); return if (c.notificationsGranted) 0 else -1 } }
object Ersteinrichtung21 {
    private const val ABLAGE = "magnolie_ui_settings"
    private const val ABGESCHLOSSEN = "onboarding_completed_v1"
    val schritte = listOf("Notes", "Tasks", "Import", "Connections", "Recovery") // labels only; source has five entries
    fun abgeschlossen(context: Context): Boolean =
        context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE).getBoolean(ABGESCHLOSSEN, false)
    fun abschliessen(context: Context): Boolean =
        context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE).edit()
            .putBoolean(ABGESCHLOSSEN, true).commit()
}
object Ersteinrichtung22 {
    private const val ABLAGE = "magnolie_ui_settings"
    private const val ABGESCHLOSSEN = "onboarding_completed_v1"
    val schritte = listOf("Notes", "Tasks", "Import", "Connections", "Recovery")
    fun abgeschlossen(context: Context): Boolean =
        context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE).getBoolean(ABGESCHLOSSEN, false)
    fun abschliessen(context: Context): Boolean =
        context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE).edit()
            .putBoolean(ABGESCHLOSSEN, true).commit()
    internal fun abschliessenMitBenachrichtigungsfrage(context: Context, anfragen: () -> Unit): Boolean {
        if (abgeschlossen(context)) return true
        if (!abschliessen(context)) return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            anfragen()
        }
        return true
    }
}
fun Context.Startblatt21(initial: Int?, action: String): Int = run Startblatt@{
    val Ersteinrichtung = Ersteinrichtung21
    var einrichtungsschritt = initial ?: if (Ersteinrichtung.abgeschlossen(this@Startblatt21)) -1 else 0
    // original label this@Startblatt bound to the receiver in the actual callback
    if (action == "ok" && einrichtungsschritt >= 0) {
        if (einrichtungsschritt < Ersteinrichtung.schritte.lastIndex) einrichtungsschritt++
        else if (Ersteinrichtung.abschliessen(this@Startblatt21)) einrichtungsschritt = -1
    }
    if (action == "back" && einrichtungsschritt > 0) einrichtungsschritt--
    einrichtungsschritt
}
class Launcher { var requests=0; fun launch(p: String) { check(p == Manifest.permission.POST_NOTIFICATIONS); requests++ } }
fun Context.Startblatt22(initial: Int?, action: String, benachrichtigungsFreigabe: Launcher): Int {
    val Ersteinrichtung = Ersteinrichtung22
    var einrichtungsschritt = initial ?: if (Ersteinrichtung.abgeschlossen(this)) -1 else 0
    if (action == "ok" && einrichtungsschritt >= 0) {
        if (einrichtungsschritt < Ersteinrichtung.schritte.lastIndex) einrichtungsschritt++
        else if (Ersteinrichtung.abschliessenMitBenachrichtigungsfrage(this@Startblatt22) {
            benachrichtigungsFreigabe.launch(Manifest.permission.POST_NOTIFICATIONS)
        }) einrichtungsschritt = -1
    }
    if (action == "back" && einrichtungsschritt > 0) einrichtungsschritt--
    return einrichtungsschritt
}
data class Notiz(val id: String, val titel: String)
data class Entwurf(val notiz: Notiz?)
class State(var value: Entwurf)
class Ablage(note: Notiz?, val events: MutableList<String>, val fail: Boolean = false) {
    val entwurf = State(Entwurf(note))
    var saved: Notiz? = null
    fun sichereNotiz(n: Notiz): Notiz { events.add("commit"); if (fail) error("synthetic failure"); saved = n; return n }
    fun beendeEntwurf(e: Entwurf) { check(entwurf.value == e); events.add("clear"); entwurf.value = Entwurf(null) }
}
class Werk(val events: MutableList<String>) {
    fun notizFortschreiben(n: Notiz, sofortSenden: Boolean) { check(n.id.isNotEmpty() && !sofortSenden); events.add("sync") }
}
fun noteCallback(notiz: Notiz, speichert: Boolean, editorSpeichert: Boolean, ablage: Ablage, werk: Werk) {
    fun editorAktion(aktion: () -> Unit) { if (!editorSpeichert) aktion() } // synchronous dispatcher double
    val beiSichern: (Notiz) -> Unit = { geaendert ->
        val erwartet = ablage.entwurf.value
        editorAktion {
            val gesichert = ablage.sichereNotiz(erwartet.notiz?.takeIf { it.id == geaendert.id } ?: geaendert)
            werk.notizFortschreiben(gesichert, sofortSenden = false)
            ablage.beendeEntwurf(erwartet)
        }
    }
    fun sichern() { if (!speichert) beiSichern(notiz) }
    sichern()
}
fun main() {
    var groups = 0
    fun group(label: String, test: () -> Unit) { test(); println("PASS $label"); groups++ }
    for (version in listOf(21,22)) {
        fun testContext(granted: Boolean = false) = Context(Preferences(), granted)
        val launch = Launcher()
        fun step(c: Context, s: Int?, action: String): Int = if (version == 21) c.Startblatt21(s, action) else c.Startblatt22(s, action, launch)
        group("$version advance unpaired 1-5 and finish") {
            val c = testContext(); var s = step(c,null,"none"); check(s==0)
            for (i in 1..4) { s=step(c,s,"ok"); check(s==i); check(!c.prefs.done) }
            check(step(c,s,"ok")==-1); check(c.prefs.done); check(step(c,null,"none")==-1)
        }
        group("$version back and repeat Connections") {
            val c=testContext(); var s=step(c,3,"back"); check(s==2); s=step(c,s,"ok"); check(s==3); check(step(c,s,"ok")==4)
        }
        group("$version partial restart resets; completed restart does not") {
            val c=testContext(); check(step(c,2,"ok")==3); check(step(c,null,"none")==0)
            check(step(c,4,"ok")==-1); check(step(c,null,"none")==-1)
        }
        group("$version failed completion commit retries only at final step") {
            val c=testContext(); c.prefs.commitAllowed=false; check(step(c,3,"ok")==4); check(step(c,4,"ok")==4); check(!c.prefs.done)
            c.prefs.commitAllowed=true; check(step(c,4,"ok")==-1); check(c.prefs.done)
        }
    }
    group("22 API33 permission request once, not required for completion") {
        Build.VERSION.SDK_INT=33; val l=Launcher(); val c=Context(Preferences()); check(c.Startblatt22(4,"ok",l)==-1); check(l.requests==1)
        check(c.Startblatt22(null,"none",l)==-1); check(l.requests==1)
    }
    group("22 granted permission or API32 does not prompt") {
        val l=Launcher(); check(Context(Preferences(),true).Startblatt22(4,"ok",l)==-1)
        Build.VERSION.SDK_INT=32; check(Context(Preferences()).Startblatt22(4,"ok",l)==-1); check(l.requests==0)
    }
    val stale=Notiz("a","old"); val current=Notiz("a","Einkaufsliste")
    group("Save callback commits latest matching draft, then sync and clear") {
        val e=mutableListOf<String>(); val a=Ablage(current,e); noteCallback(stale,false,false,a,Werk(e)); check(a.saved==current); check(e==listOf("commit","sync","clear")); check(a.entwurf.value.notiz==null)
    }
    group("Save callback fallback uses passed note for nonmatching draft") {
        val e=mutableListOf<String>(); val a=Ablage(Notiz("b","other"),e); noteCallback(stale,false,false,a,Werk(e)); check(a.saved==stale); check(e==listOf("commit","sync","clear"))
    }
    group("busy editor or dispatcher does not invoke commit") {
        for ((busy,dispatch) in listOf(true to false,false to true)) { val e=mutableListOf<String>(); val a=Ablage(current,e); noteCallback(stale,busy,dispatch,a,Werk(e)); check(e.isEmpty()); check(a.entwurf.value.notiz==current) }
    }
    group("commit exception does not invoke sync or clear") {
        val e=mutableListOf<String>(); val a=Ablage(current,e,true); check(runCatching { noteCallback(stale,false,false,a,Werk(e)) }.isFailure); check(e==listOf("commit")); check(a.entwurf.value.notiz==current)
    }
    println("$groups groups passed; JVM doubles only")
}
