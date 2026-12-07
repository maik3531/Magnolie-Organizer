package android.content
import android.net.nsd.NsdManager
class Context(private val nsd: NsdManager) {
    val applicationContext get() = this
    fun <T> getSystemService(cls: Class<T>): T? = cls.cast(nsd)
    companion object { const val MODE_PRIVATE = 0 }
    fun getSharedPreferences(name: String, mode: Int) = Prefs()
}
class Prefs {
    fun getBoolean(key: String, default: Boolean) = default
    fun edit() = Editor()
}
class Editor {
    fun putBoolean(key: String, value: Boolean) = this
    fun commit() = true
}
