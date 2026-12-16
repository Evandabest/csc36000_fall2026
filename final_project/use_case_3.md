# Individual report: use case 3 — AI wildlife labeling

**Report due: December 16, 2026, at 6:30 p.m.** Submit it on the main branch of your group's repository.

- Student name: Atif Tausif
- Group: Atif Tausif, Evan Haque, Karl Savinsiky, Yasmin Guerra Flores
- Setup checkout: `cc6a8bb90f7eac9e4e1132bd02c19644480956ab`
- Matrix checkout: `5284b5e41efe31357edac8eb1464870fd3e4799c`
- Additional investigations checkout: `41afed2edc29f1abda6cc9cca39c11aa7d00328e`
- Final exam choice: Individual Presentation

Presentations will be recorded for later evaluation.

## 1. My use case and its required outcomes

Alpha adds `bird` and Beta adds `wetland` to the same four photographs. A search for either label should find each photograph after recovery. The handler admits the request, an AI worker returns a fixed example, and the service writes and reads the photograph's labels. A separate archive reader records completed work. The simulation tests timing and data preservation on one machine. It cannot measure image recognition accuracy.

My case description and exact requirements are in `final_project/use_cases/use_case_3.md` in the supplied course repository. The project README there gives the shared workload, fault, recovery, and resource rules.

### Acceptance checks

All times are simulated. Measure from original submission, including any wait. Count a result only when it is fresh, acknowledged and on time. Use `observations.jsonl` to match each submission to its storage key and write acknowledgment.

| Required outcome | Schedule or probe | Met / not met / not demonstrated | Evidence and explanation |
| --- | --- | --- | --- |
| 60/60 qualifying results within 15 seconds | Healthy | Met | [Baseline observations](submission_evidence/use_case_3/matrix-retry-20/00-baseline/observations.jsonl) show 60 qualifying results. Maximum time was 0.419034 s. |
| At least 57/60 qualifying results within 15 seconds. Every other submission must explicitly fail within 15 seconds. | All 15 fault schedules | Met | [All fault schedules](submission_evidence/use_case_3/matrix-retry-20/matrix.json) had 59 or 60 qualifying results. The seven overloads took at most 10.306204 s. |
| Zero pending submissions at 60 seconds | Every schedule | Met | All 960 submissions across the 16 runs reached a terminal outcome. |
| Both labels exactly once on each of four photos on each of three nodes at 60 seconds | Every schedule, especially A | Met | All 192 node/photo checks passed in `summary.json` under `week06.shared_labels`. Each run had an acknowledged addition from both departments for every photo. |
| One archive row for each unique generated completion ID at 60 seconds | Every schedule, especially B | Met | 953 generated completions across runs matched 953 rows. Zero missing, unexpected or repeated IDs within any run. |

### How the revised design was verified

Section 5 links each schedule to its run. The verdict applies to the revised chain only. For each run, the 60 distinct submission numbers in `observations.jsonl` account for every arrival. Subtracting arrival from finish time includes time spent waiting and retrying. The longest caller time was 12.049231 seconds. Seven schedules had one explicit overload each, always submission 51 in this fixed workload. For example, the [slow-document observations](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/observations.jsonl) show that submission arriving at 17 seconds and failing after three attempts at 27.306204 seconds.

For each run, the unique `result_committed` and `event_published` IDs in `events.jsonl` matched the completed requests. Each ID appeared once in the archive, checked against the event IDs inside the SQLite `state` rows for reader `archive`. The inbox suppressed 344 repeats across the revised runs. IDs recur across independent simulations, so each comparison used only one run's records.

Faults cleared at 25 seconds. The [split summary](submission_evidence/use_case_3/matrix-retry-20/01-network-split/summary.json) and the other final snapshots establish that both labels were present by 60 seconds. They do not identify the first instant all copies agreed.

## 2. Storage and coordination decisions

The design lets both departments add labels during a split, even though they may temporarily see different versions of a photo. Section 5 gives the evidence for the three storage settings tested individually. The other rows explain how the remaining settings apply to this workflow.

| Topic | My choice | Alternative or relevance | Tradeoff and evidence |
| --- | --- | --- | --- |
| Partitioning | `HASH_MOD` | A hash maps each photo key to an owner. | Placement is simple, but adding nodes can move keys. |
| Request routing | `FORWARD` | Alpha enters through n0 and Beta through n2. | Forwarding can require an extra hop across a broken link. |
| Leader replication | `MULTI_LEADER` | `SINGLE_LEADER` simplifies write ordering. | Both sides could accept additions. During the split, multiple leaders acknowledged 60/60 writes versus 39/60 with one leader. |
| Replication | `STATE` | Nodes exchange their label sets during repair. | Copying the whole set is inexpensive for two labels. The cost grows with the set. |
| Write completion | `ACK_ONE` | `ACK_QUORUM` needs two of three nodes. | One acknowledgment allowed 60/60 writes versus 39/60 with quorum. Losing the accepting node before replication could lose the only copy. |
| Conflict resolution | `STATE_CRDT` | `APP_RECONCILE` replaces competing values. | Set union preserved both labels in 12/12 copies versus 0/12 with replacement. |
| Processing guarantees and resume | `AT_LEAST_ONCE`, `LOG` | The log lets the system resume an uncertain storage step. | Set union tolerates repeated additions. Archive entries need a separate duplicate check. |
| Session models | `NO_SESSION` | The case requires convergence by 60 simulated seconds. | A department may temporarily read stale labels before the copies agree. |
| Leader election | `RAFT_STYLE` | The default policy selects a coordinator at setup and when the topology changes. | Election alone cannot merge competing values. |
| Atomic commit | `SINGLE_KEY_ONLY` | Each addition changes one photo. | The case never runs a two-key transaction, so it cannot establish atomicity between storage and the archive. |

Before testing the split at 5 simulated seconds, I predicted that replacement could lose a label despite a successful write, a single leader could become unreachable, and quorum could prevent n2 from acknowledging writes. Each comparison changed one setting. Checking both acknowledgments and final sets mattered because earlier additions could hide later rejections.

Set union gives the same result whichever label arrives first. Adding a label again leaves the set unchanged. This approach assumes that departments only add labels.

## 3. Messaging and streaming

The candidate sends requests directly to workers and streams completion notices to the archive using `--event-use archive --inbox on`. The inbox checks event identity. Two independent completions for the same photo must both appear even if they added the same label.

### Request delivery and completion notices

All six runs used deadline → queue → retry with 20 waiting places. The two runs that streamed only completion events came from the revised matrix. The simulator code stayed the same between checkouts.

| Configuration | Purpose and activities | Result and evidence | Benefit / cost |
| --- | --- | --- | --- |
| `STREAM` with `--messaging-use events` | Send requests directly to workers and stream completion notices to the archive. | [Healthy](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) 60/60, [slow documents](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/) 59/60 | Callers can finish before the archive catches up. Reader progress needs a separate check. |
| `DIRECT` | Deliver requests and archive updates directly. | [Healthy](submission_evidence/use_case_3/run-direct/) 60/60, [slow documents](submission_evidence/use_case_3/run-direct-slow/) 58/60 | No broker is needed, but callers wait for the archive. |
| `STREAM` with `--messaging-use both` | Stream both worker requests and archive notices. | [Healthy](submission_evidence/use_case_3/run-both/) 60/60, [slow documents](submission_evidence/use_case_3/run-both-slow/) 41/60 | The stream buffers incoming work, but waiting for a consumer uses part of the caller's deadline. |

The counts show timely, acknowledged results. Under healthy conditions, streaming only completion notices reduced the maximum caller time by 0.020 simulated seconds, from 0.439 with direct delivery to 0.419. Streaming both requests and notices raised the maximum to 4.437 simulated seconds.

When slow processing began at 5 simulated seconds, streaming only notices produced one overload and a maximum caller time of 12.049 simulated seconds. Fully direct delivery produced two overloads and a maximum of 11.813 simulated seconds. In both runs, 40 submissions waited at the application gate, with 18 waiting at peak.

Streaming requests moved the wait ahead of the gate. Only 41 jobs reached the handler's protections. The remaining 19 timed out before execution, and the maximum caller time reached 15.000 simulated seconds. All six runs ended with zero pending submissions.

Keep the request path direct. A busy partition can delay later jobs because a consumer stays occupied while handling work. A failed broker handoff happens before worker retry begins. A lost reply can leave the caller uncertain even after work ran. Resubmitting could repeat computation. Set union tolerates the same label twice, while the inbox suppresses repeated delivery of a completion ID. A new completion ID is separate work. The messaging reference describes these handoff limits.

### Unusual demand

The [surge exploration](submission_evidence/use_case_3/run-surge/) added two requests at each of 45 arrivals from 5 seconds onward. Compared with the [healthy baseline](submission_evidence/use_case_3/matrix-retry-20/00-baseline/), offered work rose from 60 to 150 and worker starts rose from 60 to 150. The `queued` events in `events.jsonl` identify 63 distinct waiting submissions, up from zero. At most two waited at once. Peak active computations rose from two to four. All 150 received acknowledged results within 0.540 seconds. Neither run had refusals, retries, timeouts or pending work. The queue absorbed brief bursts with normal service times. Slow documents held slots much longer, even at the base arrival rate. Surge is outside the assessed case 3 menu.

## 4. My three problems and predictions

| Problem | What happens and why it matters | CLI name | My prediction |
| --- | --- | --- | --- |
| A | A network partition isolates n2 from n0 and n1. The departments can create conflicting copies. | `network-split` | Local acknowledgments should continue and repair should combine both sets. |
| B | Duplicate publication delivers two copies with the same event ID. | `duplicate-events` | The inbox should suppress the second archive effect. With it off, expect repeated rows. |
| C | Slow preparation adds three seconds to tasks classified as `summarize`, holding computation slots longer. | `slow-documents` | Busy workers may refuse new work. A bounded queue may trade some refusals for longer response times. |

## 5. Experiments and evidence

The three planned matrices and one follow-up each contain 16 schedules. Offer 60 submissions at 3 per second. Start faults in order at 5, 10 and 15 seconds as needed. They overlap until recovery at 25 seconds. Inspect final state at 60 seconds.

Hold capacity at four application workers, two AI workers with two computation slots each, three stream partitions and two consumers per group. Use a 12-place waiting queue in the original protection comparison, equivalent to four seconds of normal arrivals. Extra slots could reduce refusals but require more resources. More waiting space can increase latency.

Predictions below assume the candidate storage and inbox settings throughout. Expect both labels on all copies and one row per generated ID after recovery in every schedule. Without C, expect the response target with or without protections. With C, the main uncertainty is whether queuing keeps failures within the three allowed.

### Schedule results

Each count links to the full run and shows how many of 60 submissions received fresh, acknowledged results within 15 simulated seconds. **Bold counts missed the target.** The protected runs in the table used a deadline followed by a queue with 12 waiting places.

| Schedule | Prediction | Without protections: outcome and evidence | With protections: outcome and evidence |
| --- | --- | --- | --- |
| No problem | 60 timely acknowledgments with either chain. Little waiting. | [60](submission_evidence/use_case_3/matrix-unprotected/00-baseline/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/00-baseline/) |
| A | Temporary divergence, then repair. The queue should have little effect. | [60](submission_evidence/use_case_3/matrix-unprotected/01-network-split/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/01-network-split/) |
| B | Repeated deliveries but no duplicate rows with either chain. | [60](submission_evidence/use_case_3/matrix-unprotected/02-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/02-duplicate-events/) |
| C | Most exposure to slow work. Expect more refusals without the queue and more waiting with it. | **[41](submission_evidence/use_case_3/matrix-unprotected/03-slow-documents/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/03-slow-documents/)** |
| A→B | The split begins first. The inbox should suppress duplicates even while n2 is isolated. | [60](submission_evidence/use_case_3/matrix-unprotected/04-network-split-then-duplicate-events/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/04-network-split-then-duplicate-events/) |
| B→A | More publications exposed to duplication than A→B. Less time isolated. | [60](submission_evidence/use_case_3/matrix-unprotected/06-duplicate-events-then-network-split/) | [60](submission_evidence/use_case_3/matrix-deadline-queue/06-duplicate-events-then-network-split/) |
| A→C | Slow work starts at 10 seconds. Queuing may delay writes until after repair. | **[45](submission_evidence/use_case_3/matrix-unprotected/05-network-split-then-slow-documents/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/05-network-split-then-slow-documents/)** |
| C→A | Earlier slowdown should cause more contention than A→C. Waiting may shorten exposure to the split. | **[41](submission_evidence/use_case_3/matrix-unprotected/08-slow-documents-then-network-split/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/08-slow-documents-then-network-split/)** |
| B→C | Early duplicate traffic should affect the reader. Later slow work should drive worker refusals. | **[45](submission_evidence/use_case_3/matrix-unprotected/07-duplicate-events-then-slow-documents/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/07-duplicate-events-then-slow-documents/)** |
| C→B | Earlier slow work should increase waiting. Delayed completions may encounter B. | **[41](submission_evidence/use_case_3/matrix-unprotected/09-slow-documents-then-duplicate-events/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/09-slow-documents-then-duplicate-events/)** |
| A→B→C | Late slowdown should cause less contention than C first. Expect repair and inbox suppression. | **[53](submission_evidence/use_case_3/matrix-unprotected/10-network-split-then-duplicate-events-then-slow-documents/)** | [57](submission_evidence/use_case_3/matrix-deadline-queue/10-network-split-then-duplicate-events-then-slow-documents/) |
| A→C→B | Waiting may push completions into the late duplicate window during the split. | **[45](submission_evidence/use_case_3/matrix-unprotected/11-network-split-then-slow-documents-then-duplicate-events/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/11-network-split-then-slow-documents-then-duplicate-events/)** |
| B→A→C | Early duplicates and a late slowdown. Expect less queue pressure than B→C→A. | **[53](submission_evidence/use_case_3/matrix-unprotected/12-duplicate-events-then-network-split-then-slow-documents/)** | [57](submission_evidence/use_case_3/matrix-deadline-queue/12-duplicate-events-then-network-split-then-slow-documents/) |
| B→C→A | Slow work may delay some acknowledgments until the short split ends. Early duplicates should be suppressed. | **[45](submission_evidence/use_case_3/matrix-unprotected/13-duplicate-events-then-slow-documents-then-network-split/)** | **[51](submission_evidence/use_case_3/matrix-deadline-queue/13-duplicate-events-then-slow-documents-then-network-split/)** |
| C→A→B | Early contention may reduce successful writes during isolation. Later duplicates should leave one row per ID. | **[41](submission_evidence/use_case_3/matrix-unprotected/14-slow-documents-then-network-split-then-duplicate-events/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/14-slow-documents-then-network-split-then-duplicate-events/)** |
| C→B→A | Early contention should resemble C→A→B. More completions may encounter duplicates and fewer writes may encounter isolation. | **[41](submission_evidence/use_case_3/matrix-unprotected/15-slow-documents-then-duplicate-events-then-network-split/)** | **[44](submission_evidence/use_case_3/matrix-deadline-queue/15-slow-documents-then-duplicate-events-then-network-split/)** |

The [unprotected matrix](submission_evidence/use_case_3/matrix-unprotected/matrix.json) met all requirements in 5/16 schedules. Adding the [deadline and queue](submission_evidence/use_case_3/matrix-deadline-queue/matrix.json) raised that to 7/16. The earlier slow processing began, the fewer submissions succeeded.

### Reversing the protection order

Putting the [queue before the deadline](submission_evidence/use_case_3/matrix-queue-deadline/matrix.json) produced the same counts as the protected column in every schedule. All 60 submissions succeeded in each run without slow documents ([baseline](submission_evidence/use_case_3/matrix-queue-deadline/00-baseline/), [A](submission_evidence/use_case_3/matrix-queue-deadline/01-network-split/), [B](submission_evidence/use_case_3/matrix-queue-deadline/02-duplicate-events/), [A→B](submission_evidence/use_case_3/matrix-queue-deadline/04-network-split-then-duplicate-events/), [B→A](submission_evidence/use_case_3/matrix-queue-deadline/06-duplicate-events-then-network-split/)).

When C started at 5 simulated seconds, 44/60 succeeded in each run ([C](submission_evidence/use_case_3/matrix-queue-deadline/03-slow-documents/), [C→A](submission_evidence/use_case_3/matrix-queue-deadline/08-slow-documents-then-network-split/), [C→B](submission_evidence/use_case_3/matrix-queue-deadline/09-slow-documents-then-duplicate-events/), [C→A→B](submission_evidence/use_case_3/matrix-queue-deadline/14-slow-documents-then-network-split-then-duplicate-events/), [C→B→A](submission_evidence/use_case_3/matrix-queue-deadline/15-slow-documents-then-duplicate-events-then-network-split/)). Starting C at 10 seconds raised that count to 51/60 ([A→C](submission_evidence/use_case_3/matrix-queue-deadline/05-network-split-then-slow-documents/), [B→C](submission_evidence/use_case_3/matrix-queue-deadline/07-duplicate-events-then-slow-documents/), [A→C→B](submission_evidence/use_case_3/matrix-queue-deadline/11-network-split-then-slow-documents-then-duplicate-events/), [B→C→A](submission_evidence/use_case_3/matrix-queue-deadline/13-duplicate-events-then-slow-documents-then-network-split/)). When C started at 15 seconds, both runs reached the target of 57/60 ([A→B→C](submission_evidence/use_case_3/matrix-queue-deadline/10-network-split-then-duplicate-events-then-slow-documents/), [B→A→C](submission_evidence/use_case_3/matrix-queue-deadline/12-duplicate-events-then-network-split-then-slow-documents/)). Overall, the reversed order also passed 7/16 schedules.

### Adding retries and increasing the queue limit

The [revised matrix](submission_evidence/use_case_3/matrix-retry-20/matrix.json) used deadline → queue → retry with 20 waiting places. **All 16 schedules met every requirement.** The maximum caller times below include failures and use simulated seconds. Each count applies to a single run.

**Without C**, all 60 submissions succeeded, none overloaded and the longest response took 0.419034 seconds. Each archive held 60 rows for 60 distinct completion IDs ([baseline](submission_evidence/use_case_3/matrix-retry-20/00-baseline/), [A](submission_evidence/use_case_3/matrix-retry-20/01-network-split/), [B](submission_evidence/use_case_3/matrix-retry-20/02-duplicate-events/), [A→B](submission_evidence/use_case_3/matrix-retry-20/04-network-split-then-duplicate-events/), [B→A](submission_evidence/use_case_3/matrix-retry-20/06-duplicate-events-then-network-split/)).

**With C at 5 seconds**, 59/60 submissions succeeded and one received an explicit overload response. The longest response took 12.049231 seconds. Each archive held 59 rows for 59 distinct IDs ([C](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/), [C→A](submission_evidence/use_case_3/matrix-retry-20/08-slow-documents-then-network-split/), [C→B](submission_evidence/use_case_3/matrix-retry-20/09-slow-documents-then-duplicate-events/), [C→A→B](submission_evidence/use_case_3/matrix-retry-20/14-slow-documents-then-network-split-then-duplicate-events/), [C→B→A](submission_evidence/use_case_3/matrix-retry-20/15-slow-documents-then-duplicate-events-then-network-split/)).

**With C at 10 seconds**, all 60 submissions succeeded with no overloads. The longest response took 9.615506 seconds. Each archive held 60 rows for 60 distinct IDs ([A→C](submission_evidence/use_case_3/matrix-retry-20/05-network-split-then-slow-documents/), [B→C](submission_evidence/use_case_3/matrix-retry-20/07-duplicate-events-then-slow-documents/), [A→C→B](submission_evidence/use_case_3/matrix-retry-20/11-network-split-then-slow-documents-then-duplicate-events/), [B→C→A](submission_evidence/use_case_3/matrix-retry-20/13-duplicate-events-then-slow-documents-then-network-split/)).

**With C at 15 seconds**, 59/60 submissions succeeded and one received an explicit overload response. The longest response took 5.106303 seconds. Each archive held 59 rows for 59 distinct IDs ([A→B→C](submission_evidence/use_case_3/matrix-retry-20/10-network-split-then-duplicate-events-then-slow-documents/), [B→A→C](submission_evidence/use_case_3/matrix-retry-20/12-duplicate-events-then-network-split-then-slow-documents/)).

All 64 matrix runs ended with zero pending requests. Every result outside the success count was an explicit overload within 15 seconds. Each run had both labels exactly once in all 12 node/photo combinations. For every run the unique completion IDs in the SQLite events table matched the completed requests and the archive had exactly one row per ID. A failed submission produced no completion to archive. These checks use `observations.jsonl`, `summary.json` and `state.sqlite3` in each linked folder.

### Individual comparisons

Each linked folder includes the command in `config.json` and the full results. With replacement, all 60 writes received timely acknowledgments in both the [healthy run](submission_evidence/use_case_3/run-replacement-healthy/) and the [network split](submission_evidence/use_case_3/run-replacement-split/). Yet every copy held only `bird`. Switching to [set union during the split](submission_evidence/use_case_3/run-merge-split/) preserved both labels on all 12 copies while keeping all 60 timely acknowledgments.

Starting from set union, multiple leaders and one required acknowledgment, each comparison changed one setting. Switching to a [single leader](submission_evidence/use_case_3/run-single-split/) or [quorum acknowledgment](submission_evidence/use_case_3/run-quorum-split/) reduced timely acknowledgments to 39/60. All 12 copies still held both labels, so checking only the final labels would have hidden 21 failed writes per run. Each of these five storage tests produced 60 archive rows for 60 unique completion IDs.

During duplicate delivery, both runs acknowledged all 60 requests on time and preserved both labels on all 12 copies. With the [inbox disabled](submission_evidence/use_case_3/run-inbox-off/), 60 unique IDs produced 105 archive rows. The [enabled inbox](submission_evidence/use_case_3/run-inbox-on/) suppressed all 45 repeats, leaving one row per ID.

During slow processing, retry with [12 waiting places](submission_evidence/use_case_3/run-retry-slow/) produced 54 timely acknowledgments out of 60. Increasing the limit to [20 waiting places](submission_evidence/use_case_3/run-retry-20-slow/) raised that count to 59. Both runs preserved all 12 label sets and archived each distinct completion once, producing 54 and 59 rows respectively.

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
2. `--mitigation queue --mitigation deadline` checks the remaining budget after admission. The engine subtracts time since arrival, so waiting never grants a fresh 15 seconds. A request held too long could already be late when checked.

Both orders produced the same success counts and maximum caller times in all 16 schedules. For A→C, A→B→C and C→B→A respectively, peak waiting counts were 10, 6 and 11. Worker starts were 51, 57 and 44, with 9, 3 and 16 worker refusals. Neither order retried or reached the 15-second deadline. Both admitted up to four active requests, but the selected worker could still have both slots occupied.

### Follow-up after overload

Adding retry inside the queue lets a refused request try another worker while holding its admission slot through backoff. The outer deadline covers waiting and all attempts. With C alone, 19 retries increased successes from 44 to 54, but the queue filled and six submissions never entered retry. Increasing the waiting limit to 20 let all 60 enter, with 18 waiting at peak. The service made 85 attempts, including 25 retries, for 59 successes and one explicit overload. The maximum caller time rose from 7.125 seconds with D→Q to 12.049 seconds with the revised chain. This gain costs waiting space, more attempts and longer waits. The number of AI workers stayed at two.

## 7. Recovery and streaming investigation

### Keys, partitions and parallelism

The stream implementation assigns each partition to the consumer given by its partition number modulo the consumer count. Counts below come from grouping `events` in `state.sqlite3` by `partition_id`. For streams carrying both kinds of messages, only `job` records count as requests.

With only completion notices streamed, all four healthy configurations delivered 60/60 results with the same maximum caller time of 0.419034 simulated seconds and zero final reader lag. With two consumers and conversation keys, [one partition](submission_evidence/use_case_3/run-one-partition/) received all 60 notices, while [three partitions](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) received 15, 15 and 30. Switching to request keys distributed the notices as 22, 18 and 20 with both [two consumers](submission_evidence/use_case_3/run-request-key/) and [three consumers](submission_evidence/use_case_3/run-three-consumers/).

The same partition assignments mattered more when the stream carried requests and notices during slow processing. With [one partition and two consumers](submission_evidence/use_case_3/run-both-one/), only one consumer could handle the 60 jobs. Just 19 callers succeeded, 41 timed out and 35 worker completions arrived late. With [three partitions and conversation keys](submission_evidence/use_case_3/run-both-slow/), 41/60 succeeded. The consumer responsible for partitions 0 and 2 handled 45 jobs, leaving 15 for the other consumer.

[Request keys with two consumers](submission_evidence/use_case_3/run-both-request/) split the jobs 42 to 18 and raised success to 45/60, though messages from one conversation could now land on different partitions. Adding a [third consumer](submission_evidence/use_case_3/run-both-three/) gave each partition its own handler. Success rose to 58/60 with only two timeouts. The extra consumer helped streamed requests under load but gave callers no measurable benefit in the healthy archive runs.

### Retention and replay

At the 60-second simulated cutoff, both the [120-second control](submission_evidence/use_case_3/matrix-retry-20/00-baseline/) and the [120-second replay](submission_evidence/use_case_3/run-long-replay/) retained all 60 events. With 45 seconds of retention, the [control](submission_evidence/use_case_3/run-short-control/) and [replay](submission_evidence/use_case_3/run-short-replay/) retained only 16 events, covering completion IDs 0044 through 0059.

Both replay runs rebuilt eight current conversation entries without generating new requests. The identical view sizes hid the loss of 44 historical events from the shorter stream. Replay rebuilt a separate memory view, so the test cannot establish whether it could restore a lost archive. The live archive contained all 60 distinct completion IDs exactly once in each of the four runs. I recommend 120 seconds of retention to preserve the full simulated history at the cost of storing more records.

Across the 14 additional probes, each archive ID matched one completed submission with no extras or omissions. All 12 photo copies held both labels, and no submissions or reader records remained pending at 60 seconds. Section 5 covers the separate duplicate delivery tests.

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

I recommend letting both departments add labels locally and merging their sets after a split. The [replacement run](submission_evidence/use_case_3/run-replacement-split/summary.json) explains why the merge matters. All 60 writes were acknowledged, yet every copy ended with only `bird`. With [set union](submission_evidence/use_case_3/run-merge-split/summary.json), all 12 copies retained both labels.

### Recommended configuration

For storage, I recommend `MULTI_LEADER` and `ACK_ONE` so either department can save additions during a split. Replicas may temporarily disagree. With `STATE` replication and `STATE_CRDT` conflict resolution, the nodes exchange and merge their label sets after communication returns.

Send requests directly to workers so callers avoid waiting for a broker. Use `STREAM` for completion events and enable `--inbox on` for the `archive` reader to suppress duplicate effects by event ID. Three partitions, two consumers, conversation keys and 120 simulated seconds of retention preserve the full run for replay without requiring a third consumer.

Apply deadline, queue and retry in that order. The 15-second simulated deadline covers waiting and up to three attempts with exponential backoff. Allow 20 waiting requests and use four application workers plus two AI workers with two computation slots each. In the [slow-document run](submission_evidence/use_case_3/matrix-retry-20/03-slow-documents/summary.json), waiting peaked at 18 requests and 85 worker attempts produced 59 successful results.

The [saved configuration](submission_evidence/use_case_3/matrix-retry-20/00-baseline/config.json) includes the exact matrix command and all defaults. **Every fixed requirement was met in all 16 schedules** of the [revised matrix](submission_evidence/use_case_3/matrix-retry-20/matrix.json). All times below are simulated.

- **Responses — met.** The healthy run delivered 60/60 fresh, acknowledged results. Each fault schedule delivered at least 59/60 against a target of 57. The seven remaining submissions across all runs received explicit overload responses. The longest caller time was 12.049231 seconds, within the 15-second limit.
- **Recovery — met.** At 60 seconds, no request was pending. All four photos on all three nodes contained each label exactly once in every schedule. The final snapshots establish recovery by the cutoff. They leave the exact convergence time unknown.
- **Archive — met.** Matching completion IDs within each run accounted for 953 events and 953 archive entries across the matrix, with no missing, extra or repeated IDs. Section 5 links each schedule to its evidence.

### When I would change the design

If a department needed an acknowledged addition to survive permanent loss of the accepting node, I would favor quorum acknowledgment and test permanent failures separately. That choice would sacrifice availability during isolation. The [quorum comparison](submission_evidence/use_case_3/run-quorum-split/summary.json) acknowledged only 39 of 60 writes. Simple union also assumes additions only. If researchers could retract an incorrect label, an older replica could restore it during a merge. A removal policy would need to distinguish a deliberate retraction from a concurrent addition.

The fixed workload also limits the performance conclusion. The [surge](submission_evidence/use_case_3/run-surge/summary.json) completed 150 requests at normal processing speeds. It did not test a surge combined with slow processing. I would test that combination next because retries hold admission slots during backoff and could increase contention. The simulator's fixed answers and worker rotation (`REAL_AI_SERVICES.md`) leave real model accuracy and production response times untested.

## 9. Individual contribution and sources

I chose the wildlife labeling case, created the Python virtual environment and proposed testing multi-leader writes, one acknowledgment, set merging, streamed completions and inbox deduplication. My plan covered all 16 schedules for three faults, comparing two protection orders against a baseline without request protections. I focused on whether both departments could keep contributing during a split and whether every completion appeared exactly once in the archive. The [evidence folder](submission_evidence/use_case_3/) contains 64 matrix runs and 23 individual probes. The instructor supplied the simulator and storage policies.

### Sources and connections to the experiments

- The case description (`use_cases/use_case_3.md`) and shared experiment rules (`README.md`) define the workload, deadlines and recovery checks. They explain why a completed request with an unacknowledged write cannot count toward the target.
- The course terminology guide (`TERMINOLOGY.md`) summarizes *StudyGuide-TopicsInResilience.pdf*, including **Retries and Idempotency** and **Delivery vs processing**. Worker retries increased attempts, while the archive inbox addressed repeated delivery separately. The [inbox-off](submission_evidence/use_case_3/run-inbox-off/summary.json) and [inbox-on](submission_evidence/use_case_3/run-inbox-on/summary.json) runs show the difference between receiving an event twice and recording its effect twice.
- The same guide connects **State** and **Stream-Table Duality** to the *Week 07 Messaging, Streaming, and Event-Driven Systems Outline*. The [short replay](submission_evidence/use_case_3/run-short-replay/summary.json) and [long replay](submission_evidence/use_case_3/run-long-replay/summary.json) rebuilt eight current entries from 16 and 60 retained events respectively. The current view alone could not establish how much history survived.
- The lab reference (`LAB_REFERENCE.md`), request engine (`lab/engine.py`) and messaging implementation (`../week06/messaging_streaming.py`) document how the simulator applies deadlines, rotates workers on retry, assigns partitions and replays retained records.
