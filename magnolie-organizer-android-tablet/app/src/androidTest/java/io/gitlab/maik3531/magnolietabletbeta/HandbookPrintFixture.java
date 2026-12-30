package io.gitlab.maik3531.magnolietabletbeta;

import android.graphics.pdf.PdfRenderer;
import android.os.Build;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import android.system.StructPollfd;
import android.system.Os;
import android.system.OsConstants;
import java.io.File;
import java.io.FileDescriptor;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.security.MessageDigest;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** One seekable, memory-only SAF destination, used only by the API 35 handbook test. */
final class HandbookPrintFixture {
    static final String NAME = "tablet-handbook-proof.pdf";
    private static ParcelFileDescriptor document;
    private static final long LIMIT = 64L * 1024 * 1024;
    private static Transfer transfer;

    // Private ordered-broadcast result codes. Never transport exception details.
    enum Fault {
        ABSENT(11), EMPTY(12), SIZE(13), NO_PAGES(14), FORMAT(15), NO_TEXT(16),
        CHANGED(17), RENDERER(18), READBACK(19), CONTROL(20),
        NO_STREAM(21), PIPE(22), DUPLICATE(23), DEADLINE(24), RECEIVE(25),
        INCOMPLETE(26), MISMATCH(27),
        RENDER_FD(28), PAGE_COUNT(29), PAGE_OPEN(30), PAGE_SIZE(31),
        PAGE_TEXT(32), PAGE_CLOSE(33), RENDER_CLOSE(34);
        final int code;
        Fault(int code) { this.code = code; }
    }

    static final class Rejected extends Exception {
        final Fault fault;
        Rejected(Fault fault) { this.fault = fault; }
    }

    static synchronized boolean exists() { return document != null; }

    static synchronized long size() { return document == null ? 0 : document.getStatSize(); }

    static synchronized void create() throws FileNotFoundException {
        if (Build.VERSION.SDK_INT < 35 || document != null)
            throw new FileNotFoundException("Handbook proof destination unavailable");
        try {
            FileDescriptor memory = Os.memfd_create("tablet-handbook-proof", OsConstants.MFD_CLOEXEC);
            try { document = ParcelFileDescriptor.dup(memory); }
            finally { Os.close(memory); }
        } catch (Exception failure) {
            throw new FileNotFoundException("Handbook memory destination creation failed");
        }
    }

    static synchronized ParcelFileDescriptor open(String mode) throws FileNotFoundException {
        if (document == null) throw new FileNotFoundException("Handbook proof destination does not exist");
        if ("r".equals(mode)) return reader(document);
        if (transfer != null) {
            transfer.abort(Fault.DUPLICATE);
            throw new FileNotFoundException("Handbook writer already claimed");
        }
        Transfer job = transfer = new Transfer();
        ParcelFileDescriptor[] ends = null;
        ParcelFileDescriptor sink = null;
        try {
            if (!"w".equals(mode) && !"wt".equals(mode)) throw new IOException();
            ends = ParcelFileDescriptor.createReliablePipe();
            sink = ParcelFileDescriptor.dup(document.getFileDescriptor());
            final ParcelFileDescriptor input = ends[0], output = sink;
            new Thread(() -> job.receive(input, output), "handbook-pdf-stream").start();
            return ends[1];
        } catch (IOException | RuntimeException failure) {
            job.abort(Fault.PIPE);
            closeLocal(sink);
            if (ends != null) { closeLocal(ends[0]); closeLocal(ends[1]); }
            throw new FileNotFoundException("Handbook stream unavailable");
        }
    }

    private static void closeLocal(ParcelFileDescriptor fd) {
        if (fd != null) try { fd.close(); } catch (IOException ignored) { }
    }

    private static ParcelFileDescriptor reader(ParcelFileDescriptor source) throws FileNotFoundException {
        return ParcelFileDescriptor.open(new File("/proc/self/fd/" + source.getFd()),
            ParcelFileDescriptor.MODE_READ_ONLY);
    }

    private static final class Transfer {
        final long until = SystemClock.elapsedRealtime() + 5000L;
        final CountDownLatch done = new CountDownLatch(1);
        volatile Fault aborted;
        boolean inspected;
        Fault failure = Fault.RECEIVE;
        long bytes;
        byte[] digest;

        void abort(Fault reason) {
            aborted = reason;
            done.countDown();
        }

        void receive(ParcelFileDescriptor input, ParcelFileDescriptor sink) {
            byte[] buffer = new byte[8192];
            try (ParcelFileDescriptor local = sink) {
                MessageDigest hash = MessageDigest.getInstance("SHA-256");
                StructPollfd poll = new StructPollfd();
                poll.fd = input.getFileDescriptor();
                poll.events = (short) OsConstants.POLLIN;
                StructPollfd[] watch = { poll };
                long tail = 0;
                boolean eofMarker = false;
                while (aborted == null) {
                    long left = until - SystemClock.elapsedRealtime();
                    if (left <= 0) { failure = Fault.DEADLINE; return; }
                    if (Os.poll(watch, (int) Math.min(100L, left)) == 0) continue;
                    if (SystemClock.elapsedRealtime() >= until) { failure = Fault.DEADLINE; return; }
                    if ((poll.revents & (OsConstants.POLLERR | OsConstants.POLLNVAL)) != 0) return;
                    if ((poll.revents & (OsConstants.POLLIN | OsConstants.POLLHUP)) == 0) return;
                    // HUP may still have buffered bytes. Only a zero read ends the stream.
                    int n = Os.read(poll.fd, buffer, 0, buffer.length);
                    if (n == 0) {
                        input.checkError();
                        if (bytes == 0) { failure = Fault.EMPTY; return; }
                        if (!eofMarker) { failure = Fault.INCOMPLETE; return; }
                        digest = hash.digest();
                        failure = null;
                        return;
                    }
                    if (n > LIMIT - bytes) { failure = Fault.SIZE; return; }
                    hash.update(buffer, 0, n);
                    for (int i = 0; i < n; i++) {
                        int b = buffer[i] & 255;
                        tail = ((tail << 8) | b) & 0xffffffffffL;
                        if (b != 0 && b != 9 && b != 10 && b != 12 && b != 13 && b != 32)
                            eofMarker = tail == 0x2525454f46L; // %%EOF followed only by PDF whitespace
                    }
                    int offset = 0;
                    while (offset < n) {
                        int written = Os.write(local.getFileDescriptor(), buffer, offset, n - offset);
                        if (written <= 0) return;
                        offset += written;
                    }
                    bytes += n;
                }
            } catch (Exception error) {
                failure = Fault.RECEIVE;
            } finally {
                java.util.Arrays.fill(buffer, (byte) 0);
                try {
                    if (failure == null && aborted == null) input.close();
                    else input.closeWithError("Handbook stream rejected");
                } catch (IOException error) {
                    failure = Fault.RECEIVE;
                } finally {
                    done.countDown();
                }
            }
        }
    }

    static synchronized void clear() throws IOException {
        if (transfer != null) transfer.abort(Fault.CHANGED);
        transfer = null;
        if (document != null) {
            try { document.close(); }
            finally { document = null; }
        }
    }

    @android.annotation.TargetApi(35)
    static Bundle inspect() throws Exception {
        if (Build.VERSION.SDK_INT < 35) throw new IllegalStateException("Handbook proof requires API 35");
        Transfer job;
        synchronized (HandbookPrintFixture.class) {
            if (document == null) throw new Rejected(Fault.ABSENT);
            job = transfer;
            if (job == null) throw new Rejected(Fault.NO_STREAM);
            if (job.inspected) throw new Rejected(Fault.DUPLICATE);
            job.inspected = true;
        }
        long remaining = Math.max(0L, job.until - SystemClock.elapsedRealtime());
        if (!job.done.await(remaining, TimeUnit.MILLISECONDS)) {
            job.abort(Fault.DEADLINE);
            throw new Rejected(Fault.DEADLINE);
        }
        ParcelFileDescriptor snapshot;
        synchronized (HandbookPrintFixture.class) {
            if (job != transfer) throw new Rejected(Fault.CHANGED);
            if (job.aborted != null) throw new Rejected(job.aborted);
            if (job.failure != null) throw new Rejected(job.failure);
            snapshot = ParcelFileDescriptor.dup(document.getFileDescriptor());
        }
        try (ParcelFileDescriptor source = snapshot) {
            Bundle result = verify(source, job);
            synchronized (HandbookPrintFixture.class) {
                if (job != transfer || job.aborted != null) throw new Rejected(Fault.CHANGED);
                return result;
            }
        }
    }

    private static PdfRenderer openRenderer(ParcelFileDescriptor source) throws Rejected {
        // Local only: dup shares access mode and offset. The sole writer has finished.
        ParcelFileDescriptor fd = null;
        Fault phase = Fault.RENDER_FD;
        try {
            fd = source.dup();
            if (Os.lseek(fd.getFileDescriptor(), 0L, OsConstants.SEEK_SET) != 0L)
                throw new IOException();
            phase = Fault.RENDERER;
            PdfRenderer pdf = new PdfRenderer(fd);
            fd = null; // Only the successfully constructed renderer owns this duplicate.
            return pdf;
        } catch (Exception failure) {
            throw new Rejected(phase);
        } finally {
            closeLocal(fd);
        }
    }

    @android.annotation.TargetApi(35)
    private static Bundle verify(ParcelFileDescriptor source, Transfer job) throws Exception {
        long bytes = source.getStatSize();
        if (bytes == 0) throw new Rejected(Fault.EMPTY);
        if (bytes < 0 || bytes > LIMIT) throw new Rejected(Fault.SIZE);
        if (bytes != job.bytes) throw new Rejected(Fault.MISMATCH);
        int pages;
        Fault phase = Fault.PAGE_COUNT;
        try (PdfRenderer pdf = openRenderer(source)) {
            pages = pdf.getPageCount();
            if (pages <= 0) throw new Rejected(Fault.NO_PAGES);
            for (int index = 0; index < pages; index++) {
                phase = Fault.PAGE_OPEN;
                try (PdfRenderer.Page page = pdf.openPage(index)) {
                    phase = Fault.PAGE_SIZE;
                    if (Math.abs(page.getWidth() - 842) > 2 || Math.abs(page.getHeight() - 595) > 2)
                        throw new Rejected(Fault.FORMAT);
                    phase = Fault.PAGE_TEXT;
                    boolean hasText = page.getTextContents().stream().anyMatch(
                        content -> content.getText().codePoints().anyMatch(Character::isLetter));
                    if (!hasText) throw new Rejected(Fault.NO_TEXT);
                    phase = Fault.PAGE_CLOSE;
                }
            }
            phase = Fault.RENDER_CLOSE;
        } catch (Rejected rejected) {
            throw rejected;
        } catch (Exception failure) {
            throw new Rejected(phase);
        }
        MessageDigest sha256 = MessageDigest.getInstance("SHA-256");
        long read = 0L;
        try {
            byte[] buffer = new byte[65536];
            try {
                // Positional reads ignore the renderer's final offset. Read through EOF.
                while (true) {
                    int count = Os.pread(source.getFileDescriptor(), buffer, 0, buffer.length, read);
                    if (count == 0) break;
                    if (count < 0 || count > bytes - read) throw new Rejected(Fault.CHANGED);
                    read += count;
                    sha256.update(buffer, 0, count);
                }
            } finally { java.util.Arrays.fill(buffer, (byte) 0); }
        } catch (Rejected rejected) {
            throw rejected;
        } catch (Exception failure) {
            throw new Rejected(Fault.READBACK);
        }
        if (read != bytes || source.getStatSize() != bytes) throw new Rejected(Fault.CHANGED);
        byte[] actual = sha256.digest();
        if (!MessageDigest.isEqual(actual, job.digest)) throw new Rejected(Fault.MISMATCH);
        StringBuilder hash = new StringBuilder(64);
        for (byte value : actual) {
            hash.append(Character.forDigit((value & 255) >>> 4, 16));
            hash.append(Character.forDigit(value & 15, 16));
        }
        Bundle result = new Bundle();
        result.putString("sha256", hash.toString());
        result.putLong("bytes", bytes);
        result.putInt("pages", pages);
        return result;
    }
}
