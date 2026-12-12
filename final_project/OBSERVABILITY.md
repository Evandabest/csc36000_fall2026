# Investigate the system with the supplied instrumentation

**Optional reference: observability is not required or graded for this project.** Students do not need to learn observability terminology, run observability commands, write an observability investigation, or submit observability-specific work. The case outcomes and the requirement to submit evidence for experiments still apply.

The instructor supplies the instrumentation and terminal tools described here for anyone who wants to explore them. **Do not write instrumentation, install a monitoring server, or build a dashboard.** Installing the project requirements installs OpenTelemetry along with the lab.

A summary might say “60 answers completed.” That leaves several questions unanswered: Were they timely? Did the saved conversation match what was written? Did each report cause exactly one charge? Did a background reader finish its work? Observability lets you move from a symptom to a particular group of requests, then to the operations that explain the symptom.

## What the system records for you

The **distributed AI service workflow** includes request handling, response generation, storage, message delivery, and the user's outcome across separate components. An **AI worker** performs only the response-generation step. The lab supplies a fixed response for that step; it does not run an **AI model**, the trained software that would generate an answer in a real service. The instrumentation follows the entire workflow, including communication with storage nodes and message readers. The participants are simulated on one machine; the traces show their logical relationships, not measurements from a real server cluster.

Each submission gets a trace: a connected account of its work. A **span** describes one operation and its start, end, and outcome. The supplied spans cover the caller, protections, queue waits, retry delays, AI worker execution, storage writes, reads, and transactions, publication, delivery, and readers. `ai_worker.compute` measures the simulated worker computation; the lab does not execute an AI model.

Worker measurements describe service behavior:

| Evidence name | Meaning |
| --- | --- |
| `ai_worker_attempt` event | An attempt reaches an AI worker, which may accept or refuse it. |
| `ai_worker_starts` count | Computations that actually begin after capacity and availability checks. |
| `ai_worker_completions` count | Computations that finish, including those whose replies are lost or no longer awaited. |
| `late_ai_worker_completions` count | Computations that finish after their caller has stopped waiting. |
| `lost_ai_worker_replies` count | First-attempt replies deliberately withheld by the missing-response fault. |
| `ai_worker_active` / `ai_worker_capacity` fields | Computations currently running / total configured computation slots. |

None of these is an AI model training-loss or generated-answer quality measurement. An attempt, a started computation, and a result delivered to the caller are different facts; use the caller observations to check the promised outcome.

An event is a structured observation within that flow. Each relevant event carries the request and submission identities, tenant, conversation, task, trace and span identities, simulated time, active problems, and simulated capacity. Run identity, schema version, configuration fingerprint and source revision connect evidence to the settings that produced it. Discover additional fields with `observe --fields`.

A logical request can have several submissions. For example, a customer may submit the same paid report twice. Those submissions have separate caller traces but the same request identity. The application may join their work. Do not count submissions as distinct bills.

Messaging has a different lifetime from the caller. The lab carries W3C trace context in the stored message envelope. A publication or reader can start a separate trace **linked** to its producer. This preserves the connection even when an outbox publishes later, several independent readers process the record, or a caller has already finished. A reader finishing later does not extend the caller's response time.

```text
Caller submission → protections / waits → simulated worker → distributed storage
                                                     ↓
                                               result / outbox
                                                     ↓ linked
                                                 publication
                                                     ↓ linked
                                           delivery and readers
```

The implementation uses the actual OpenTelemetry Python SDK with custom application spans. There is no HTTP framework to auto-instrument in this simulation. It exports locally, with no external account or collector. SDK timestamps use a declared artificial origin; durations and displayed times are simulated seconds. Zero-duration storage spans mean storage latency was not simulated, not that a real storage system is instantaneous. Overlapping parent and child durations must not be added together.

The diagnostic instrumentation is always available, even with `--event-use none`. The optional `metrics` reader is an **application activity** that calculates stream windows. It is separate from the diagnostic evidence used to investigate that activity.

## Use the terminal to ask questions

The examples below refer to a protected matrix's baseline directory. The lab automatically names each matrix folder and prints its location; replace `MATRIX_FOLDER` with that actual name, and use the folder for your own case. Query commands read existing evidence; they do not rerun the application or modify its configuration. Practice runs made with `--no-evidence` cannot be queried afterward because their temporary files are removed.

Discover which questions the records can support:

```bash
python final_project/distributed_ai_lab.py observe \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline --fields
```

Compare outcomes by tenant and task:

```bash
python final_project/distributed_ai_lab.py observe \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --group-by tenant --group-by task
```

Find individual observations that deserve attention:

```bash
python final_project/distributed_ai_lab.py observe \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --where 'status!=completed' --limit 10

python final_project/distributed_ai_lab.py observe \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --where 'elapsed>0.3' --where tenant=alpha --limit 10
```

The default `observations` signal includes every offered submission, including failures and unfinished requests. Its storage fields help expose discrepancies between a caller outcome and the work beneath it. A null field means that observation was not made. A false field records an observed failure. The `events` and `spans` signals provide finer detail:

The event identifier `week06_projection` names a storage operation: the service wrote a record through the distributed storage plugins and read it back. Inspect `write_acknowledged` and `read_matches_write` to see whether that save was confirmed and the returned value matched. The `week06_` prefix identifies the code package; it is not a type of computer or a distributed-systems concept.

```bash
python final_project/distributed_ai_lab.py observe \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --signal events --where event=week06_projection --limit 10

python final_project/distributed_ai_lab.py observe \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --signal spans --group-by name --group-by status
```

Filter fields can use `=`, `!=`, `>`, `>=`, `<`, or `<=`. Quote comparisons so the shell does not interpret them. Repeat filters to combine them. Grouping derives counts and elapsed-time percentiles from the matching raw records at query time. An empty result is useful evidence too; it does not prove a fault could never occur. Percentiles for caller observations include failures unless you filter by status; elapsed time for pending work means time observed so far.

Take a request identity from the query output and follow it:

```bash
python final_project/distributed_ai_lab.py trace \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --request case-2-0000-0
```

You can instead select `--submission 0` or `--trace-id ID`. The output includes related traces connected by asynchronous links. Read the operation names, intervals, outcomes, parents, and links. Use `observe --signal events --where request=ID` for contextual events from the same logical request. A global fault/recovery event has no caller span; use its time to relate it to request behavior.

## Decide what counts as good service

An **SLI** is the measured fraction of eligible work that meets a stated condition. An **SLO** is the target for that fraction. Use the fixed definitions and permitted failure outcomes in your case's file in [use_cases](use_cases/). Keep the same applicable definition across the runs you compare; changing a timeout flag must not silently change the users' requirement.

For the writing assistant's required healthy baseline, all submissions must receive fresh answers within two simulated seconds, with an acknowledged write and a matching read:

```bash
python final_project/distributed_ai_lab.py slo \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --within 2s --target 100 --measure fresh \
  --require write-ack --require read-match --window 10s
```

This is the writing case's required normal-service definition. Its fault experiments use the fixed six-second response budget and the same 100% target and write/read requirements. Other cases have their own fixed requirements; do not substitute this definition or lower a target. `--within` is the user budget from original arrival. `--target` is a percentage. `--window` groups arrivals into windows for comparison. The report shows the overall result, each tenant, each arrival window, and each assessed identity.

Use the counting unit required by the case:

- `--unit submission` counts each attempt by a caller, including repeated submissions. This is the default.
- `--unit request` counts each logical request once. This is useful when evaluating a paid report and its charge. At least one qualifying response must meet the budget from the earliest submission.
- `--measure fresh` accepts completed fresh responses. `--measure response` also accepts explicitly degraded guidance. Neither option assesses generated-answer quality. A reduced response is not evidence that a booking or a paid report was completed.

The following checks can be combined to measure the case's mandatory conditions. The availability of a CLI option does not make the customer requirement optional:

| Requirement | What the supplied check establishes |
| --- | --- |
| `write-ack` | An observed write for the logical request was acknowledged. |
| `read-match` | The observed read matched the write. This is not an appropriate universal rule for deliberate merged CRDT values. |
| `transaction` | The logical request has an observed successful two-key transaction. |
| `no-partial-effects` | No partial effect was observed in that request's attempted transactions during this run. |
| `single-charge` | The selected usage view contains exactly one charge and a usage receipt occurred within the budget. |
| `archive` or `notifications` | The requested record is present in the final view and a reader receipt occurred within the budget. |
| `memory` or `knowledge` | The final view contains the conversation key and a reader receipt occurred within the budget. This does not prove historical content correctness. |

A requirement whose relevant operation or reader was not observed is unknown. Pending work remains in the denominator. If the observation window ends before its budget expires, its eventual outcome may be unknown; after the budget expires it cannot be a timely success. Unknown outcomes produce lower and upper bounds on success, rather than being silently counted as good or removed. Use the assigned observation period. Longer exploratory runs may explain what eventually happens, but they cannot turn a missed required deadline into a pass.

The **error budget** is the number of bad events permitted by your target. The report compares that allowance with observed bad events. Its burn rate is observed bad events divided by the allowance for the same cohort; 2 means twice the permitted allowance was consumed. At a 100% target there is no nonzero allowance, so the ratio is undefined. Unknown events still need investigation. These finite arrival cohorts are not a production rolling-window paging system.

Some important requirements need additional evidence beyond these supplied checks. For wildlife labels, inspect whether both independent additions survive after recovery. For department knowledge, examine the withdrawal and replay state. Fixed answer text cannot prove that an AI model in a real service used the right policy or gave a correct answer. Do not invent token counts, inference latency, evaluation scores, monetary costs, or operating-system resource measurements.

## Apply the separate budgets in the requirements

For case 5, evaluate interactive responses and downstream settlement separately. Use the actual run directory in place of `RUN`:

```bash
python final_project/distributed_ai_lab.py slo RUN \
  --within 8s --target 100 --unit submission --measure fresh --require transaction

python final_project/distributed_ai_lab.py slo RUN \
  --within 60s --target 100 --unit request --measure fresh \
  --require transaction --require single-charge --require archive
```

The first denominator is 66 submissions; the second is 60 purchases. Also check the required totals and per-ID mapping at the 60-second stopping point. Combining the charge check with the eight-second response budget would test a different requirement from the one assigned.

Some acceptance conditions use a specific group of requests or a final-state invariant. The optional `observe` command can help inspect those conditions and their numerator and denominator. For example, in case 1 with the AI worker slowdown beginning at 10 seconds, query the number of observations with `--where 'arrived<10'`, then add `--where status=completed --where 'elapsed<=0.35'` for the qualifying count. If that condition is absent, the group is all offered submissions. In the prescribed workload no base arrivals occur after recovery. Do not replace this specified group with an easier one.

For case 7, the `slo` report already includes separate tenant assessments; each must meet the prescribed target. Use an additional `observe --where 'elapsed>3'` query to detect any response-bound violation. For case 4, use `event_quarantined` and `event_processed` grouped by request and reader to account for invalid-format exceptions; a generic archive-success percentage alone cannot verify its full reconciliation rule. For case 3, inspect the four final shared label sets on all three nodes. These are supplied evidence operations and arithmetic, not a requirement to write application code.

## Optional example investigation

The following is an optional way to explore the existing experiment matrices. It is not a report requirement, is not graded, and does not add another matrix or coding assignment.

1. Copy the fixed SLI/SLO definitions for your case, including eligibility/counting unit, normal and failure time budgets, and business conditions. Check every required outcome; explain which ones need a separate state check.
2. Choose a surprising or important result. Compare it with the corresponding baseline or alternative configuration using the same definition.
3. Run at least two queries that narrow the question, such as grouping by tenant and then examining task, status, storage outcome, reader, or operation. Explain why you chose those fields.
4. Follow at least one affected request through its spans and linked messaging work where messaging is used. Use identities and timings to explain the cause, not just the final count.
5. Test a configuration change and show whether the symptom and user-facing requirement improved. Include failures, pending/unknown work, reduced responses, and costs such as additional attempts or queued work.
6. If documenting this optional exploration, save its commands and outputs and state what the evidence cannot establish.

An unsuccessful SLO can be evidence of an unmet case outcome. Changing a case outcome afterward to make a configuration pass is not allowed.

## Optional sampling exercise

Full evidence is kept for this finite classroom workload. You can investigate the tradeoff in retaining less evidence without damaging that source:

```bash
python final_project/distributed_ai_lab.py sample \
  final_project/submission_evidence/use_case_2/MATRIX_FOLDER/00-baseline \
  --method head --rate 0.25 \
  --output final_project/submission_evidence/use_case_2/writing-head-sample
```

Use a new output directory. `head` uses an outcome-independent choice; `tail` retains every logical request with a non-completed caller and samples the remaining requests. These are **offline exercises in sampling decisions**, not claims that an ingestion-time collector was deployed. Entire logical workflows, including retries and linked readers, stay together. System/fault events are always kept. Every retained row records its inclusion probability and weight. The run identity supplies a reproducible selection for that saved run.

Use `observe` and `trace` on the sample to see what remains. Tail sampling based on caller status can still miss a hidden storage/business failure behind a completed response. Raw sampled percentages and percentiles are biased; weights can estimate counts but do not recover missing individual events. If you choose to evaluate an SLO, use the complete original run.

## Relationship to the observability reading

| Study-guide topics | What the optional tools demonstrate |
| --- | --- |
| Chapters 3–6: exploratory questions, structured and wide events | Discover fields, retain individual records, group and filter after the run, distinguish business and resource context. |
| Chapter 7: OpenTelemetry and context across boundaries | Actual SDK spans, W3C propagation in messages, parent relationships and asynchronous links. |
| Chapters 8–9: investigation workflow | Symptom → comparison → narrower group → particular trace → tested change. |
| Chapters 11–12: user-centered SLIs/SLOs | Explicit eligibility, correctness/latency conditions, budgets, windows, and unknown outcomes. |
| Chapters 15–17: sampling, pipelines, shared semantics | Full source plus optional coherent sampling; versioned normalized records, local exports, and pipeline integrity counts. |
| Chapters 20–22 and 31: costs, AI service workflows, telemetry quality | Inspect simulated attempts/capacity, separate reduced answers from fresh work, acknowledge unavailable generated-answer quality and production cost measurements, validate evidence. |

The local pipeline enriches context, excludes prompt/answer fields from diagnostic records, and writes JSONL plus SQLite. `telemetry_health.json` records exported counts and completion; an export error fails the run rather than producing a success claim. `otel_spans.jsonl` is the SDK's standard span JSON, not an OTLP wire payload. The SQLite tables `events`, `spans`, and `observations` each contain a JSON `record` column for optional read-only analysis.

This covers the practical investigation skills for this project. Production collectors, column-store scale, alert delivery, organization-wide adoption, and on-call governance remain discussion topics. Real deployment privacy requires more than the lab's fixture-content exclusion; never substitute private conversations for the supplied fictional inputs.
