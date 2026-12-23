#!/bin/bash
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cc -D__APPLE__ -std=c11 -Wall -Wextra -Werror -I mock-darwin base/tests/recorder-hvf-thread-probe.c mock-darwin/mock.c -o "$out/old"
cc -D__APPLE__ -std=c11 -Wall -Wextra -Werror -I mock-darwin candidate/tests/recorder-hvf-thread-probe.c mock-darwin/mock.c -o "$out/new"
python - "$out" <<'PY'
import json,os,subprocess,sys
out=sys.argv[1]
def run(which,case):
 return json.loads(subprocess.check_output([out+"/"+which,"345"],env={**os.environ,"TEST_CASE":case}))
assert run("old","headless")=={"status":"named-hvf-thread-unavailable","unreadableThreads":1}
for case, expected in {"headless":"observed","windowed":"observed","bsd":"bsd-info-unavailable","uid":"uid-mismatch","path":"executable-path-unavailable","other":"unexpected-executable","reuse":"identity-changed","engine-change":"identity-changed","wrong-thread":"named-hvf-thread-unavailable","unnamed-thread":"named-hvf-thread-unavailable","unreadable-thread":"named-hvf-thread-unavailable","task-unavailable":"observed","unique-list-unavailable":"thread-list-unavailable"}.items():
 v=run("new",case)
 assert v["status"]==expected,(case,v,expected)
 if expected=="observed":assert v["engine"]==("windowed" if case=="windowed" else "headless") and v["threads"][0]["threadId"]==20
 if case in ("wrong-thread","unnamed-thread","unreadable-thread"):
  assert v["engine"]=="headless" and v["listedThreads"]==1 and v["threads"]==[] and v["processStats"]["systemMachTicks"]==400
  assert v[{"wrong-thread":"otherNamedThreads","unnamed-thread":"unnamedThreads","unreadable-thread":"unreadableThreads"}[case]]==1
 if case=="task-unavailable":assert "processStats" not in v
 print(case,v["status"])
print("Old handle/unique-ID mismatch reproduced; 13/13 mocked Darwin controls pass. No actual Darwin API claim.")
PY
