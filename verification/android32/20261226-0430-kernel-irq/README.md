# One-/two-vCPU HVF IRQ attribution diagnostic, 2026-12-26

Evidence from AndroidControl run [51775621857](https://github.com/c933103/AndroidControl/actions/runs/51775621857), exact diagnostic head 6788ff7e7225f48b6ccb9a67e395c56b7deee2bf. Original matched installed-media checks failed on one vCPU and passed on two vCPUs, both launch orders. The APK pair is byte-identical within each order. Both exact archive SHA-256 and all 100 members by CRC verified; original artifacts are not modified.

Per-CPU aggregate counters, separated from total (each cumulative aggregate matches sum of per-CPU counters to rounding tolerance). The two-vCPU lanes have similar total accounted ticks per core (61.79 vs 61.46/s, 62.32 vs 62.04/s); however CPU1 accounts for 85.39% and 92.12% of combined recorded softirq ticks, including 89.50% and 93.48% before the original test entry. The single-CPU lanes record far fewer softirq ticks in absolute terms. This is guest accounting, not physical CPU usage or proof of interrupt causality.

The existing sample collected /proc/stat, /proc/schedstat and /proc/uptime without separating provenance, and schedstat rows were absent in all four arms. The successor only substitutes its diagnostic sampler. A single read-only non-root adb shell call with tagged sources preserves /proc/stat, /proc/uptime, /proc/schedstat, /proc/softirqs and /proc/interrupts separately, with per-source exit/status, filtered bounded output and start/end host timestamps. CPU and IRQ counters are explicitly source-tagged; no free-form process or device descriptions retained. Keeps prior compatibility fields. No Android system tuning, permission changes, extra ADB request frequency, test/APK or deadline modifications, acceptance substitutions or release changes.

Local verification: ten positive/negative parser cases, real Linux procfs transport/sources (including inaccessible schedstat correctly classified), exact original YAML restoration by reverting the sampler, parsed YAML and Bash syntax. No actual new HVF run yet, and stock guest read access to interrupts/softirqs remains unverified. If either is inaccessible, no claim about its attribution; next use stock supported diagnostic path on explicitly disposable hosted runner.

Reproduce prior captured evidence:
```
python summarize.py github-actions-artifact-17846103759.zip github-actions-artifact-17846437360.zip
python tests.py
```

Artifacts: [1→2](https://github.com/c933103/AndroidControl/actions/runs/51775621857/artifacts/17846103759) SHA256 b0abdb24227444d646ec807ba135e273a52487f589bb303f5c13c97f478b93ca; [2→1](https://github.com/c933103/AndroidControl/actions/runs/51775621857/artifacts/17846437360) SHA256 2b12a85683ced946008d6bd8a78617759169c17df8ea94d637b9e3bb219c91c0.
