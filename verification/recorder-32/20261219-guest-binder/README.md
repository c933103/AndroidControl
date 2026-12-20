# AndroidControl #32 guest Binder candidate inventory (2026-12-20)

Evidence-only preparation for the previously identified AAC/Opus guest allocation interval. Nothing here runs on a phone or changes the application, CI, the recorder deadline, production APKs, or attribution from the previous failed installed run.

The preceding validator accepts one **independently identified** synchronous transaction per allocation. A broad allocate/query span may contain multiple sibling Binder transactions. Taking the longest transaction, or the first matching service process, is not evidence that the transaction is the blocked call. This SQL lists all overlaps on the trace processor's caller UTID for an explicitly selected thread-slice ID. It retains competing, one-way, missing-reply and whole-trace boundary cases rather than making a call selection. A complete row is not an endpoint match.

## Use with a new installed run

1. Capture one synthetic API 35 guest trace containing both the passing AAC positive control (verify EOS independently) and the failing/target Opus allocation, with Binder flow, exact app-side trace markers and sufficient pre/post roll. Keep existing workflow acceptance and deadlines unchanged.
2. Inspect the Trace Processor stats for both errors and data loss; reject nonzero/unknown completeness. Neither an empty candidate list nor absence of a loss row in unvalidated input is an acceptance result.
3. Include `android.binder`, set the inspected thread-slice ID in the SQL, and run separately for each codec. Verify the marker's exact purpose and the service/interface/method from the trace. A missing AIDL identifier may require an independently matched service-side marker. Reject ambiguities or incomplete spans. Do not match raw request/reply debug IDs.
4. Only then provide the selected row and independently verified metadata to the earlier validator. Keep any unmatched time explicit. These are guest wall-time intervals; even a valid service interval does not separate scheduler wait, actual service CPU time, nested calls, or HVF residency.

[Published Trace Processor table](https://perfetto.dev/docs/analysis/stdlib-docs#android-binder) · [Perfetto data-loss guidance](https://perfetto.dev/docs/concepts/buffers) · [Prior bounded installed evidence](https://github.com/c933103/AndroidControl/pull/32#issuecomment-7855283409).

## Verification boundary
Run `python3 test_binder_candidates.py` next to the SQL. Eight SQLite fixtures exercise the query logic, including sibling calls, separate threads, partial/reversed spans, async flows, and same-boundary controls. The fixture does not import a real trace and does not establish deployed Trace Processor compatibility or enable installed captures.
