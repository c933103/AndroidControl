// AndroidControl #32: offline guard for a proposed guest Binder attribution capture.
// Usage: node validate-guest-binder.cjs [evidence.json]
// With no argument, run the 17 synthetic checks. No guest trace is captured by this file.
//
// Gate applies to a single pinned guest trace containing the AAC control and the Opus sample.
// Export one qualified synchronous record per allocation using Perfetto android.binder
// android_binder_txns and the matching app ATrace span. Resolve unique UTIDs and verify the
// codec service endpoint against the source trace; do not use PID/TID alone. Export markerStart,
// clientStart, serverStart, serverEnd, clientEnd, markerEnd as integer nanoseconds on the
// guest trace clock, after subtracting the same trace-start epoch if necessary.
// The capture producer must calculate traceErrorCount / traceLossCount from Perfetto stats;
// unset or nonzero means no attribution. AAC control EOS is verified independently.
// Original source: https://perfetto.dev/docs/analysis/stdlib-docs
// Android common Binder allocates distinct request and reply objects; raw transaction
// debug IDs are not a request-to-reply join key.
// https://android.googlesource.com/kernel/common/+/refs/tags/android15-6.6-2025-05_r1/drivers/android/binder.c
//
// The periods are wall time on the guest, not CPU execution, runnable wait, or HVF residency.
// The server interval can include nested IPC and scheduler wait. This script cannot identify root cause.
//
// Input structure and exact fields are shown by the synthetic fixtures below.
"use strict";
function classify(row) {
  const { capture, control, sample } = row;
  function bad(reason) { return { state: "unattributable", reason }; }
  if (capture.clock !== "single-guest-trace" || capture.traceErrorCount !== 0 || capture.traceLossCount !== 0)
    return bad("trace-integrity");
  function intervals(x) {
    if (!x || x.isSync !== true || x.match !== "perfetto-binder-flow" || !x.endpointVerified ||
        !Number.isSafeInteger(x.clientUtid) || x.clientUtid <= 0 ||
        !Number.isSafeInteger(x.serverUtid) || x.serverUtid <= 0 || x.clientUtid === x.serverUtid)
      return null;
    const times = [x.markerStart, x.clientStart, x.serverStart, x.serverEnd, x.clientEnd, x.markerEnd];
    if (times.some((t, i) => !Number.isSafeInteger(t) || t < 0 || (i && t < times[i - 1])) ||
        x.serverEnd === x.serverStart || x.clientEnd === x.clientStart) return null;
    return {
      beforeRequest: x.clientStart - x.markerStart,
      clientToService: x.serverStart - x.clientStart,
      service: x.serverEnd - x.serverStart,
      serviceToClient: x.clientEnd - x.serverEnd,
      afterReply: x.markerEnd - x.clientEnd,
    };
  }
  if (!control?.aacEndOfStream || !intervals(control)) return bad("aac-control");
  const parts = intervals(sample);
  if (!parts) return bad("missing-or-inconsistent-boundaries");
  if (sample.codec !== "opus") return bad("target-not-opus");
  return { state: "segmented-guest-only", nanoseconds: parts };
}
function selfTest() {
  const span = { isSync: true, match: "perfetto-binder-flow", endpointVerified: true, clientUtid: 1, serverUtid: 2,
    markerStart: 100, clientStart: 120, serverStart: 150, serverEnd: 170, clientEnd: 290, markerEnd: 300 };
  const base = { capture: { clock: "single-guest-trace", traceErrorCount: 0, traceLossCount: 0 },
    control: { ...span, aacEndOfStream: true }, sample: { ...span, codec: "opus" } };
  const qc = (patch) => classify({ ...base, capture: { ...base.capture, ...patch } });
  const ctl = (patch) => classify({ ...base, control: { ...base.control, ...patch } });
  const target = (patch) => classify({ ...base, sample: { ...base.sample, ...patch } });
  const result = classify(base);
  const expect = (sample, reason) => sample.state === "unattributable" && sample.reason === reason;
  const cases = [
    result.state === "segmented-guest-only", result.nanoseconds.clientToService === 30,
    result.nanoseconds.service === 20, result.nanoseconds.serviceToClient === 120,
    Object.values(result.nanoseconds).reduce((a, b) => a + b, 0) === 200,
    expect(qc({traceLossCount: 1}), "trace-integrity"),
    expect(qc({traceErrorCount: 1}), "trace-integrity"),
    expect(qc({traceLossCount: undefined}), "trace-integrity"),
    expect(qc({clock: "wall-and-guest"}), "trace-integrity"),
    expect(ctl({aacEndOfStream: false}), "aac-control"),
    expect(ctl({isSync: false}), "aac-control"),
    expect(target({serverEnd: undefined}), "missing-or-inconsistent-boundaries"),
    expect(target({serverEnd: 301}), "missing-or-inconsistent-boundaries"),
    expect(target({clientUtid: 2}), "missing-or-inconsistent-boundaries"),
    expect(target({match: "raw-debug-id"}), "missing-or-inconsistent-boundaries"),
    expect(target({endpointVerified: false}), "missing-or-inconsistent-boundaries"),
    expect(target({codec: "aac"}), "target-not-opus"),
  ];
  if (cases.includes(false)) throw Error("Fixture failed at " + cases.indexOf(false));
  return cases.length;
}
if (process.argv.length === 2) console.log(`${selfTest()} synthetic checks passed`);
else if (process.argv.length === 3) {
  const result = classify(JSON.parse(require("node:fs").readFileSync(process.argv[2], "utf8")));
  console.log(JSON.stringify(result, null, 2));
  if (result.state !== "segmented-guest-only") process.exitCode = 2;
} else throw Error("Expected zero or one evidence JSON argument");
