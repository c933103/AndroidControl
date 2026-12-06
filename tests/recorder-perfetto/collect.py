# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Bounded opt-in, synthetic emulator only. Persist filtered JSON, never the raw trace."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import secrets

HERE = Path(__file__).resolve().parent
PROCESSOR_URL = ("https://commondatastorage.googleapis.com/perfetto-luci-artifacts/"
                 "v51.2/mac-amd64/trace_processor_shell")
PROCESSOR_SHA256 = "6b6f74b6c0e1f67365f5099d5fcdded20612329733ee7aa893a8f5ad80876356"
COLUMNS = {
    "wall_ns", "running_ns", "runnable_ns", "sleeping_ns", "other_ns", "uncovered_ns",
    "invalid_coverage", "caller_binder_count", "process_peer_binder_count",
}

def shell(*args, timeout=10, data=None):
    return subprocess.run(args, input=data, capture_output=True, timeout=timeout, check=True).stdout

def parse_summary(output):
    rows = []
    # trace_processor_shell v51.2 places one empty line before the CSV
    # for our output-free INCLUDE statement. Keep the actual schema strict.
    for prefix in ("\r\n", "\n"):
        if output.startswith(prefix):
            output = output[len(prefix):]
            break
    reader = csv.DictReader(io.StringIO(output))
    fields = reader.fieldnames or []
    if len(fields) != len(COLUMNS) or set(fields) != COLUMNS:
        raise ValueError("unexpected_schema")
    for raw in reader:
        if len(rows) >= 256 or any(not isinstance(v, str) or not re.fullmatch(r"[0-9]{1,18}", v) for v in raw.values()):
            raise ValueError("invalid_row")
        rows.append({k: int(v) for k,v in raw.items()})
    return rows

def run_instrumentation(command, receipt):
    try:
        result = subprocess.run(command, timeout=180)
        code, timed_out = result.returncode, False
    except subprocess.TimeoutExpired:
        code, timed_out = 124, True
    receipt.write_text(json.dumps({"exitCode":code, "timedOut":timed_out}) + "\n")
    return code

def collect(directory, command):
    with tempfile.TemporaryDirectory(prefix="recorder-trace-") as temp:
        p = Path(temp)
        remote = "/data/misc/perfetto-traces/recorder-" + secrets.token_hex(12) + ".pftrace"
        recording = False
        receipt = directory / "media-command.json"
        diag = {"status": "unavailable", "stage": "prepare", "serializer": 1}
        code = 1
        try:
            binary = p / "trace_processor_shell"
            try:
                if shell("adb","shell","getprop","ro.kernel.qemu").strip() != b"1" or shell("adb","shell","getprop","ro.build.version.sdk").strip() != b"35":
                    raise ValueError("unsupported_guest")
                if sys.platform != "darwin" or os.uname().machine != "x86_64":
                    raise ValueError("unsupported_host")
                shell("curl","-fsSL","--max-time","15","--max-filesize","11000000",PROCESSOR_URL,"-o",str(binary),timeout=18)
                if hashlib.sha256(binary.read_bytes()).hexdigest() != PROCESSOR_SHA256:
                    raise ValueError("processor_integrity")
                binary.chmod(0o700)
                diag["stage"] = "start"
                shell("adb","shell","-T","perfetto","--txt","-c","-","--background-wait","-o",remote,
                      data=(HERE / "queue.pbtxt").read_bytes(),timeout=12)
                recording, started = True, time.monotonic()
            except (OSError, ValueError, subprocess.SubprocessError):
                # A failed diagnostic setup must not replace the installed test.
                pass
            code = run_instrumentation(command, receipt)
            if recording:
                try:
                    diag["stage"] = "trace_stat"
                    time.sleep(max(0, 38 - (time.monotonic() - started)))
                    path = p / "fixture.pftrace"
                    size = int(shell("adb","shell","stat","-c","%s",remote).strip())
                    if not 0 < size <= 16 * 1024 * 1024:
                        raise ValueError("trace_size")
                    diag["stage"] = "trace_pull"
                    shell("adb","pull",remote,str(path),timeout=12)
                    if not 0 < path.stat().st_size <= 16 * 1024 * 1024:
                        raise ValueError("trace_size")
                    diag["stage"] = "query_prepare"
                    query = p / "report.sql"
                    query.write_text("INCLUDE PERFETTO MODULE android.binder;\n" + (HERE / "summary.sql").read_text())
                    diag["stage"] = "processor_query"
                    data = shell(str(binary),"-q",str(query),str(path),timeout=20)
                    diag["stage"] = "summary_parse"
                    rows = parse_summary(data.decode("utf-8"))
                    if not rows:
                        diag.update(status="inconclusive", stage="no_completed_queue_markers")
                    else:
                        diag.update(status="observed", stage="complete", calls=rows)
                except subprocess.TimeoutExpired:
                    diag["failure_kind"] = "timeout"
                except subprocess.CalledProcessError as exc:
                    diag.update(failure_kind="command_failed", exit_code=exc.returncode)
                except OSError:
                    diag["failure_kind"] = "io_failed"
                except ValueError:
                    diag["failure_kind"] = "invalid_data"
        finally:
            try:
                shell("adb","shell","rm","-f",remote,timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
            (directory / "recorder-queue-scheduling.json").write_text(json.dumps(diag,indent=2) + "\n")
        return code

if __name__ == "__main__":
    sys.exit(collect(Path(sys.argv[1]), sys.argv[2:]))
