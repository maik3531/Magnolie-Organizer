package io.gitlab.maik3531.magnolienotes

import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.Environment
import java.nio.file.Files
import java.nio.file.LinkOption.NOFOLLOW_LINKS
import java.nio.file.Path
import java.nio.file.StandardOpenOption.CREATE_NEW
import java.nio.file.StandardOpenOption.WRITE
import java.nio.file.attribute.BasicFileAttributes

private const val PACKAGE = "io.gitlab.maik3531.magnolienotes"
private const val OUTPUT = "additional_test_output"
private val validId = Regex("[0-9a-f]{32}")

/** #899: Der Aufrufer muss Isolation und Frische vor Collector.prepare selbst sichern. */
internal class ConnectedOutput private constructor(
    val id: String,
    private val app: Path,
    private val primaryApp: () -> Path
) {
    private val receipt = ConnectedReceipt1258(id)
    private val root = app.resolve(OUTPUT)
    private val identity = inspect()
    private var usable = true

    private fun directoryKey(path: Path): Any {
        check(path.isAbsolute && path == path.normalize() && path == path.toRealPath())
        val attrs = Files.readAttributes(path, BasicFileAttributes::class.java, NOFOLLOW_LINKS)
        check(attrs.isDirectory && !attrs.isSymbolicLink)
        return checkNotNull(attrs.fileKey())
    }

    private fun inspect() = directoryKey(app) to directoryKey(root)

    // Ein Dateisystem kann nach Löschen dieselbe Inode-Nummer wieder vergeben.
    // Nur vor CREATE_NEW vergleichen: Android kann hier die mtime liefern.
    private val created = creationTimes()

    init {
        checkEmpty()
    }

    private fun creationTimes() = listOf(app, root).map {
        Files.readAttributes(it, BasicFileAttributes::class.java, NOFOLLOW_LINKS).creationTime()
    }

    private fun checkEmpty() {
        check(inspect() == identity && primaryApp() == app)
        Files.newDirectoryStream(root).use { check(!it.iterator().hasNext()) }
        check(inspect() == identity && creationTimes() == created)
    }

    // Auch nach einem Fehler weiter die normalen JUnit-Statuscodes melden.
    // Ein fehlgeschlagener Versand oder ungültiger Status sperrt den Beleg dauerhaft.
    fun send(code: Int, data: Bundle, dispatch: (Int, Bundle) -> Unit) {
        val record = usable
        usable = false
        try {
            dispatch(code, data)
            if (record) {
                receipt.status(code, data)
                usable = true
            }
        } catch (_: Exception) {
            // Keine fremden Fehlermeldungen ausgeben.
        }
    }

    // Belegt nur das geplante Finish. Die Zustellung ist separat zu prüfen.
    fun publish(code: Int, data: Bundle): Boolean {
        if (!usable) return false
        usable = false
        return try {
            val bytes = receipt.finish(code, data)
            val file = root.resolve("magnolie-$id.tsv")
            checkEmpty()
            Files.newOutputStream(file, CREATE_NEW, WRITE, NOFOLLOW_LINKS).use {
                check(inspect() == identity)
                it.write(bytes)
            }
            check(inspect() == identity)
            Files.newDirectoryStream(root).use { check(it.single() == file) }
            val attrs = Files.readAttributes(file, BasicFileAttributes::class.java, NOFOLLOW_LINKS)
            attrs.isRegularFile && attrs.size() == bytes.size.toLong()
        } catch (_: Exception) {
            false
        }
    }

    companion object {
        @Suppress("DEPRECATION")
        fun prepare(context: Context, args: Bundle): ConnectedOutput {
            val id = args.get("magnolieConnectedId")
            require(id is String && validId.matches(id))
            require(args.get("printer_probe") != "true" && args.get("expect_upgrade_sentinel") != "true")
            require(args.get("magnolieIsolatedWorker") == "api34-disposable-v1")
            require(args.get("additionalTestOutputDir") == "/sdcard/Android/media/$PACKAGE/$OUTPUT")
            require(Build.VERSION.SDK_INT == 34 && context.packageName == PACKAGE)

            // Nur Vergleichswert für das erste Android-Medienverzeichnis.
            // Das Unterverzeichnis muss der Collector bereits angelegt haben.
            val expected = Environment.getExternalStorageDirectory().toPath()
                .resolve("Android/media/$PACKAGE")
            fun primary(): Path {
                val dir = checkNotNull(context.externalMediaDirs.firstOrNull())
                check(dir.toPath() == expected)
                return dir.toPath()
            }
            return ConnectedOutput(id, primary(), ::primary)
        }
    }
}

/** Einmaliger Beleg für die seriellen Runner-Ereignisse. */
internal class ConnectedReceipt1258(private val id: String) {
    init {
        require(validId.matches(id))
    }

    private val lines = StringBuilder()
    private val seen = mutableSetOf<Pair<String, String>>()
    private var active: Pair<String, String>? = null
    private var open = true

    @Synchronized
    fun status(code: Int, data: Bundle) {
        consume {
            check(data.keySet() == statusKeys)
            val eventId = data.text("magnolieConnectedId")
            val count = data.number("numtests")
            val current = data.number("current")
            val type = data.text("class")
            val method = data.text("test")
            check(eventId == id && count == 9 && current in 1..count)
            check(type.length <= LIMIT && method.length <= LIMIT)
            check('.' in type && type.split('.').all { identifier(it) } && identifier(method))

            val pair = type to method
            if (active == null) {
                check(code == 1 && current == seen.size + 1 && seen.add(pair))
                active = pair
            } else {
                check(code == 0 && current == seen.size && pair == active)
                active = null
            }
            append("status\t$code\t$eventId\t$count\t$current\t$type\t$method\n")
        }
        open = true
    }

    @Synchronized
    fun finish(code: Int, data: Bundle): ByteArray = consume {
        check(active == null && seen.size == 9 && code == -1)
        check(data.keySet() == finishKeys)
        val eventId = data.text("magnolieConnectedId")
        val count = data.number("numtests")
        val declared = data.number("declaredtests")
        val failures = data.number("failures")
        val stream = data.text("stream")
        check(eventId == id && count == 9 && declared == 9 && failures == 0 && stream.isEmpty())
        append("finish\t$code\t$eventId\t$count\t$declared\t$failures\t$stream\n")
        lines.toString().toByteArray(Charsets.US_ASCII)
    }

    private inline fun <T> consume(block: () -> T): T {
        check(open)
        open = false
        return try {
            block()
        } catch (_: Exception) {
            throw IllegalStateException("Ungültiges Runner-Ereignis")
        }
    }

    private fun append(line: String) {
        check(lines.length + line.length <= LIMIT)
        lines.append(line)
    }

    @Suppress("DEPRECATION")
    private fun Bundle.text(key: String) = get(key) as? String ?: error("String erwartet")

    @Suppress("DEPRECATION")
    private fun Bundle.number(key: String) = get(key) as? Int ?: error("Int erwartet")

    private companion object {
        const val LIMIT = 8192
        val statusKeys = setOf("magnolieConnectedId", "numtests", "current", "class", "test")
        val finishKeys = setOf("magnolieConnectedId", "numtests", "declaredtests", "failures", "stream")
        val name = Regex("[A-Za-z_$][A-Za-z0-9_$]*")
        val reserved = """
            abstract assert boolean break byte case catch char class const continue
            default do double else enum extends final finally float for goto if
            implements import instanceof int interface long native new package private
            protected public return short static strictfp super switch synchronized
            this throw throws transient try void volatile while _ true false null
        """.trim().split(Regex("\\s+")).toSet()

        fun identifier(value: String) = name.matches(value) && value !in reserved
    }
}
