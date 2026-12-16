# Individual report: use case 5 — AI reports with fictional credits

- Student: Karl Savinskiy
- Group: 1
- Repository checkout commit: 2a31338f987d61eec1a7aa4352f9d760234f6cd7
- Final exam choice: Individual presentation

## 1. My use case and its required outcomes

The customer buys a resume-review report with one fictional credit. The workload includes 60 logical purchases and six repeat clicks, for 66 submissions. Each click needs a timely response, including a click that repeats an existing purchase ID. Each purchase needs one saved report and one credit charge. The request handler identifies the purchase and calls an AI worker for the report. The storage layer coordinates the report and credit records. After the result is saved, the archive reader records the completion and the usage reader applies the charge. I used a classroom simulator with fixed report output, fictional credits, and simulated time, capacity, and failures.

| Required outcome | Schedule or probe | Verdict | Evidence |
| --- | --- | --- | --- |
| All 66 clicks receive fresh report responses within eight simulated seconds. | Healthy protected and all 15 protected fault schedules | Met | 66/66 in every schedule. The slowest completion across the protected matrix was 1.278 s. See the per-schedule observations in Section 5. |
| Each logical purchase commits both its report and its credit record, with no partial effect. | Every protected schedule | Met | Each schedule recorded 60 distinct successfully committed purchase IDs with both records present and zero observed partial effects. See the transaction results in Section 5. |
| At stopping time, each of the 60 IDs has one stored report, one usage charge, and one archive entry. | Every protected schedule | Met | I reconciled the purchase IDs from the caller observations with committed results, charge counts, and archived event identities. Each ID had exactly one of each. |
| Each charge settles within 60 seconds of the original submission and before the run stops. | Every protected schedule | Met | The maximum observed settlement interval was 21.653 s. I compared the applied usage event time with the original arrival for that purchase. |
| The six repeated clicks reuse existing purchases. The healthy run starts exactly 60 worker computations. | Protected healthy baseline | Met | [Healthy run](submission_evidence/use_case_5/10-matrix-protected/00-baseline/summary.json) shows 66 completions and 60 worker starts. |
| Retries recover lost worker responses without duplicate effects and stay within the configured attempt limit. | Lost reply with retry | Met | [Retry on](submission_evidence/use_case_5/08-lost-reply-retry-on/summary.json) shows 66 responses, 46 retries and zero duplicate credit effects. The protected matrix permits three attempts per request and satisfies the purchase checks above. |
| The outbox preserves completion notices during broker unavailability. | Broker outage with outbox | Met | [Outbox on](submission_evidence/use_case_5/06-broker-outage-outbox-on/summary.json) recovered one charge and archive entry per ID, compared with 14 of each without the outbox. |
| The inbox suppresses repeated completion effects. | Duplicate delivery with inbox | Met | [Inbox on](submission_evidence/use_case_5/04-duplicate-events-inbox-on/summary.json) recorded zero duplicate charges. The protected duplicate-delivery schedule also reconciled all 60 archive entries by ID. |
| Replay creates zero new purchases and zero additional charges. | Retained-stream replay | Met for the supplied replay | [Replay run](submission_evidence/use_case_5/19-stream-replay/summary.json) reported zero new requests. The final databases contained the same 60 purchase IDs and the same one charge per ID. |

The unprotected matrix failed at least one requirement in every schedule. The controlled runs with protections disabled or request transport changed also show specific failures in Sections 3, 5, and 7.

## 2. Storage and coordination decisions

The selected modes are recorded in the [protected baseline configuration](submission_evidence/use_case_5/10-matrix-protected/00-baseline/config.json). I changed three settings individually against that same healthy baseline.

| Topic | My choice | Alternative or relevance | Tradeoff and evidence |
| --- | --- | --- | --- |
| Partitioning | `HASH_MOD` | The report and credit keys can have different owners. | Hashing determines where coordination must go. I held it fixed and did not measure a different partitioning strategy. |
| Request routing | `FORWARD` | `CLIENT_AWARE` changes where the caller sends storage work. | The baseline used 902 storage RPCs and [CLIENT_AWARE](submission_evidence/use_case_5/16-storage-request-routing/summary.json) used 976. Both committed 60 purchases with zero observed partial effects. |
| Leader replication | `SINGLE_LEADER` | It determines who accepts writes on the replication path. | I kept one leader per applicable write path. My assessed faults did not exercise a storage-leader outage. |
| Replication | `STATE` | Replication distributes saved state across storage nodes. | Copies support recovery but require communication. I did not vary the method or test durability across a storage crash. |
| Write completion | `ACK_QUORUM` | `ACK_ONE` changes the acknowledgment threshold. | [ACK_ONE](submission_evidence/use_case_5/15-storage-write-ack/summary.json) also used 902 RPCs and committed all 60 purchases. I kept the quorum threshold. The healthy result does not establish equivalent behavior during a storage split. |
| Conflict resolution | `APP_RECONCILE` | It governs competing values in the storage layer. | Purchase deduplication comes from request idempotency and reader deduplication. I held the conflict policy fixed. |
| Processing guarantees and resume | `EXACTLY_ONCE`, `LOG` | These settings apply to the lab’s separate one-step storage workflow. | I held them fixed. The coordinated purchase save and the usage reader’s charge each have their own evidence. |
| Session models | `NO_SESSION` | A session model changes which reads a client can expect after earlier operations. | This case’s purchase checks use transaction outcomes and saved results. I did not compare session models. |
| Leader election | `RAFT_STYLE` | It selects a coordinator when relevant storage conditions change. | The broker and worker faults did not simulate a storage election failure. I held the mode fixed. |
| Atomic commit | `TWO_PC` | `SAGA` uses a different coordination strategy with compensating operations. | [SAGA](submission_evidence/use_case_5/14-storage-atomic-commit-saga/summary.json) used 1,046 RPCs, 144 more than the baseline. Both committed all 60 purchases with zero observed partial effects. |

I counted unique transaction IDs with two saved records in each run’s `week06_transaction_result` events and read the RPC total from `summary.json`. These healthy runs measure coordination work under the tested workload. They leave rollback and storage-failure behavior open.

## 3. Messaging and streaming

A request asks the worker to generate the report. A completion event carries a stable identity and the purchase ID. The archive reader uses it to save a history entry, and the usage reader uses it to apply one fictional charge. I chose STREAM for completion events so both readers can process the same retained source independently. The request path is direct in my recommended configuration.

| Configuration | Purpose and activities | Result and evidence | Benefit and cost |
| --- | --- | --- | --- |
| `STREAM --messaging-use events` | Direct requests and streamed completion events to archive and usage. | [Direct requests](submission_evidence/use_case_5/10-matrix-protected/00-baseline/summary.json) completed 66/66 with p95 0.532 s. | Requests avoid broker dispatch. The two background readers need the broker and can settle after the caller gets the report. |
| `STREAM --messaging-use both` | Stream both work requests and completion events, with the same readers and protections. | [Streamed requests](submission_evidence/use_case_5/17-streamed-requests/summary.json) completed 64/66, timed out twice, and had p95 7.725 s. | Broker dispatch adds waiting before work can start. The tested configuration missed the eight-second response target on two clicks. |

An unavailable broker can block request handoff when requests use the stream. Buffering a handoff can preserve the work while the caller’s budget continues to run. A repeated request or completion can be delivered again, so I check stable identities at the appropriate boundary. A timeout ends the caller’s wait. A transaction or reader effect can still be recorded elsewhere, so I verify those outcomes separately.

For the [surge probe](submission_evidence/use_case_5/18-direct-requests-surge/summary.json), I kept direct requests and added `surge@5s` with recovery at 25 seconds. Offered clicks rose from 66 to 156, and all 156 completed. The workers started 150 computations, compared with 60 at normal demand. There were zero retries, timeouts, overload refusals or pending clicks, and p95 changed from 0.531558 s to 0.532392 s. This summarizes end-to-end delay and does not measure queue wait separately. The surge is an additional capacity probe for Case 5. Section 7 covers the two stream investigations: independent readers and retained-event replay.

## 4. My three problems and predictions

| Problem | What happens and why it matters | CLI name | Prediction |
| --- | --- | --- | --- |
| A — Lost worker reply | A worker can finish but the caller’s application never receives the reply. The application may have to compute the report again. | `lost-reply` | Bounded retries should recover responses at the cost of extra worker starts. Idempotency should let repeated clicks share the purchase. |
| B — Broker outage | The broker cannot accept completion notices temporarily. A report may be returned while downstream bookkeeping is incomplete. | `broker-outage` | With the outbox, notices should be available to publish after recovery. Without it, charges and archive entries can be missing. |
| C — Duplicate delivery | The broker delivers the same completion identity more than once. Each reader could apply the same event twice. | `duplicate-events` | The inbox should prevent duplicate charges and archive entries. Request idempotency already addresses repeat clicks. |

The selected faults start at 5, 10, and 15 simulated seconds according to schedule position and are removed at 25 seconds. Earlier lost replies affect more of this arrival window, so I expected earlier A schedules to require more retries.

## 5. Experiments and evidence

I ran both matrices with 60 base requests at three arrivals per simulated second, a 60-second observation window, and four AI workers. The baseline configuration records two simultaneous computations per AI worker, four application workers, three stream partitions and two consumers per reader group. Each ordinary schedule offered 66 clicks after including repeat submissions. I held workload, capacity, storage and transport constant across the two matrices.

From `final_project` with the Python environment active, the matrix commands were:

```bash
case5_matrix=(
  --use-case 5 --requests 60 --rate 3 --duration 60s --runners 4
  --messaging-streaming STREAM --messaging-use events
  --event-use archive --event-use usage
  --problems lost-reply broker-outage duplicate-events
)
python distributed_ai_lab.py matrix "${case5_matrix[@]}" \
  --output submission_evidence/use_case_5/09-matrix-unprotected
python distributed_ai_lab.py matrix "${case5_matrix[@]}" \
  --mitigation deadline --mitigation idempotency --mitigation retry \
  --deadline 8s --max-attempts 3 --inbox on --outbox on \
  --output submission_evidence/use_case_5/10-matrix-protected
```

The [unprotected matrix index](submission_evidence/use_case_5/09-matrix-unprotected/matrix.json) and [protected matrix index](submission_evidence/use_case_5/10-matrix-protected/matrix.json) list the schedules. Each linked run folder contains `config.json` with its exact invocation and settings, `observations.jsonl` with every click, `events.jsonl` with commits and reader effects, and `summary.json` with aggregate counts and final messaging views.

The table reports the acceptance verdict for each schedule. The counts in the unprotected column list on-time committed clicks, distinct saved reports, total charges, and archive entries. Charge and archive verdicts also require the correct purchase IDs and one entry per ID, with usage settled on time.

| Schedule | Prediction before testing | Unprotected outcomes and verdict | Protected outcomes and verdict |
| --- | --- | --- | --- |
| Healthy | Repeat clicks can create extra effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/00-baseline/): 66/66 clicks, 60 reports, 66 charges, 66 archive entries. **Not met:** single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/00-baseline/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 0 retries. |
| A | Lost responses without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/01-lost-reply/): 16/66 clicks, 14 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/01-lost-reply/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 46 retries. |
| B | Missing notices without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/02-broker-outage/): 66/66 clicks, 60 reports, 16 charges, 16 archive entries. **Not met:** single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/02-broker-outage/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 0 retries. |
| C | Repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/03-duplicate-events/): 66/66 clicks, 60 reports, 116 charges, 116 archive entries. **Not met:** single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/03-duplicate-events/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 0 retries. |
| A → B | Lost responses; missing notices without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/04-lost-reply-then-broker-outage/): 16/66 clicks, 14 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/04-lost-reply-then-broker-outage/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 46 retries. |
| A → C | Lost responses; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/05-lost-reply-then-duplicate-events/): 16/66 clicks, 14 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/05-lost-reply-then-duplicate-events/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 46 retries. |
| B → A | Lost responses; missing notices without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/06-broker-outage-then-lost-reply/): 32/66 clicks, 29 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/06-broker-outage-then-lost-reply/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 31 retries. |
| B → C | Missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/07-broker-outage-then-duplicate-events/): 66/66 clicks, 60 reports, 16 charges, 16 archive entries. **Not met:** single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/07-broker-outage-then-duplicate-events/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 0 retries. |
| C → A | Lost responses; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/08-duplicate-events-then-lost-reply/): 32/66 clicks, 29 reports, 48 charges, 48 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/08-duplicate-events-then-lost-reply/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 31 retries. |
| C → B | Missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/09-duplicate-events-then-broker-outage/): 66/66 clicks, 60 reports, 48 charges, 48 archive entries. **Not met:** single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/09-duplicate-events-then-broker-outage/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 0 retries. |
| A → B → C | Lost responses; missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/10-lost-reply-then-broker-outage-then-duplicate-events/): 16/66 clicks, 14 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/10-lost-reply-then-broker-outage-then-duplicate-events/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 46 retries. |
| A → C → B | Lost responses; missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/11-lost-reply-then-duplicate-events-then-broker-outage/): 16/66 clicks, 14 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/11-lost-reply-then-duplicate-events-then-broker-outage/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 46 retries. |
| B → A → C | Lost responses; missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/12-broker-outage-then-lost-reply-then-duplicate-events/): 32/66 clicks, 29 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/12-broker-outage-then-lost-reply-then-duplicate-events/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 31 retries. |
| B → C → A | Lost responses; missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/13-broker-outage-then-duplicate-events-then-lost-reply/): 49/66 clicks, 44 reports, 16 charges, 16 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/13-broker-outage-then-duplicate-events-then-lost-reply/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 16 retries. |
| C → A → B | Lost responses; missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/14-duplicate-events-then-lost-reply-then-broker-outage/): 32/66 clicks, 29 reports, 48 charges, 48 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/14-duplicate-events-then-lost-reply-then-broker-outage/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 31 retries. |
| C → B → A | Lost responses; missing notices; repeat effects without protections. | [Evidence](submission_evidence/use_case_5/09-matrix-unprotected/15-duplicate-events-then-broker-outage-then-lost-reply/): 49/66 clicks, 44 reports, 48 charges, 48 archive entries. **Not met:** response, single coordinated save, single committed result, charge and settlement, archive. | [Evidence](submission_evidence/use_case_5/10-matrix-protected/15-duplicate-events-then-broker-outage-then-lost-reply/): 66/66 on time, 60 coordinated saves and exactly one report, settled charge and archive entry per ID. **Met.** 16 retries. |

Across the matrix, the unprotected configuration had 420 dependency errors and only five schedules with all 66 responses. Even those five failed a data requirement. The protected configuration completed all 66 clicks in every schedule. Starting A at 5, 10 or 15 seconds produced 46, 31 or 16 retries respectively. I checked completed status and elapsed time for each click, successful transactions with both records present, the purchase ID behind each stored report, charge and archive entry, and time from the first click to the applied usage effect.

### Single-fault checks and additional runs

Each command link opens the exact invocation and each result link opens the run’s saved summary.

| Comparison | Commands | What I observed |
| --- | --- | --- |
| Healthy repeat clicks | [Baseline command](submission_evidence/use_case_5/01-healthy-baseline/config.json) · [Idempotency command](submission_evidence/use_case_5/02-healthy-idempotency/config.json) | Both returned 66 reports. Worker starts went from 66 to 60, and duplicate charge effects went from six to zero. [Baseline](submission_evidence/use_case_5/01-healthy-baseline/summary.json) · [Idempotency](submission_evidence/use_case_5/02-healthy-idempotency/summary.json) |
| Duplicate delivery | [Inbox off command](submission_evidence/use_case_5/03-duplicate-events-inbox-off/config.json) · [Inbox on command](submission_evidence/use_case_5/04-duplicate-events-inbox-on/config.json) | Both returned 66 reports and started 60 computations. Duplicate charge effects fell from 46 to zero. [Off](submission_evidence/use_case_5/03-duplicate-events-inbox-off/summary.json) · [On](submission_evidence/use_case_5/04-duplicate-events-inbox-on/summary.json) |
| Broker outage | [Outbox off command](submission_evidence/use_case_5/05-broker-outage-outbox-off/config.json) · [Outbox on command](submission_evidence/use_case_5/06-broker-outage-outbox-on/config.json) | Both stored 60 reports. Charges and archive entries each increased from 14 to 60. [Off](submission_evidence/use_case_5/05-broker-outage-outbox-off/summary.json) · [On](submission_evidence/use_case_5/06-broker-outage-outbox-on/summary.json) |
| Lost reply | [Retry off command](submission_evidence/use_case_5/07-lost-reply-retry-off/config.json) · [Retry on command](submission_evidence/use_case_5/08-lost-reply-retry-on/config.json) | Completions rose from 16/66 to 66/66. Worker starts rose from 60 to 106, with 46 retries. [Off](submission_evidence/use_case_5/07-lost-reply-retry-off/summary.json) · [On](submission_evidence/use_case_5/08-lost-reply-retry-on/summary.json) |
| Three storage variants | [SAGA command](submission_evidence/use_case_5/14-storage-atomic-commit-saga/config.json) · [ACK_ONE command](submission_evidence/use_case_5/15-storage-write-ack/config.json) · [CLIENT_AWARE command](submission_evidence/use_case_5/16-storage-request-routing/config.json) | Healthy transaction outcomes and RPC counts are in Section 2. |
| Request transport and surge | [Streamed requests command](submission_evidence/use_case_5/17-streamed-requests/config.json) · [Surge command](submission_evidence/use_case_5/18-direct-requests-surge/config.json) | Response counts and latency are in Section 3. |
| Replay | [Replay command](submission_evidence/use_case_5/19-stream-replay/config.json) | The independent replay reader created zero new purchases or charges. |

## 6. Protection order

My selected flags were `--mitigation deadline --mitigation idempotency --mitigation retry`. The first flag is outermost. The deadline applies from the click’s arrival and wraps idempotency and retry. The idempotency layer can share an in-progress computation or reuse a finished result. Retry wraps the worker call and can start more attempts while the original eight-second budget is still running. This configuration has no queue middleware, so retry backoff uses caller time without holding an application queue-middleware slot. The original deadline can expire while waiting for a reply or retry backoff.

I swapped the first two flags to `--mitigation idempotency --mitigation deadline --mitigation retry`. That lets repeat clicks join or reuse work before the inner deadline is entered. Repeat clicks that join shared work wait for that result; they do not each create an inner deadline invocation. The original purchase still enters a deadline that wraps its retries.

| Schedule | Reordered command and result | Deadline entries, original → reordered | Worker starts / retries in both | Completed on time in both |
| --- | --- | ---: | ---: | ---: |
| A→B (04) | [Command](submission_evidence/use_case_5/11-reordered-pair/config.json) · [Observations](submission_evidence/use_case_5/11-reordered-pair/observations.jsonl) | 66 → 60 | 106 / 46 | 66/66 |
| A→B→C (10) | [Command](submission_evidence/use_case_5/12-reordered-triple-lost-reply-first/config.json) · [Observations](submission_evidence/use_case_5/12-reordered-triple-lost-reply-first/observations.jsonl) | 66 → 60 | 106 / 46 | 66/66 |
| B→C→A (13) | [Command](submission_evidence/use_case_5/13-reordered-triple-lost-reply-last/config.json) · [Observations](submission_evidence/use_case_5/13-reordered-triple-lost-reply-last/observations.jsonl) | 66 → 60 | 76 / 16 | 66/66 |

The maximum observed elapsed time in all six runs was 1.278 s. Swapping the order changed which clicks entered deadline protection without changing the observed maximum or worker attempts. I kept deadline first so each click enters with its own budget. These schedules did not force a difference near the deadline.

## 7. Recovery and streaming investigation

**Independent readers.** In the [outbox-on event log](submission_evidence/use_case_5/06-broker-outage-outbox-on/events.jsonl), I found 60 distinct committed completion IDs. The archive reader applied each ID exactly once and the usage reader did the same. A publish record shows a handoff attempt or acceptance depending on the event. To verify the business outcome, I counted applied events by reader and compared them with the committed IDs and saved views. With the outbox disabled, the caller still received all reports while 46 charges and 46 archive entries were missing. The outbox preserves publication work across the broker interruption. The inbox handles repeated delivery when a reader receives the same identity again.

**Retention and replay.** I enabled `--replay on` in the [healthy replay experiment](submission_evidence/use_case_5/19-stream-replay/summary.json). The simulator reported a complete replay source, eight records in the rebuilt memory view, and zero new requests. I compared the final SQLite purchase IDs and charge mapping with the protected baseline. Both had the same 60 purchase IDs and exactly one charge per ID. This replay exercised the separate `replay-memory` reader. Replay through the live usage reader remains untested.

These results illustrate the resilience reading’s distinction between retries and idempotency, and the streaming outline’s distinction between retained records and independent readers. One lost worker reply can justify another computation, while a repeated completion should leave the usage view unchanged. In a deployed system, durability and replay behavior would also depend on the broker, reader offsets, and the transaction boundaries of the real state stores.

## 8. Recommendation and limitations

I recommend four AI workers, direct request delivery, streamed completion events for archive and usage, the baseline storage choices, and `deadline → idempotency → retry` with inbox and outbox enabled. Use the protected matrix command in Section 5 for reproduction. To check only its healthy configuration, run:

```bash
python distributed_ai_lab.py run \
  --use-case 5 --requests 60 --rate 3 --duration 60s --runners 4 \
  --messaging-streaming STREAM --messaging-use events \
  --event-use archive --event-use usage \
  --mitigation deadline --mitigation idempotency --mitigation retry \
  --deadline 8s --max-attempts 3 --inbox on --outbox on
```

The recommended configuration met the tracked Case 5 requirements in all 16 assessed schedules. The cost of recovery was visible when lost replies started at five seconds: 106 worker starts served 60 logical purchases. Streaming requests could make sense for work with a longer caller budget and a need to buffer a short burst. In this tested configuration it timed out two callers under normal demand. I measured storage variants only with healthy storage, and the replay test used a separate memory view. The protected matrix provides evidence for the specified simulated faults and workload.

## 9. Individual contribution and sources

I ran the Case 5 experiments in WSL, changed one setting at a time in the targeted comparisons, and ran both fault matrices. I used the saved click observations, transaction and reader events, and SQLite or JSON state to distinguish caller completion from purchase and charge correctness. Counting by purchase ID was important because aggregate totals can hide a missing charge on one purchase and a duplicate charge on another.

- [Instructor’s Case 5 requirements](use_cases/use_case_5.md)
- [Final project instructions](README.md)
- [Lab reference for storage, messaging, and protections](LAB_REFERENCE.md)
- [Project terminology and reading connections](TERMINOLOGY.md)
- [Case 5 experiment evidence](submission_evidence/use_case_5/)
