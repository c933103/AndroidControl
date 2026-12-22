#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Post-failure synthetic emulator witness; no verifier changes, retries or raw logs."""
import argparse
import json
from pathlib import Path
import re
import subprocess

LOG_COMMAND = ["adb", "logcat", "-b", "system", "-d", "-v", "brief", "-t", "200", "-s",
               "PackageManager", "PackageInstaller", "PackageInstallerSession",
               "AppIntegrityManagerService", "PackageVerificationService"]
PATTERNS = {
    "targetPackage": r"\borg\.androidcontrol\.app(?:\.test)?\b",
    "integrityVerification": r"integrity verification",
    "verificationTimeout": r"verif(?:ication|ier).*tim(?:eout|ed out)",
    "verificationResponse": r"verif(?:ication|ier).*(?:response|result|callback)",
}
def collect(phase, rc, runner=subprocess.run):
    report = {"schema": 1, "scope": "bounded synthetic emulator system log counts only",
              "failedPhase": phase, "installExitCode": rc, "mediaStarted": False,
              "maxLogLines": 200, "logStatus": "unavailable"}
    try:
        proc = runner(LOG_COMMAND, capture_output=True, text=True, errors="replace", timeout=8)
        report["logExitCode"] = proc.returncode
        if proc.returncode == 0:
            # Never retain raw lines, package names other than the fixed target,
            # or arbitrary string fields. A count is not causal/session attribution.
            lines = proc.stdout.splitlines()[-200:]
            report["linesObserved"] = len(lines)
            report["matches"] = {name: sum(bool(re.search(pattern, line, re.I)) for line in lines)
                                 for name, pattern in PATTERNS.items()}
            report["logStatus"] = "observed"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return report

def main():
    p = argparse.ArgumentParser()
    p.add_argument("phase", choices=("app-install", "test-install"))
    p.add_argument("rc", type=int)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    if args.rc == 0:
        p.error("failure receipt required")
    args.out.write_text(json.dumps(collect(args.phase, args.rc), indent=2) + "\n")

if __name__ == "__main__":
    main()
