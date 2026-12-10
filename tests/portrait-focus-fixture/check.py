#!/usr/bin/env python3
"""Compile the real focus-restore methods with deterministic task-manager stubs."""
from argparse import ArgumentParser
from pathlib import Path
import re
import subprocess
import tempfile

parser = ArgumentParser()
parser.add_argument("--lib", required=True, type=Path, help="Directory containing Kotlin 2.0.21 compiler dependencies")
parser.add_argument("--source", type=Path, default=Path("manager/src/main/java/org/androidcontrol/app/control/AndroidControlService.kt"))
args = parser.parse_args()
src = args.source.read_text()
i = src.find("    private fun topVisiblePhysicalRoot(")
if i == -1:
    i = src.index("    private fun restoreSessionFocus()")
j = src.index("    private fun isPhoneUnlocked()", i)
body = src[i:j]
harness = Path(__file__).with_name("harness.kt").read_text()
admission = args.source.with_name("PortraitFocusBridgeAdmission.java")
uses_admission = "PortraitFocusBridgeAdmission." in body
if uses_admission:
    fields = re.search(
        r"^    private data class FocusBridgeAttempt[^\n]*\n    private var lastFocusBridgeAttempt[^\n]*",
        src, re.MULTILINE)
    if not fields or not admission.is_file():
        raise RuntimeError("Missing production focus-admission declarations")
    body = fields.group() + "\n" + body
harness = harness.replace("/* HAS_BRIDGE_ADMISSION */ false", "true" if uses_admission else "false")
stdlib = args.lib / "kotlin-stdlib-2.0.21.jar"
with tempfile.TemporaryDirectory() as p:
    root = Path(p)
    paths = []
    def write(name, data):
        path = root / name
        path.write_text(data)
        paths.append(str(path))
    classes = root / "java-classes"
    classes.mkdir()
    if uses_admission:
        subprocess.run(["javac", "-d", str(classes), str(admission.resolve())], check=True)
    write("Harness.kt", harness.replace("    /* FOCUS_RESTORE */", body))
    write("Component.kt", "package android.content\nclass ComponentName(val className: String, val packageName: String = \"org.androidcontrol.app\")")
    write("Clock.kt", "package android.os\nobject Build { object VERSION { var SDK_INT = 33 } }\ninterface IBinder\nobject SystemClock { var now = 3000L; fun uptimeMillis() = now }")
    write("Log.kt", "package android.util\nobject Log { fun d(tag: String, message: String) = Unit }")
    write("BuildConfig.kt", 'package org.androidcontrol.app\nobject BuildConfig { const val APPLICATION_ID = "org.androidcontrol.app" }')
    jar = root / "tests.jar"
    subprocess.run(["java", "-cp", str(args.lib.resolve() / "*"), "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler", "-no-stdlib", "-no-reflect", "-classpath", f"{stdlib.resolve()}:{classes}", "-d", str(jar), *paths], check=True)
    subprocess.run(["java", "-cp", f"{jar}:{stdlib.resolve()}:{classes}", "org.androidcontrol.app.control.HarnessKt"], check=True)
