#!/usr/bin/env python3
"""Compile the real focus-restore methods with deterministic task-manager stubs."""
from argparse import ArgumentParser
from pathlib import Path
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
stdlib = args.lib / "kotlin-stdlib-2.0.21.jar"
with tempfile.TemporaryDirectory() as p:
    root = Path(p)
    paths = []
    def write(name, data):
        path = root / name
        path.write_text(data)
        paths.append(str(path))
    write("Harness.kt", harness.replace("    /* FOCUS_RESTORE */", body))
    write("Component.kt", "package android.content\nclass ComponentName(val className: String)")
    write("Clock.kt", "package android.os\nobject Build { object VERSION { var SDK_INT = 33 } }\nobject SystemClock { fun uptimeMillis() = 3000L }")
    write("Log.kt", "package android.util\nobject Log { fun d(tag: String, message: String) = Unit }")
    write("BuildConfig.kt", 'package org.androidcontrol.app\nobject BuildConfig { const val APPLICATION_ID = "org.androidcontrol.app" }')
    jar = root / "tests.jar"
    subprocess.run(["java", "-cp", str(args.lib.resolve() / "*"), "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler", "-no-stdlib", "-no-reflect", "-classpath", str(stdlib.resolve()), "-d", str(jar), *paths], check=True)
    subprocess.run(["java", "-cp", f"{jar}:{stdlib.resolve()}", "HarnessKt"], check=True)
