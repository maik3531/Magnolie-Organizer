package io.gitlab.maik3531.magnolietabletbeta;

import android.graphics.pdf.PdfRenderer;
import android.os.Build;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.system.Os;
import android.system.OsConstants;
import java.io.File;
import java.io.FileDescriptor;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.security.MessageDigest;

/** One seekable, memory-only SAF destination, used only by the API 35 handbook test. */
final class HandbookPrintFixture {
    static final String NAME = "tablet-handbook-proof.pdf";
    private static ParcelFileDescriptor document;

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
        // A separate open has its own offset and honors the requested access mode.
        return ParcelFileDescriptor.open(new File("/proc/self/fd/" + document.getFd()),
            ParcelFileDescriptor.parseMode(mode));
    }

    static synchronized void clear() throws IOException {
        if (document != null) {
            try { document.close(); }
            finally { document = null; }
        }
    }

    @android.annotation.TargetApi(35)
    static synchronized Bundle inspect() throws Exception {
        if (Build.VERSION.SDK_INT < 35) throw new IllegalStateException("Handbook proof requires API 35");
        long bytes = size();
        if (bytes <= 0 || bytes > 64L * 1024 * 1024)
            throw new IllegalStateException("Handbook PDF size is outside the test bounds");
        int pages;
        try (ParcelFileDescriptor descriptor = open("r"); PdfRenderer pdf = new PdfRenderer(descriptor)) {
            pages = pdf.getPageCount();
            if (pages <= 0) throw new IllegalStateException("Handbook PDF has no sheets");
            for (int index = 0; index < pages; index++) {
                try (PdfRenderer.Page page = pdf.openPage(index)) {
                    if (Math.abs(page.getWidth() - 842) > 2 || Math.abs(page.getHeight() - 595) > 2)
                        throw new IllegalStateException("Handbook sheet is not landscape A4: " + (index + 1));
                    boolean hasText = page.getTextContents().stream().anyMatch(
                        content -> content.getText().codePoints().anyMatch(Character::isLetter));
                    if (!hasText) throw new IllegalStateException("Handbook sheet has no extractable text: " + (index + 1));
                }
            }
        }
        MessageDigest sha256 = MessageDigest.getInstance("SHA-256");
        long read = 0L;
        try (ParcelFileDescriptor.AutoCloseInputStream input = new ParcelFileDescriptor.AutoCloseInputStream(open("r"))) {
            byte[] buffer = new byte[65536];
            try {
                int count;
                while ((count = input.read(buffer)) != -1) {
                    read += count;
                    if (count == 0 || read > bytes) throw new IllegalStateException("Handbook PDF changed during readback");
                    sha256.update(buffer, 0, count);
                }
            } finally { java.util.Arrays.fill(buffer, (byte) 0); }
        }
        if (read != bytes || size() != bytes) throw new IllegalStateException("Handbook PDF changed during readback");
        StringBuilder hash = new StringBuilder(64);
        for (byte value : sha256.digest()) {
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
