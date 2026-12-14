package io.gitlab.maik3531.magnolietabletbeta

import java.io.File
import java.io.IOException
import java.util.concurrent.atomic.AtomicInteger

/** Real Android storage, with only the requested checkpoint failure injected. */
internal class NativeContactPhotoCheckpoint(directory: File) : StorageFileOps by AndroidOsStorageFileOps {
    enum class Failure { NONE, WRITE, READBACK }
    private val directory = directory.canonicalFile
    @Volatile var failure = Failure.NONE
    val writes = AtomicInteger()
    val reads = AtomicInteger()
    val writeFailures = AtomicInteger()
    val readFailures = AtomicInteger()
    private val files = linkedSetOf<File>()

    private fun separate(file: File): Boolean = file.parentFile?.canonicalFile == directory &&
        file.name != "tablet-vault.enc" && file.name != "tablet-vault.enc.pending"

    @Synchronized fun reset(mode: Failure = Failure.NONE) {
        failure = mode
        writes.set(0); reads.set(0); writeFailures.set(0); readFailures.set(0)
        files.clear()
    }

    @Synchronized fun checkpoints(): List<File> = files.toList()

    override fun writeAndSync(file: File, bytes: ByteArray, maximumBytes: Int, exclusive: Boolean) {
        if (separate(file)) {
            writes.incrementAndGet()
            if (failure == Failure.WRITE) {
                writeFailures.incrementAndGet()
                throw IOException("INSTRUMENTATION_ONLY_CONTACT_CHECKPOINT_WRITE")
            }
        }
        AndroidOsStorageFileOps.writeAndSync(file, bytes, maximumBytes, exclusive)
        if (separate(file) && file.name.endsWith(".enc")) synchronized(this) { files.add(file) }
    }

    override fun atomicReplace(source: File, destination: File) {
        AndroidOsStorageFileOps.atomicReplace(source, destination)
        if (separate(destination) && destination.name.endsWith(".enc")) synchronized(this) { files.add(destination) }
    }

    override fun read(file: File, maximumBytes: Int): ByteArray? {
        if (separate(file) && synchronized(this) { file in files }) {
            reads.incrementAndGet()
            if (failure == Failure.READBACK) {
                readFailures.incrementAndGet()
                throw IOException("INSTRUMENTATION_ONLY_CONTACT_CHECKPOINT_READBACK")
            }
        }
        return AndroidOsStorageFileOps.read(file, maximumBytes)
    }
}
