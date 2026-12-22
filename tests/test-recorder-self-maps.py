#!/usr/bin/env python3
"""Compile and execute the same Java procfs snapshot parser shipped in androidTest."""
import pathlib
import subprocess
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
src = root / "manager/src/androidTest/java/org/androidcontrol/app/regression/RecorderCodecSnapshot.java"
test = r'''
package org.androidcontrol.app.regression;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
class CodecSnapshotFixture {
    static String row(String path) { return "1000-2000 r-xp 0000000 fe:00 21 " + path + "\n"; }
    static RecorderCodecSnapshot read(String s) throws Exception {
        return RecorderCodecSnapshot.from(new ByteArrayInputStream(s.getBytes(StandardCharsets.US_ASCII)));
    }
    public static void main(String[] args) throws Exception {
        String a="/system/lib64/libstagefright_ccodec.so";
        String b="/apex/com.android.media.swcodec@123/lib64/libcodec2_soft_opusenc.so";
        RecorderCodecSnapshot snapshot = read(row(a)+row(b)+row(a)+row("/system/../libcodec2_client.so")
            +row("/data/user/secret.so")+row(b+" (deleted)"));
        assert snapshot.status.equals("matched");
        assert snapshot.paths.equals(java.util.List.of(b, a));
        assert read(row("/data/user/secret.so")).status.equals("no-allowlisted-mapping");
        assert read(row(a)+"x".repeat(1024*1024)).status.equals("oversized");
        String spread="";
        for (int i=0;i<17;i++) spread += row("/apex/test@"+i+"/lib64/libcodec2_client.so");
        assert read(spread).status.equals("too-many-paths");
        // This is a host preflight, not Android guest evidence. Linux normally
        // has procfs; macOS does not. Establish the actual host input first,
        // then require the corresponding exact status and no leaked paths.
        String expected;
        try (var local = Files.newInputStream(Path.of("/proc/self/maps"))) {
            expected = "no-allowlisted-mapping";
        } catch (IOException | SecurityException denied) {
            expected = "unavailable";
        }
        RecorderCodecSnapshot actual = RecorderCodecSnapshot.capture();
        assert actual.status.equals(expected) : "local self-maps: expected " + expected
            + ", got " + actual.status;
        assert actual.paths.isEmpty() : "host self-maps exposed allowlisted paths";
        System.out.println("PASS exact Java snapshot class: local self-maps=" + actual.status
            + " plus four synthetic path/cap controls (not guest evidence)");
    }
}'''
with tempfile.TemporaryDirectory() as directory:
    here = pathlib.Path(directory)
    fixture = here / "CodecSnapshotFixture.java"
    fixture.write_text(test)
    subprocess.run(["java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-d", here, src, fixture], check=True, timeout=15)
    subprocess.run(["java", "-ea", "-cp", here, "org.androidcontrol.app.regression.CodecSnapshotFixture"], check=True, timeout=15)

