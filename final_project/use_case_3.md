# Individual report: use case 3 — AI wildlife labeling

**Report due: December 16, 2026, at 6:30 p.m.** Submit it on the main branch of your group's repository.

- Student name: Atif Tausif
- Group: [Group name]
- Setup checkout: `cc6a8bb90f7eac9e4e1132bd02c19644480956ab`
- Matrix checkout: `5284b5e41efe31357edac8eb1464870fd3e4799c`
- Additional investigations checkout: `41afed2edc29f1abda6cc9cca39c11aa7d00328e`
- Final exam choice: [Choose one: individual presentation or 100-question multiple-choice quiz]

Presentations will be recorded for later evaluation.

## 1. My use case and its required outcomes

Alpha adds `bird` and Beta adds `wetland` to the same four photographs. A search for either label should find each photograph after recovery. The handler admits the request, an AI worker returns a fixed example, and the service writes and reads the photograph's labels. A separate archive reader records completed work. The simulation tests timing and data preservation on one machine. It cannot measure image recognition accuracy.

My case description and exact requirements are in `final_project/use_cases/use_case_3.md` in the supplied course repository. The project README there gives the shared workload, fault, recovery, and resource rules.

### Acceptance checks

All times are simulated. Measure from original submission, including any wait. Count a result only when it is fresh, acknowledged and on time. Use `observations.jsonl` to match each submission to its storage key and write acknowledgment.

| Required outcome | Schedule or probe | Revised matrix verdict | Verified evidence |
| --- | --- | --- | --- |
| 60/60 qualifying results within 15 seconds | Healthy | Met | [Baseline observations](submission_evidence/use_case_3/matrix-retry-20/00-baseline/observations.jsonl) show 60 qualifying results. Maximum time was 0.419034 s. |
| At least 57/60 qualifying results within 15 seconds. Every other submission must explicitly fail within 15 seconds. | All 15 fault schedules | Met | [All fault schedules](submission_evidence/use_case_3/matrix-retry-20/matrix.json) had 59 or 60 qualifying results. The seven overloads took at most 10.306204 s. |
| Zero pending submissions at 60 seconds | Every schedule | Met | All 960 submissions across the 16 runs reached a terminal outcome. |
| Both labels exactly once on each of four photos on each of three nodes at 60 seconds | Every schedule, especially A | Met | All 192 node/photo checks passed in `summary.json` under `week06.shared_labels`. Each run had an acknowledged addition from both departments for every photo. |
| One archive row for each unique generated completion ID at 60 seconds | Every schedule, especially B | Met | 953 generated completions across runs matched 953 rows. Zero missing, unexpected or repeated IDs within any run. |

### How the revised design was verified

[Section 5](#5-experiments-and-evidence) links each schedule to its run. The verdict applies to the revised chain only. For each run, the 60 distinct submission numbers in `observations.jsonl` account for every arrival. Subtracting arrival from finish time includes time spent waiting and retrying. The longest caller time was 12.049231 seconds. Seven schedules had one explicit overload each, always submission 51 in this fixed workload. For example, the [slow-document observations](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/observations.jsonl) show that submission arriving at 17 seconds and failing after three attempts at 27.306204 seconds.

For each run, the unique `result_committed` and `event_published` IDs in `events.jsonl` matched the completed requests. Each ID appeared once in the archive, checked against the event IDs inside the SQLite `state` rows for reader `archive`. The inbox suppressed 344 repeats across the revised runs. IDs recur across independent simulations, so each comparison used only one run's records.

Faults cleared at 25 seconds. The [split summary](submission_evidence/use_case_3/matrix-retry-20/01-network-split/summary.json) and the other final snapshots establish that both labels were present by 60 seconds. They do not identify the first instant all copies agreed.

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

### Request delivery and completion notices

The comparison uses deadline → queue → retry with 20 waiting places. Each link gives the number of timely, acknowledged results out of 60 and the maximum caller time in simulated seconds. The two events-only reference runs come from the revised matrix. The simulator code was unchanged between checkouts.

| Request path | Archive path | Healthy | Slow documents at 5 s | Failure outcomes under slowdown |
| --- | --- | --- | --- | --- |
| Direct | Stream | [60 · 0.419 s](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) | [59 · 12.049 s](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/) | 1 overload |
| Direct | Direct | [60 · 0.439 s](submission_evidence/use_case_3/run-direct/) | [58 · 11.813 s](submission_evidence/use_case_3/run-direct-slow/) | 2 overloads |
| Stream | Stream | [60 · 4.437 s](submission_evidence/use_case_3/run-both/) | [41 · 15.000 s](submission_evidence/use_case_3/run-both-slow/) | 19 timeouts |

Direct delivery of both steps avoids a broker, but the caller waits for the archive. Streaming only completions shortened the healthy maximum by 0.020 seconds. In the slowdown, each direct request path queued 40 submissions at the application gate, with 18 waiting at peak. Streaming the requests moved waiting ahead of the gate. Only 41 jobs reached the handler's protections and 19 expired before execution. All six runs finished with zero pending submissions.

Keep the request path direct. A busy partition can delay later jobs because a consumer stays occupied while handling work. A failed broker handoff happens before worker retry begins. A lost reply can leave the caller uncertain even after work ran. Resubmitting could repeat computation. Set union tolerates the same label twice, while the inbox suppresses repeated delivery of a completion ID. A new completion ID is separate work. The [messaging reference](LAB_REFERENCE.md) describes these handoff limits.

### Unusual demand

The [surge exploration](submission_evidence/use_case_3/run-surge/) added two requests at each of 45 arrivals from 5 seconds onward. Compared with the [healthy baseline](submission_evidence/use_case_3/matrix-retry-20/00-baseline/), offered work rose from 60 to 150 and worker starts rose from 60 to 150. The `queued` events in `events.jsonl` identify 63 distinct waiting submissions, up from zero. At most two waited at once. Peak active computations rose from two to four. All 150 received acknowledged results within 0.540 seconds. Neither run had refusals, retries, timeouts or pending work. The queue absorbed brief bursts with normal service times. Slow documents held slots much longer, even at the base arrival rate. Surge is outside the assessed case 3 menu.

## 4. My three problems and predictions

| Problem | What happens and why it matters | CLI name | Prediction |
| --- | --- | --- | --- |
| A | A network partition isolates n2 from n0 and n1. The departments can create conflicting copies. | `network-split` | Local acknowledgments should continue and repair should combine both sets. |
| B | Duplicate publication delivers two copies with the same event ID. | `duplicate-events` | The inbox should suppress the second archive effect. With it off, expect repeated rows. |
| C | Slow preparation adds three seconds to tasks classified as `summarize`, holding computation slots longer. | `slow-documents` | Busy workers may refuse new work. A bounded queue may trade some refusals for longer response times. |

## 5. Experiments and evidence

The three planned matrices and one follow-up each contain 16 schedules. Offer 60 submissions at 3 per second. Start faults in order at 5, 10 and 15 seconds as needed. They overlap until recovery at 25 seconds. Inspect final state at 60 seconds.

Hold capacity at four application workers, two AI workers with two computation slots each, three stream partitions and two consumers per group. Use a 12-place waiting queue in the original protection comparison, equivalent to four seconds of normal arrivals. Extra slots could reduce refusals but require more resources. More waiting space can increase latency.

Predictions below assume the candidate storage and inbox settings throughout. Expect both labels on all copies and one row per generated ID after recovery in every schedule. Without C, expect the response target with or without protections. With C, the main uncertainty is whether queuing keeps failures within the three allowed.

### Schedule results

Cells link to the complete run and show timely, fresh, acknowledged results out of 60. **Bold counts missed the target.** The last column gives the longest caller time in the revised run, including failures. D means deadline, Q means queue and R means retry. Only the revised chain uses 20 waiting places.

| Schedule | Prediction | None | D→Q | Q→D | D→Q→R | Revised max (s) | Revised overloads | Revised archive rows / IDs | Revised verdict |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| No problem | 60 timely acknowledgments with either chain. Little waiting. | [60](submission_evidence/use_case_3/matrix-unprotected/00-baseline/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/00-baseline/) | [60](submission_evidence/use_case_3/matrix-queue-deadline/00-baseline/) | [60](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) | 0.419034 | 0 | 60 / 60 | Met |
| A | Temporary divergence, then repair. The queue should have little effect. | [60](submission_evidence/use_case_3/matrix-unprotected/01-network-split/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/01-network-split/) | [60](submission_evidence/use_case_3/matrix-queue-deadline/01-network-split/) | [60](submission_evidence/use_case_3/matrix-retry-20/01-network-split/) | 0.419034 | 0 | 60 / 60 | Met |
| B | Repeated deliveries but no duplicate rows with either chain. | [60](submission_evidence/use_case_3/matrix-unprotected/02-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/02-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-queue-deadline/02-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-retry-20/02-duplicate-events/) | 0.419034 | 0 | 60 / 60 | Met |
| C | Most exposure to slow work. Expect more refusals without the queue and more waiting with it. | **[41](submission_evidence/use_case_3/matrix-unprotected/03-slow-documents/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/03-slow-documents/)** | **[44](submission_evidence/use_case_3/matrix-queue-deadline/03-slow-documents/)** | [59](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/) | 12.049231 | 1 | 59 / 59 | Met |
| A→B | The split begins first. The inbox should suppress duplicates even while n2 is isolated. | [60](submission_evidence/use_case_3/matrix-unprotected/04-network-split-then-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/04-network-split-then-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-queue-deadline/04-network-split-then-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-retry-20/04-network-split-then-duplicate-events/) | 0.419034 | 0 | 60 / 60 | Met |
| B→A | More publications exposed to duplication than A→B. Less time isolated. | [60](submission_evidence/use_case_3/matrix-unprotected/06-duplicate-events-then-network-split/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/06-duplicate-events-then-network-split/) | [60](submission_evidence/use_case_3/matrix-queue-deadline/06-duplicate-events-then-network-split/) | [60](submission_evidence/use_case_3/matrix-retry-20/06-duplicate-events-then-network-split/) | 0.419034 | 0 | 60 / 60 | Met |
| A→C | Slow work starts at 10 seconds. Queuing may delay writes until after repair. | **[45](submission_evidence/use_case_3/matrix-unprotected/05-network-split-then-slow-documents/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/05-network-split-then-slow-documents/)** | **[51](submission_evidence/use_case_3/matrix-queue-deadline/05-network-split-then-slow-documents/)** | [60](submission_evidence/use_case_3/matrix-retry-20/05-network-split-then-slow-documents/) | 9.615506 | 0 | 60 / 60 | Met |
| C→A | Earlier slowdown should cause more contention than A→C. Waiting may shorten exposure to the split. | **[41](submission_evidence/use_case_3/matrix-unprotected/08-slow-documents-then-network-split/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/08-slow-documents-then-network-split/)** | **[44](submission_evidence/use_case_3/matrix-queue-deadline/08-slow-documents-then-network-split/)** | [59](submission_evidence/use_case_3/matrix-retry-20/08-slow-documents-then-network-split/) | 12.049231 | 1 | 59 / 59 | Met |
| B→C | Early duplicate traffic should affect the reader. Later slow work should drive worker refusals. | **[45](submission_evidence/use_case_3/matrix-unprotected/07-duplicate-events-then-slow-documents/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/07-duplicate-events-then-slow-documents/)** | **[51](submission_evidence/use_case_3/matrix-queue-deadline/07-duplicate-events-then-slow-documents/)** | [60](submission_evidence/use_case_3/matrix-retry-20/07-duplicate-events-then-slow-documents/) | 9.615506 | 0 | 60 / 60 | Met |
| C→B | Earlier slow work should increase waiting. Delayed completions may encounter B. | **[41](submission_evidence/use_case_3/matrix-unprotected/09-slow-documents-then-duplicate-events/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/09-slow-documents-then-duplicate-events/)** | **[44](submission_evidence/use_case_3/matrix-queue-deadline/09-slow-documents-then-duplicate-events/)** | [59](submission_evidence/use_case_3/matrix-retry-20/09-slow-documents-then-duplicate-events/) | 12.049231 | 1 | 59 / 59 | Met |
| A→B→C | Late slowdown should cause less contention than C first. Expect repair and inbox suppression. | **[53](submission_evidence/use_case_3/matrix-unprotected/10-network-split-then-duplicate-events-then-slow-documents/)** | [57](submission_evidence/use_case_3/matrix-deadline-queue/10-network-split-then-duplicate-events-then-slow-documents/) | [57](submission_evidence/use_case_3/matrix-queue-deadline/10-network-split-then-duplicate-events-then-slow-documents/) | [59](submission_evidence/use_case_3/matrix-retry-20/10-network-split-then-duplicate-events-then-slow-documents/) | 5.106303 | 1 | 59 / 59 | Met |
| A→C→B | Waiting may push completions into the late duplicate window during the split. | **[45](submission_evidence/use_case_3/matrix-unprotected/11-network-split-then-slow-documents-then-duplicate-events/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/11-network-split-then-slow-documents-then-duplicate-events/)** | **[51](submission_evidence/use_case_3/matrix-queue-deadline/11-network-split-then-slow-documents-then-duplicate-events/)** | [60](submission_evidence/use_case_3/matrix-retry-20/11-network-split-then-slow-documents-then-duplicate-events/) | 9.615506 | 0 | 60 / 60 | Met |
| B→A→C | Early duplicates and a late slowdown. Expect less queue pressure than B→C→A. | **[53](submission_evidence/use_case_3/matrix-unprotected/12-duplicate-events-then-network-split-then-slow-documents/)** | [57](submission_evidence/use_case_3/matrix-deadline-queue/12-duplicate-events-then-network-split-then-slow-documents/) | [57](submission_evidence/use_case_3/matrix-queue-deadline/12-duplicate-events-then-network-split-then-slow-documents/) | [59](submission_evidence/use_case_3/matrix-retry-20/12-duplicate-events-then-network-split-then-slow-documents/) | 5.106303 | 1 | 59 / 59 | Met |
| B→C→A | Slow work may delay some acknowledgments until the short split ends. Early duplicates should be suppressed. | **[45](submission_evidence/use_case_3/matrix-unprotected/13-duplicate-events-then-slow-documents-then-network-split/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/13-duplicate-events-then-slow-documents-then-network-split/)** | **[51](submission_evidence/use_case_3/matrix-queue-deadline/13-duplicate-events-then-slow-documents-then-network-split/)** | [60](submission_evidence/use_case_3/matrix-retry-20/13-duplicate-events-then-slow-documents-then-network-split/) | 9.615506 | 0 | 60 / 60 | Met |
| C→A→B | Early contention may reduce successful writes during isolation. Later duplicates should leave one row per ID. | **[41](submission_evidence/use_case_3/matrix-unprotected/14-slow-documents-then-network-split-then-duplicate-events/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/14-slow-documents-then-network-split-then-duplicate-events/)** | **[44](submission_evidence/use_case_3/matrix-queue-deadline/14-slow-documents-then-network-split-then-duplicate-events/)** | [59](submission_evidence/use_case_3/matrix-retry-20/14-slow-documents-then-network-split-then-duplicate-events/) | 12.049231 | 1 | 59 / 59 | Met |
| C→B→A | Early contention should resemble C→A→B. More completions may encounter duplicates and fewer writes may encounter isolation. | **[41](submission_evidence/use_case_3/matrix-unprotected/15-slow-documents-then-duplicate-events-then-network-split/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/15-slow-documents-then-duplicate-events-then-network-split/)** | **[44](submission_evidence/use_case_3/matrix-queue-deadline/15-slow-documents-then-duplicate-events-then-network-split/)** | [59](submission_evidence/use_case_3/matrix-retry-20/15-slow-documents-then-duplicate-events-then-network-split/) | 12.049231 | 1 | 59 / 59 | Met |

All 64 matrix runs ended with zero pending requests. Every result outside the success count was an explicit overload within 15 seconds. Each run had both labels exactly once in all 12 node/photo combinations. For every run the unique completion IDs in the SQLite events table matched the completed requests and the archive had exactly one row per ID. A failed submission produced no completion to archive. These checks use `observations.jsonl`, `summary.json` and `state.sqlite3` in each linked folder.

The [unprotected matrix](submission_evidence/use_case_3/matrix-unprotected/matrix.json) met all requirements in 5/16 schedules. [Deadline first](submission_evidence/use_case_3/matrix-deadline-queue/matrix.json) and [queue first](submission_evidence/use_case_3/matrix-queue-deadline/matrix.json) each passed 7/16. The [revised matrix](submission_evidence/use_case_3/matrix-retry-20/matrix.json) passed 16/16. With C starting at 5 seconds, the original queue improved the count from 41 to 44. With C starting at 10 seconds it improved from 45 to 51, and at 15 seconds from 53 to 57. Across those groups, the position of C predicted success counts better than the order of A and B.

### Individual comparisons

Each link contains the command in `config.json` and the full evidence. The split comparisons use set union, multiple leaders and one acknowledgment unless the row specifies a change.

| Probe | Timely acknowledged / 60 | Copies with both labels / 12 | Archive rows / unique IDs |
| --- | ---: | ---: | ---: |
| [Replacement, healthy](submission_evidence/use_case_3/run-replacement-healthy/) | 60 | 0 | 60 / 60 |
| [Replacement, A](submission_evidence/use_case_3/run-replacement-split/) | 60 | 0 | 60 / 60 |
| [Set union, A](submission_evidence/use_case_3/run-merge-split/) | 60 | 12 | 60 / 60 |
| [Single leader, A](submission_evidence/use_case_3/run-single-split/) | 39 | 12 | 60 / 60 |
| [Quorum, A](submission_evidence/use_case_3/run-quorum-split/) | 39 | 12 | 60 / 60 |
| [Inbox off, B](submission_evidence/use_case_3/run-inbox-off/) | 60 | 12 | 105 / 60 |
| [Inbox on, B](submission_evidence/use_case_3/run-inbox-on/) | 60 | 12 | 60 / 60 |
| [Retry with 12 waiting places, C](submission_evidence/use_case_3/run-retry-slow/) | 54 | 12 | 54 / 54 |
| [Retry with 20 waiting places, C](submission_evidence/use_case_3/run-retry-20-slow/) | 59 | 12 | 59 / 59 |

Replacement left only `bird` in every copy even without a split. With set union, all copies retained both labels during the final check. Single-leader and quorum runs each reported 60 completions but only 39 acknowledged writes. Final labels alone would have hidden those 21 failures. In the duplicate test the inbox suppressed 45 repeats, preserving the same 60 distinct IDs.

### Reproduction

These PowerShell commands run from the repository root. Use a fresh output location when repeating a run. The simulator refuses to overwrite existing evidence.

```powershell
$py='.\.venv\Scripts\python.exe'
$lab='final_project/distributed_ai_lab.py'
$dest='final_project/submission_evidence/use_case_3'
$base='--use-case 3 --requests 60 --duration 60s --recover-at 25s --event-use archive --messaging-streaming STREAM --messaging-use events'.Split(' ')
$merge='--conflicts STATE_CRDT --inbox on'.Split(' ')
$split='--fault network-split@5s'.Split(' ')
& $py $lab run @base --inbox on --output "$dest/run-replacement-healthy"
if ($LASTEXITCODE) {exit 1}
& $py $lab run @base --inbox on @split --output "$dest/run-replacement-split"
& $py $lab run @base @merge @split --output "$dest/run-merge-split"
& $py $lab run @base @merge @split --leader-replication SINGLE_LEADER --output "$dest/run-single-split"
& $py $lab run @base @merge @split --write-completion ACK_QUORUM --output "$dest/run-quorum-split"
& $py $lab run @base --conflicts STATE_CRDT --inbox off --fault duplicate-events@5s --output "$dest/run-inbox-off"
& $py $lab run @base @merge --fault duplicate-events@5s --output "$dest/run-inbox-on"
$design='--leader-replication MULTI_LEADER --write-completion ACK_ONE --deadline 15s --queue-limit 12 --problems network-split duplicate-events slow-documents'.Split(' ')
& $py $lab matrix @base @merge @design --output "$dest/matrix-unprotected"
if ($LASTEXITCODE) {exit 1}
& $py $lab matrix @base @merge @design --mitigation deadline --mitigation queue --output "$dest/matrix-deadline-queue"
if ($LASTEXITCODE) {exit 1}
& $py $lab matrix @base @merge @design --mitigation queue --mitigation deadline --output "$dest/matrix-queue-deadline"
$protected='--deadline 15s --queue-limit 12 --mitigation deadline --mitigation queue --mitigation retry'.Split(' ')
& $py $lab run @base @merge @protected --fault slow-documents@5s --output "$dest/run-retry-slow"
$revised='--deadline 15s --queue-limit 20 --mitigation deadline --mitigation queue --mitigation retry'.Split(' ')
& $py $lab run @base @merge @revised --fault slow-documents@5s --output "$dest/run-retry-20-slow"
& $py $lab matrix @base @merge @revised --problems network-split duplicate-events slow-documents --output "$dest/matrix-retry-20"
```

## 6. Protection order

The original comparison used `--deadline 15s --queue-limit 12`. First omit request mitigations. Then compare these orders, especially for A→C, A→B→C and C→B→A.

1. `--mitigation deadline --mitigation queue` starts the timer before admission. A caller can time out while waiting.
2. `--mitigation queue --mitigation deadline` checks the remaining budget after admission. The [engine](lab/engine.py) subtracts time since arrival, so waiting never grants a fresh 15 seconds. A request held too long could already be late when checked.

Both orders produced the same success counts and maximum caller times in all 16 schedules. For A→C, A→B→C and C→B→A respectively, peak waiting counts were 10, 6 and 11. Worker starts were 51, 57 and 44, with 9, 3 and 16 worker refusals. Neither order retried or reached the 15-second deadline. Both admitted up to four active requests, but the selected worker could still have both slots occupied.

### Follow-up after overload

Adding retry inside the queue lets a refused request try another worker while holding its admission slot through backoff. The outer deadline covers waiting and all attempts. With C alone, 19 retries increased successes from 44 to 54, but the queue filled and six submissions never entered retry. Increasing the waiting limit to 20 let all 60 enter, with 18 waiting at peak. The service made 85 attempts, including 25 retries, for 59 successes and one explicit overload. The maximum caller time rose from 7.125 seconds with D→Q to 12.049 seconds with the revised chain. This gain costs waiting space, more attempts and longer waits. The number of AI workers stayed at two.

## 7. Recovery and streaming investigation

### Keys, partitions and parallelism

The [stream implementation](../week06/messaging_streaming.py) assigns each partition to the consumer given by its partition number modulo the consumer count. Counts below come from grouping `events` in `state.sqlite3` by `partition_id`. For streams carrying both kinds of messages, only `job` records count as requests.

| Partitions / consumers | Key | Records per partition | Healthy, only notices streamed | Slow documents, requests and notices streamed |
| --- | --- | --- | --- | --- |
| 1 / 2 | Conversation | 60 | [60/60](submission_evidence/use_case_3/run-one-partition/) | [19/60](submission_evidence/use_case_3/run-both-one/) |
| 3 / 2 | Conversation | 15, 15, 30 | [60/60](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) | [41/60](submission_evidence/use_case_3/run-both-slow/) |
| 3 / 2 | Request | 22, 18, 20 | [60/60](submission_evidence/use_case_3/run-request-key/) | [45/60](submission_evidence/use_case_3/run-both-request/) |
| 3 / 3 | Request | 22, 18, 20 | [60/60](submission_evidence/use_case_3/run-three-consumers/) | [58/60](submission_evidence/use_case_3/run-both-three/) |

Compare rows within each column. All four healthy runs had a maximum caller time of 0.419034 seconds and zero final reader lag. With one partition only one consumer could handle jobs. During the slowdown, 41 callers timed out and 35 worker completions were late. With three conversation partitions and two consumers, partitions 0 and 2 sent 45 jobs to one consumer and 15 to the other. Request keys improved the split to 42 and 18 but can separate messages from one conversation. A third consumer gave each partition its own handler and reduced timeouts to two. This extra capacity helped streamed requests under load. The healthy archive alone showed no caller benefit from adding a consumer.

### Retention and replay

| Retention | Replay off | Replay on | Retained events at 60 s | Rebuilt conversation entries | Complete source |
| --- | --- | --- | ---: | ---: | --- |
| 120 s | [Control](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) | [Replay](submission_evidence/use_case_3/run-long-replay/) | 60 | 8 | Yes |
| 45 s | [Control](submission_evidence/use_case_3/run-short-control/) | [Replay](submission_evidence/use_case_3/run-short-replay/) | 16 | 8 | No |

At 45 seconds of retention, only completion IDs numbered 0044 through 0059 remained at the end. Both replay runs built eight latest conversation entries and generated zero new requests. The same view size hid the loss of 44 historical events. Replay rebuilds a separate memory view, so this test cannot establish that replay restores an archive. In all four runs, the live archive still contained the same 60 distinct completion IDs exactly once. Keep 120 seconds for the full simulated history at the cost of retaining more records.

Across the 14 additional probes, each archive ID matched one completed submission with no extras or omissions. All 12 photo copies held both labels, and no submissions or reader records remained pending at 60 seconds. The [inbox-off](submission_evidence/use_case_3/run-inbox-off/) and [inbox-on](submission_evidence/use_case_3/run-inbox-on/) comparisons in section 5 separately test duplicate delivery.

### Additional investigation commands

Run from the repository root using new output paths for repetitions. Section 5 contains the commands for the two matrix controls.

```powershell
$py='.\.venv\Scripts\python.exe'
$lab='final_project/distributed_ai_lab.py'
$dest='final_project/submission_evidence/use_case_3'
$common='--use-case 3 --requests 60 --duration 60s --recover-at 25s --event-use archive --conflicts STATE_CRDT --inbox on --deadline 15s --queue-limit 20 --mitigation deadline --mitigation queue --mitigation retry'.Split(' ')
$events='--messaging-streaming STREAM --messaging-use events'.Split(' ')
$both='--messaging-streaming STREAM --messaging-use both'.Split(' ')
$slow='--fault slow-documents@5s'.Split(' ')
& $py $lab run @common --messaging-streaming DIRECT --output "$dest/run-direct"
& $py $lab run @common @both --output "$dest/run-both"
& $py $lab run @common --messaging-streaming DIRECT @slow --output "$dest/run-direct-slow"
& $py $lab run @common @both @slow --output "$dest/run-both-slow"
& $py $lab run @common @events --fault surge@5s --exploratory --output "$dest/run-surge"
& $py $lab run @common @events --partitions 1 --output "$dest/run-one-partition"
& $py $lab run @common @events --event-key request --output "$dest/run-request-key"
& $py $lab run @common @events --event-key request --consumers 3 --output "$dest/run-three-consumers"
& $py $lab run @common @events --retention 120s --replay on --output "$dest/run-long-replay"
& $py $lab run @common @events --retention 45s --replay on --output "$dest/run-short-replay"
& $py $lab run @common @events --retention 45s --output "$dest/run-short-control"
& $py $lab run @common @both @slow --partitions 1 --output "$dest/run-both-one"
& $py $lab run @common @both @slow --event-key request --output "$dest/run-both-request"
& $py $lab run @common @both @slow --event-key request --consumers 3 --output "$dest/run-both-three"
```

## 8. Recommendation and limitations

[Provide the final command or configuration and explain the tradeoffs. State whether every fixed requirement is met, not met, or not demonstrated. Describe unresolved problems and when another configuration might be preferable. Label all measured times as simulated.]

## 9. Individual contribution and sources

[Explain what you personally ran, observed, and analyzed. Cite readings and link the evidence in your case's `submission_evidence/use_case_3/` folder. Commit your report and complete evidence folder to your group repository's main branch.]
