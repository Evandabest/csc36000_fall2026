# Individual report: use case 3 — AI wildlife labeling

**Report due: December 16, 2026, at 6:30 p.m.** Submit it on the main branch of your group's repository.

- Student name: Atif Tausif
- Group: [Group name]
- Setup checkout: `cc6a8bb90f7eac9e4e1132bd02c19644480956ab`
- Experiment checkout: [Record the output of `git rev-parse HEAD` before the first assessed run.]
- Final exam choice: [Choose one: individual presentation or 100-question multiple-choice quiz]

Presentations will be recorded for later evaluation.

## 1. My use case and its required outcomes

Alpha adds `bird` and Beta adds `wetland` to the same four photographs. A search for either label should find each photograph after recovery. The handler admits the request, an AI worker returns a fixed example, and the service writes and reads the photograph's labels. A separate archive reader records completed work. The simulation tests timing and data preservation on one machine. It cannot measure image recognition accuracy.

My case description and exact requirements are in `final_project/use_cases/use_case_3.md` in the supplied course repository. The project README there gives the shared workload, fault, recovery, and resource rules.

### Acceptance checks

All times are simulated. Measure from original submission, including any wait. Count a result only when it is fresh, acknowledged and on time. Use `observations.jsonl` to match each submission to its storage key and write acknowledgment.

| Required outcome | Schedule or probe | Status before testing | Evidence to inspect |
| --- | --- | --- | --- |
| 60/60 qualifying results within 15 seconds | Healthy | Not demonstrated | Per-submission outcome, elapsed time and acknowledgment |
| At least 57/60 qualifying results within 15 seconds. Every other submission must explicitly fail within 15 seconds. | All 15 fault schedules | Not demonstrated | Count all offered submissions, including refusals and late responses |
| Zero pending submissions at 60 seconds | Every schedule | Not demonstrated | Reconcile terminal outcomes against all 60 arrivals |
| Both labels exactly once on each of four photos on each of three nodes at 60 seconds | Every schedule, especially A | Not demonstrated | Match acknowledged additions to all 12 values in `summary.json` under `week06.shared_labels`. A merged read can differ from one writer's input. |
| One archive row for each unique generated completion ID at 60 seconds | Every schedule, especially B | Not demonstrated | Compare generated IDs with archive ID frequencies. Check missing, unexpected and repeated IDs separately. |

## 2. Storage and coordination decisions

These are candidates for testing. The design favors accepting independent additions during a split. In exchange, two departments may temporarily see different labels.

| Topic | Proposed setting | Reason and tradeoff |
| --- | --- | --- |
| Partitioning | `HASH_MOD` | Hash each photo key to an owner. Placement is simple, but adding nodes can move keys. |
| Request routing | `FORWARD` | Alpha enters at n0 and Beta at n2. Forwarding can require an extra hop across a broken link. |
| Leader replication | `MULTI_LEADER` | Let both sides accept additions. A single leader simplifies ordering but may be unreachable from one side. |
| Replication | `STATE` | Copy label state during repair. Sending the whole set is affordable for two labels but costs more as sets grow. |
| Write completion | `ACK_ONE` | One acknowledgment may keep isolated writes available. Until copying finishes, losing that node risks losing the only copy. A quorum needs two of three nodes. |
| Conflict resolution | `STATE_CRDT` | Merge by set union. Either arrival order yields the same two labels and repeating an addition leaves the set unchanged. Replacement can erase an earlier label. This design assumes additions only. |
| Processing guarantees and resume | `AT_LEAST_ONCE`, `LOG` | Resume an uncertain storage step from the log. Repeated additions are safe under union. Archive effects need their own duplicate check. |
| Session models | `NO_SESSION` | Accept temporarily stale reads. The case requires convergence by 60 seconds and does not require immediate visibility across departments. |
| Leader election | `RAFT_STYLE` | Keep the default coordinator selection at setup and topology changes. Election alone cannot merge competing values. |
| Atomic commit | `SINGLE_KEY_ONLY` | Each addition changes one photo. This workflow never exercises a two-key transaction, so it cannot establish atomicity between storage and the archive. |

For the split at 5 seconds, compare the candidate against three separate runs. Change only one setting in each run. Predict that `APP_RECONCILE` can lose a label even when writes succeed, `SINGLE_LEADER` can prevent isolated clients from reaching the writer, and `ACK_QUORUM` can prevent n2 from acknowledging writes. Check both acknowledgments and final sets. Earlier successful additions could hide later rejections.

## 3. Messaging and streaming

The candidate sends requests directly to workers and streams completion notices to the archive using `--event-use archive --inbox on`. The inbox checks event identity. Two independent completions for the same photo must both appear even if they added the same label.

| Configuration | Expected benefit | Risk to measure |
| --- | --- | --- |
| `STREAM` with `--messaging-use events` | Callers can finish before the archive reader catches up. Retained events allow replay. | Publication can succeed while processing is still pending. Check archive IDs at 60 seconds. |
| `DIRECT` | Simpler delivery with no broker backlog. | Callers wait for archive processing. Measure response time. |
| `STREAM` with `--messaging-use both` | Buffer requests while preserving the same archive path. | Handoff can fail, repeated requests can waste work and waiting can exhaust the caller's budget. |

Compare these paths with identical workload, capacity, protections and faults. For B alone, toggle only the inbox to isolate duplicate suppression. Keep the inbox enabled in all three matrices.

For a separate surge at 5 seconds, compare offered submissions, worker starts, waits, refusals, retries, timeouts and pending work against the matching healthy run. Include every additional arrival. The surge is outside the assessed case 3 schedules.

## 4. My three problems and predictions

| Problem | What happens and why it matters | CLI name | Prediction |
| --- | --- | --- | --- |
| A | A network partition isolates n2 from n0 and n1. The departments can create conflicting copies. | `network-split` | Local acknowledgments should continue and repair should combine both sets. |
| B | Duplicate publication delivers two copies with the same event ID. | `duplicate-events` | The inbox should suppress the second archive effect. With it off, expect repeated rows. |
| C | Slow preparation adds three seconds to tasks classified as `summarize`, holding computation slots longer. | `slow-documents` | Busy workers may refuse new work. A bounded queue may trade some refusals for longer response times. |

## 5. Experiments and evidence

Plan three matrices of 16 schedules each. Offer 60 submissions at 3 per second. Start faults in order at 5, 10 and 15 seconds as needed. They overlap until recovery at 25 seconds. Inspect final state at 60 seconds.

Hold capacity at four application workers, two AI workers with two computation slots each, three stream partitions and two consumers per group. Use a 12-place waiting queue when enabled, equivalent to four seconds of normal arrivals. Extra slots could reduce refusals but require more resources. More waiting space can increase latency.

Predictions below assume the candidate storage and inbox settings throughout. Expect both labels on all copies and one row per generated ID after recovery in every schedule. Without C, expect the response target with or without protections. With C, the main uncertainty is whether queuing keeps failures within the three allowed.

| Schedule | Prediction | Without protections: outcome and evidence | With protections: outcome and evidence |
| --- | --- | --- | --- |
| No problem | 60 timely acknowledgments with either chain. Little waiting. | Pending | Pending |
| A | Temporary divergence, then repair. The queue should have little effect. | Pending | Pending |
| B | Repeated deliveries but no duplicate rows with either chain. | Pending | Pending |
| C | Most exposure to slow work. Expect more refusals without the queue and more waiting with it. | Pending | Pending |
| A→B | The split begins first. The inbox should suppress duplicates even while n2 is isolated. | Pending | Pending |
| B→A | More publications exposed to duplication than A→B. Less time isolated. | Pending | Pending |
| A→C | Slow work starts at 10 seconds. Queuing may delay writes until after repair. | Pending | Pending |
| C→A | Earlier slowdown should cause more contention than A→C. Waiting may shorten exposure to the split. | Pending | Pending |
| B→C | Early duplicate traffic should affect the reader. Later slow work should drive worker refusals. | Pending | Pending |
| C→B | Earlier slow work should increase waiting. Delayed completions may encounter B. | Pending | Pending |
| A→B→C | Late slowdown should cause less contention than C first. Expect repair and inbox suppression. | Pending | Pending |
| A→C→B | Waiting may push completions into the late duplicate window during the split. | Pending | Pending |
| B→A→C | Early duplicates and a late slowdown. Expect less queue pressure than B→C→A. | Pending | Pending |
| B→C→A | Slow work may delay some acknowledgments until the short split ends. Early duplicates should be suppressed. | Pending | Pending |
| C→A→B | Early contention may reduce successful writes during isolation. Later duplicates should leave one row per ID. | Pending | Pending |
| C→B→A | Early contention should resemble C→A→B. More completions may encounter duplicates and fewer writes may encounter isolation. | Pending | Pending |

[Show exact commands and relative links to your case's complete evidence folders for the baseline, both matrices, essential single-problem checks, and any additional probes. Each run saves the command and settings in `config.json`. For every conclusion, identify the recorded result that supports it. Explain failures, pending work, and unexpected results. Do not count only successful requests.]

## 6. Protection order

Use `--deadline 15s --queue-limit 12` throughout. First omit request mitigations. Then compare these orders, especially for A→C, A→B→C and C→B→A.

1. `--mitigation deadline --mitigation queue` starts the timer before admission. A caller can time out while waiting.
2. `--mitigation queue --mitigation deadline` checks the remaining budget after admission. The [engine](lab/engine.py) subtracts time since arrival, so waiting never grants a fresh 15 seconds. A request held too long could already be late when checked.

Expect similar outcomes if waits stay short. Compare queue waits, peak occupancy, worker starts, refusals and caller times. A free application slot does not guarantee space on the selected AI worker. Neither chain enables retries or a separate attempt timeout.

## 7. Recovery and streaming investigation

Vary partition count from one to three with two consumers fixed. Compare partition assignments, reader activity and backlog to see whether keys distribute work evenly. Then vary retention with replay enabled and compare against a matching run without replay. Check which IDs remain available and whether processing them again changes archive counts. Inspect all 12 photo copies independently of archive recovery.

## 8. Recommendation and limitations

[Provide the final command or configuration and explain the tradeoffs. State whether every fixed requirement is met, not met, or not demonstrated. Describe unresolved problems and when another configuration might be preferable. Label all measured times as simulated.]

## 9. Individual contribution and sources

[Explain what you personally ran, observed, and analyzed. Cite readings and link the evidence in your case's `submission_evidence/use_case_3/` folder. Commit your report and complete evidence folder to your group repository's main branch.]
