package io.gitlab.maik3531.magnolienotes.telefon

import android.content.Context
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.system.Os
import android.system.OsConstants
import kotlinx.serialization.json.*
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.UUID

/** Only a freshly selected, empty, local regular SAF document. No persisted
 * URI permission, truncation, automatic rename, deletion or path from a peer. */
internal class SingleFileDocument(private val app: Context, private val uri: Uri) : SingleFileTarget {
    private val writer: ParcelFileDescriptor
    private val original: android.system.StructStat
    private var offset = 0L
    private var verified = false

    init {
        require(uri.scheme == "content" && DocumentsContract.isDocumentUri(app, uri))
        val provider = requireNotNull(app.packageManager.resolveContentProvider(requireNotNull(uri.authority), 0))
        check(provider.applicationInfo.uid != app.applicationInfo.uid)
        val fd = requireNotNull(app.contentResolver.openFileDescriptor(uri, "rw"))
        try {
            original = Os.fstat(fd.fileDescriptor)
            check(OsConstants.S_ISREG(original.st_mode) && original.st_size == 0L && original.st_nlink == 1L)
            writer = fd
        } catch (e: Exception) { fd.close(); throw e }
    }

    override fun append(bytes: ByteArray, current: () -> Unit) {
        var index = 0
        while (index < bytes.size) {
            current()
            check(Os.fstat(writer.fileDescriptor).st_size == offset)
            val n = Os.pwrite(writer.fileDescriptor, bytes, index, bytes.size - index, offset)
            check(n > 0)
            index += n
            offset += n
        }
    }

    override fun finish(file: DeviceManifestFile, current: () -> Unit) {
        current()
        check(offset == file.size)
        Os.fsync(writer.fileDescriptor)
        writer.close()
        current()
        requireNotNull(app.contentResolver.openFileDescriptor(uri, "r")).use { reader ->
            fun same() {
                current()
                val status = Os.fstat(reader.fileDescriptor)
                check(status.st_dev == original.st_dev && status.st_ino == original.st_ino &&
                    status.st_size == file.size && status.st_nlink == 1L)
            }
            same()
            val hash = MessageDigest.getInstance("SHA-256")
            val buffer = ByteArray(DeviceFileManifest.CHUNK_BYTES)
            try {
                var read = 0L
                while (read < file.size) {
                    current()
                    val n = Os.pread(reader.fileDescriptor, buffer, 0, buffer.size, read)
                    check(n > 0)
                    hash.update(buffer, 0, n)
                    read += n
                }
                check(read == file.size && NativeHex.lower(hash.digest()) == file.sha256)
                same()
            } finally { buffer.fill(0) }
        }
        verified = true
    }

    override fun record(receipt: JsonObject, current: () -> Unit): String {
        check(verified)
        current()
        val protection = DeviceTransferProtection.fromExistingAndroidPhoneKey()
        val proof = buildJsonObject {
            put("receipt", receipt)
            put("document", fileHash(uri.toString().toByteArray()))
            put("device", original.st_dev)
            put("inode", original.st_ino)
        }
        val bytes = TelefonKanonisch.bytes(proof)
        val directory = File(app.noBackupFilesDir, "single-file-receipts")
        check(directory.mkdir() || directory.isDirectory)
        check(requireNotNull(directory.list()).size < 4096)
        val name = UUID.randomUUID().toString()
        val domain = "single-file-receipt/v1/$name"
        val sealedBytes = protection.seal(bytes, domain)
        current()
        val target = File(directory, name)
        check(target.createNewFile())
        FileOutputStream(target).use { it.write(sealedBytes); it.fd.sync() }
        val parent = Os.open(directory.path, OsConstants.O_RDONLY or OsConstants.O_NOFOLLOW, 0)
        try {
            check(OsConstants.S_ISDIR(Os.fstat(parent).st_mode))
            Os.fsync(parent)
        } finally { Os.close(parent) }
        current()
        val stored = target.readBytes()
        check(sealedBytes.contentEquals(stored) && protection.open(stored, domain).contentEquals(bytes))
        current()
        return fileHash(stored)
    }

    override fun close() = writer.close()
}
