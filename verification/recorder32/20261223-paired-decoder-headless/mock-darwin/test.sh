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
assert run("old","headless")=={"status":"identity-unavailable"}
for case, expected in {"headless":"observed","windowed":"observed","bsd":"bsd-info-unavailable","uid":"uid-mismatch","path":"executable-path-unavailable","other":"unexpected-executable","reuse":"identity-changed","engine-change":"identity-changed","wrong-thread":"named-hvf-thread-unavailable"}.items():
 v=run("new",case)
 assert v["status"]==expected,(case,v,expected)
 if expected=="observed":assert v["engine"]==case and v["threads"][0]["threadId"]==20
 print(case,v["status"])
print("Old headless rejected; 9/9 mocked Darwin controls pass. No actual Darwin API claim.")
PY
