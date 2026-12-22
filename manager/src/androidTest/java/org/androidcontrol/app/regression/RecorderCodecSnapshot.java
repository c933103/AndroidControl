// SPDX-FileCopyrightText: 2026 AndroidControl contributors
// SPDX-License-Identifier: Apache-2.0
package org.androidcontrol.app.regression;

import java.io.ByteArrayOutputStream;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.TreeSet;
import java.util.regex.Pattern;

/** Only allowlisted paths from this synthetic application's own maps. */
final class RecorderCodecSnapshot {
    private static final int MAX_BYTES = 1024 * 1024;
    private static final int MAX_PATHS = 16;
    private static final Pattern LIBRARY = Pattern.compile(
        "/(?:apex|system|system_ext|vendor|product)/(?:[A-Za-z0-9_.+@-]+/)*"
        + "(?:libstagefright_ccodec\\.so|libcodec2_client\\.so|libcodec2_soft_(?:aacenc|opusenc)\\.so)");
    final String status;
    final List<String> paths;

    private RecorderCodecSnapshot(String status, List<String> paths) {
        this.status = status;
        this.paths = paths;
    }

    static RecorderCodecSnapshot capture() {
        try (InputStream input = new FileInputStream("/proc/self/maps")) {
            return from(input);
        } catch (IOException | SecurityException denied) {
            return new RecorderCodecSnapshot("unavailable", Collections.emptyList());
        }
    }

    static RecorderCodecSnapshot from(InputStream input) throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream(16384);
        byte[] chunk = new byte[8192];
        while (bytes.size() <= MAX_BYTES) {
            int got = input.read(chunk, 0, Math.min(chunk.length, MAX_BYTES + 1 - bytes.size()));
            if (got < 0) break;
            if (got == 0) return new RecorderCodecSnapshot("unavailable", Collections.emptyList());
            bytes.write(chunk, 0, got);
        }
        if (bytes.size() > MAX_BYTES) return new RecorderCodecSnapshot("oversized", Collections.emptyList());
        TreeSet<String> paths = new TreeSet<>();
        for (String line : new String(bytes.toByteArray(), StandardCharsets.US_ASCII).split("\n")) {
            String[] columns = line.split("\\s+", 6);
            if (columns.length != 6 || columns[5].length() > 240 || !LIBRARY.matcher(columns[5]).matches()) continue;
            boolean resolved = true;
            for (String part : columns[5].split("/")) {
                if (part.equals(".") || part.equals("..")) resolved = false;
            }
            if (resolved) paths.add(columns[5]);
        }
        if (paths.size() > MAX_PATHS) return new RecorderCodecSnapshot("too-many-paths", Collections.emptyList());
        return new RecorderCodecSnapshot(paths.isEmpty() ? "no-allowlisted-mapping" : "matched",
            new ArrayList<>(paths));
    }
}

