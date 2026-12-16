# Individual report: use case 7 — Department AI policy assistants

**Report due: December 16, 2026, at 6:30 p.m.** Submitted on the main branch of my group's repository.

- Student name: Yasmin Guerra Flores
- Group: Yasmin Guerra, Evan Haque, Karl Savinsky, Atif Tausif
- Repository checkout commit: `fa924436cb4ed1cb952ccf6c1494e3d0eafe059d` (also recorded as `repository_commit` in every run's `config.json`)
- Final exam choice: 100-question multiple-choice quiz

Presentations will be recorded for later evaluation.

All times in this report are **simulated seconds** from a deterministic, single-machine classroom simulation. None of them are production measurements.

## 1. My use case and its required outcomes

**The situation.** Two university departments share one AI assistant service. Department Alpha sends many questions (50 of the 60 base requests) and Department Beta sends few (10). Someone in Beta should still get useful answers when Alpha is busy. Separately, the departments keep a policy list. Policy versions arrive at 2 s and 8 s, and a **withdrawal** is produced at 18 s. Once a policy is withdrawn it must stay withdrawn, including after a reader restart or a rebuild from history.

**The roles.**
- The **request handler** accepts a department's question and applies my protections in order.
- The **AI workers** (`--runners`) are shared by both departments. Each returns a fixed example answer after a simulated delay. "Chat" questions are quick; "summarize" questions need document preparation.
- **Three storage nodes** (`n0`, `n1`, `n2`) hold each answer record. A fresh answer needs an acknowledged write.
- The **knowledge reader** consumes policy notices from a retained stream and maintains the live policy view. With `--replay on`, the lab also rebuilds a separate `replay-memory` view from the retained history at the end of the run.

The simulation does not run an AI model and cannot show whether an answer used the latest policy. It checks timing, acknowledged writes, and the saved policy records. Case 7 does not run the two-record transaction exercise.

**How I measured.** For every run I counted each department separately from `observations.jsonl`. "Fresh" means `status = completed`, `write_acknowledged = true` and `elapsed ≤ 3.0`. "Finished on time" means any non-pending outcome (fresh, reduced, refused or failed) with `elapsed ≤ 3.0`. I took the withdrawal processing time from the `event_processed` record for `policy:3` by the `knowledge` reader in `events.jsonl`, and the final deletion flags from the `knowledge` and `replay-memory` rows for `alpha:policy-catalog` in `state.sqlite3`. I used a small helper script for these counts; it does not change any lab code.

**Acceptance checklist** (verdicts refer to my final configuration, section 8):

| Required outcome | Schedule or probe | Verdict | Evidence and explanation |
| --- | --- | --- | --- |
| Every Alpha submission gets a fresh answer with an acknowledged write within 3 s | Baseline | **Met** | Alpha 50/50 fresh. [baseline](submission_evidence/use_case_7/matrix-20261216-050026-d8d646/00-baseline/summary.md) |
| Every Beta submission gets a fresh answer with an acknowledged write within 3 s | Baseline | **Met** | Beta 10/10 fresh, reported separately from Alpha. Same baseline. |
| Every submission finishes within 3 s (fresh, reduced or explicit failure) | All 15 fault schedules | **Met** | 100% of both departments finished on time in all 15 schedules. [protected matrix](submission_evidence/use_case_7/matrix-20261216-050026-d8d646/matrix.json) |
| At least 25% of Alpha's offered submissions get fresh answers during faults | All 15 fault schedules | **Met** | Lowest was 30/98 = 31% (slow-documents → surge → ai-worker-unavailable). Full table in section 5. |
| At least 25% of Beta's offered submissions get fresh answers during faults | All 15 fault schedules | **Met** | Lowest was 6/10 = 60% (slow-documents alone) and 10/22 = 45% (slow-documents → surge → unavailable). |
| Beta is not left with only refusals while Alpha is served | All schedules | **Met** | Beta's fresh share was at least as high as Alpha's in every schedule. |
| The knowledge reader processes the withdrawal by 30 s | All 16 matrix schedules | **Met** | Processed at 18.22 s in every schedule (none of my three matrix problems affects the reader). |
| Withdrawal processed by 30 s after a broker outage | `broker-outage` 5–25 s | **Met only with `--outbox on`** | With the outbox: processed at 26.22 s. Without it: never processed, and the policy stayed live. Section 7. |
| Withdrawal processed by 30 s after the reader loses its local state | `consumer-loss` 5–25 s | **Met** | Processed at 26.12 s; final live view deleted = true. [run](submission_evidence/use_case_7/run-20261216-052308-60158d/summary.md) |
| The live view keeps its versioned deletion at the end | All runs with STREAM | **Met** | `deleted: true`, version 10003, in every STREAM run except the no-outbox broker outage. |
| A separate replay rebuild also keeps the deletion | `--replay on` | **Met** | `replay-memory` has `deleted: true` in all 16 schedules. |
| Older events must not restore the withdrawn policy | Replay, compaction | **Met** | The deletion survived replay and compaction. [compaction run](submission_evidence/use_case_7/run-20261216-052324-e4e4e0/summary.md) |
| A retention setting must leave a replayable withdrawal | `--retention 5s` probe | **Not met by that setting** | With 5 s retention the replay view was empty, so the deletion could not be rebuilt. My final design keeps the default retention. [run](submission_evidence/use_case_7/run-20261216-052343-dbe215/summary.md) |
| Unprotected configuration meets the failure requirements | All 15 fault schedules, no protections | **Not met** | Only 4 of the 15 fault schedules passed (plus the baseline: 5/16). Every schedule with slow-documents returned answers later than 3 s. [unprotected matrix](submission_evidence/use_case_7/matrix-20261216-045353-9bdbf1/matrix.json) |

## 2. Storage and coordination decisions

The case 7 defaults are `DIRECTORY` partitioning, `DIRECTORY_TIER` routing, `STATE` replication, `ACK_QUORUM` write completion, `APP_RECONCILE` conflicts, `AT_LEAST_ONCE` processing with `LOG` resume, `NO_SESSION`, `RAFT_STYLE` election and `SINGLE_KEY_ONLY` atomic commit (all shown in each `config.json`).

| Topic | My choice | Alternative or relevance | Tradeoff and evidence |
| --- | --- | --- | --- |
| Partitioning | **`HASH_MOD`** (changed from the default `DIRECTORY`) | `DIRECTORY` places each department's records using a department hint | With storage node `n2` unreachable, `DIRECTORY` put all of Beta's records on `n2`: 8 of Beta's 10 writes were not acknowledged, so only 2/10 fresh, a failure. `HASH_MOD` spread both departments across nodes: Alpha 36/50, Beta 8/10, both passing. The cost is that `HASH_MOD` loses department locality, and the outage now touches both departments a little instead of one completely. Section 2.1. |
| Request routing | Default `DIRECTORY_TIER` | `FORWARD`, `CLIENT_AWARE` | Answer records are independent and written once, so routing did not change any outcome I measured. A directory tier adds a lookup step; client-aware routing would remove it but needs clients to know placement. |
| Leader replication | Default | `LEADERLESS` | Under slow-documents, `LEADERLESS` gave exactly the same results as the default (Alpha 22/50, Beta 6/10). The bottleneck was AI worker time, not storage. [run](submission_evidence/use_case_7/run-20261216-052129-3e6cc5/summary.md) |
| Replication | Default `STATE` | `LOG`, `LOG_WITH_SNAPSHOT` | Each answer is a single write of a whole value, so copying full state is simple and enough. The policy history that needs replay is kept by the stream, not by storage replication. |
| Write completion | Default `ACK_QUORUM` | `ACK_ALL`, `ACK_ONE` | `ACK_ALL` under slow-documents gave the same results as the default, again because storage was not the bottleneck. [run](submission_evidence/use_case_7/run-20261216-052113-0eb288/summary.md). A quorum confirms two copies without waiting for a slow or unreachable third node; `ACK_ALL` would make writes fail whenever any node is unreachable. |
| Conflict resolution | Default `APP_RECONCILE` | `STATE_CRDT`, `OP_CRDT` | Each answer has its own key (`tenant:...:request:...`), so two writers never compete for one record. A CRDT merge adds cost with no benefit here. The policy view's protection against older events is the reader's version check, not this plugin. |
| Processing guarantees and resume | Default `AT_LEAST_ONCE`, `LOG` | `EXACTLY_ONCE`, `AT_MOST_ONCE` | Rewriting the same answer to the same key is harmless, so at-least-once is acceptable. At-most-once could lose an answer after an uncertain step. |
| Session models | Default `NO_SESSION` | `READ_OWN_WRITES` | Case 7 has no follow-up question that must see the previous answer, unlike a conversation. The read check in `observations.jsonl` matched in my runs. |
| Leader election | Default `RAFT_STYLE` | `BULLY`, `RING` | Election chooses a storage coordinator at setup or after a storage change. None of my assessed problems is a storage fault, so it was not exercised in the matrices. An AI worker failure does not trigger an election. |
| Atomic commit | Default `SINGLE_KEY_ONLY` | `TWO_PC`, `SAGA` | Not exercised: case 7 does not run the two-record transaction. The answer and the policy view are separate and are not saved as one transaction. |

### 2.1 Storage experiments

I changed one setting at a time with my final protections. Note: my `--partitioning DIRECTORY` run ([run](submission_evidence/use_case_7/run-20261216-052144-044aa7/summary.md)) turned out to be the case default, so it is a repeat of the baseline rather than a real change. I replaced it with the `HASH_MOD` comparison below.

| Change (with final protections) | Problem | Alpha fresh | Beta fresh | Evidence |
| --- | --- | --- | --- | --- |
| Default (`DIRECTORY`, `ACK_QUORUM`) | slow-documents | 22/50 | 6/10 | protected matrix, `02-slow-documents` |
| `--write-completion ACK_ALL` | slow-documents | 22/50 | 6/10 | [run](submission_evidence/use_case_7/run-20261216-052113-0eb288/summary.md) |
| `--leader-replication LEADERLESS` | slow-documents | 22/50 | 6/10 | [run](submission_evidence/use_case_7/run-20261216-052129-3e6cc5/summary.md) |
| Default `DIRECTORY` | storage-loss (exploration) | 50/50 | **2/10 (fails)** | [run](submission_evidence/use_case_7/run-20261216-060001-a3eea9/summary.md) |
| `--partitioning HASH_MOD` | storage-loss (exploration) | 36/50 | 8/10 | [run](submission_evidence/use_case_7/run-20261216-060019-429232/summary.md) |

The first three rows show that storage settings do not matter when AI workers are the bottleneck. The last two show where storage does matter: a department-based placement turns one node outage into a near-total outage for one department. `storage-loss` is not in case 7's permitted menu, so this is an extra investigation, not an assessed schedule. It still matters for the fairness goal of this case, so I chose `HASH_MOD` and re-ran the full protected matrix with it: 16/16 schedules passed with identical numbers ([HASH_MOD matrix](submission_evidence/use_case_7/matrix-20261216-060037-940e2a/matrix.json)).

## 3. Messaging and streaming

**What the messages carry.** Policy notices (two versions and one withdrawal) and completion notices travel on a retained **stream** (`--messaging-streaming STREAM --messaging-use events`). The only selected activity is **knowledge**, the policy view. Requests go to the AI workers **directly**.

| Configuration | Purpose and activities | Result and evidence | Benefit / cost |
| --- | --- | --- | --- |
| **STREAM, events, knowledge, replay, outbox** (final) | Retained policy history; the knowledge reader keeps its own position; replay rebuilds the view | All 16 schedules pass; withdrawal at 18.22 s; replay deleted = true | Retained history makes rebuild and recovery possible. Cost: the view is updated after the caller finishes (eventual), and a broker outage needs the outbox. |
| **DIRECT** | The knowledge activity is called directly | Answers fine (50/50, 10/10), but the replay view is empty, a failure. The lab refuses outbox, replay and compaction without a transport. [run](submission_evidence/use_case_7/run-20261216-051812-3015a1/summary.md) | No broker to fail, but no retained history, so the required rebuild cannot be demonstrated. |

### Stream investigations

I investigated **state recovery**, **retention and compaction**, and **producer delivery during a broker outage (outbox)**. Details and results are in section 7.

### Getting requests to the AI worker

I kept the same protections, activities and fault (slow-documents 5–25 s) and changed only whether requests also travel through the stream.

| Request path | Alpha fresh | Beta fresh | Evidence |
| --- | --- | --- | --- |
| Direct requests (`--messaging-use events`) | 22/50 | 6/10 | protected matrix, `02-slow-documents` |
| Requests through the stream (`--messaging-use both`) | 18/50 | **3/10 (just at the 25% minimum)** | [run](submission_evidence/use_case_7/run-20261216-051822-bb3002/summary.md) |

Requests in the stream wait for a consumer (the broker is checked every 0.1 s, and each consumer holds one request until it finishes). That waiting uses part of the 3-second budget, so fewer answers arrive in time. A stream does not make AI workers faster. If the broker failed, streamed requests could not be handed off at all, while direct requests do not use the broker. **I recommend direct requests** and the stream only for policy and completion notices.

### Normal demand versus a surge

From my matrices (`00-baseline` vs `01-surge`, surge 5–25 s, two extra submissions per arrival):

| Run | Offered (Alpha / Beta) | Fresh | Reduced | Evidence |
| --- | --- | --- | --- | --- |
| Baseline | 50 / 10 | 50 / 10 | 0 | protected matrix `00-baseline` |
| Surge, no protections | 124 / 26 | 124 / 26 | 0 | unprotected matrix `01-surge` |
| Surge, my protections | 124 / 26 | 114 / 26 | 10 (Alpha) | protected matrix `01-surge` |

All 150 surge submissions counted in the denominator. With 4 AI workers × 2 slots the surge alone fit within capacity, so the unprotected run answered everyone. My bulkhead allows at most 4 active operations per task type (half of `--workers 8`), so it turned 10 Alpha requests into reduced guidance that would otherwise have succeeded. This is a real cost of the protection: it limits peak throughput in exchange for protecting quick work when document work slows down (section 5).

## 4. My three problems and predictions

| Problem | What happens and why it matters | CLI name | My prediction |
| --- | --- | --- | --- |
| A: demand surge | Alpha and Beta send three times the usual arrivals from 5 to 25 s. **Five ways to handle too much work / Thundering herds.** | `surge` | Requests queue and some miss 3 s unless excess work is shed or reduced. |
| B: slow document preparation | Summarize tasks take 3 extra seconds and hold capacity longer. **Timeouts / Progressive collapse.** | `slow-documents` | Document tasks can never finish within 3 s; without limits they also block quick chat tasks. |
| C: AI worker unavailable | The last AI worker refuses new attempts until 25 s. **When retries are appropriate / Circuit breakers.** | `ai-worker-unavailable` | Some attempts fail fast; a retry on another worker can recover them. |

Surge and slow-documents are the case's essential checks; both are in my matrix.

## 5. Experiments and evidence

**Unprotected command** (Step 1; no `--mitigation`):

```bash
python final_project/distributed_ai_lab.py matrix --use-case 7 --duration 60s \
  --messaging-streaming STREAM --messaging-use events --event-use knowledge \
  --replay on --outbox on --workers 8 --cancel-remote on --runners 4 --runner-capacity 2 \
  --problems surge slow-documents ai-worker-unavailable
```
Evidence: [unprotected matrix](submission_evidence/use_case_7/matrix-20261216-045353-9bdbf1/matrix.json)

**Protected command** (Step 2):

```bash
python final_project/distributed_ai_lab.py matrix --use-case 7 --duration 60s \
  --messaging-streaming STREAM --messaging-use events --event-use knowledge \
  --replay on --outbox on --workers 8 --cancel-remote on --runners 4 --runner-capacity 2 \
  --problems surge slow-documents ai-worker-unavailable \
  --mitigation deadline --mitigation degrade --mitigation bulkhead \
  --mitigation retry --mitigation attempt-timeout \
  --deadline 2.8s --attempt-timeout 1s --max-attempts 2
```
Evidence: [protected matrix](submission_evidence/use_case_7/matrix-20261216-050026-d8d646/matrix.json)

Both use 60 base requests at 3 per second, faults at 5/10/15 s, recovery at 25 s and a 60 s run, within the resource budget (4 AI workers, 2 slots each, 8 application workers).

Each cell shows **fresh / offered** for Alpha and Beta, then whether everyone finished within 3 s. "Need" is 25% of offered.

| Schedule | Prediction | Without protections | With protections |
| --- | --- | --- | --- |
| No problem | All fresh | A 50/50, B 10/10, all on time: **pass** | A 50/50, B 10/10: **pass** |
| A surge | Some late | A 124/124, B 26/26: **pass** | A 114/124, B 26/26 (10 reduced): **pass** |
| B slow-docs | Late answers | A 21/50, B 6/10; only 29/50 and 7/10 on time: **fail** | A 22/50, B 6/10, all on time: **pass** |
| C unavailable | Some failures | A 40/50, B 8/10, all on time: **pass** | A 50/50, B 10/10: **pass** |
| A→B | Late answers | A 58/124, B 12/26; 106/124 and 20/26 on time: **fail** | A 66/124, B 17/26: **pass** |
| B→A | Late answers | A 22/98, B 6/22; 73/98 and 16/22 on time: **fail** | A 31/98, B 12/22: **pass** |
| A→C | Some failures | A 107/124, B 21/26: **pass** | A 113/124, B 26/26: **pass** |
| C→A | Some failures | A 76/98, B 17/22: **pass** | A 90/98, B 22/22: **pass** |
| B→C | Late answers | A 19/50, B 5/10; 32/50 and 8/10 on time: **fail** | A 22/50, B 6/10: **pass** |
| C→B | Late answers | A 24/50, B 6/10; 39/50 and 8/10 on time: **fail** | A 32/50, B 7/10: **pass** |
| A→B→C | Late answers | A 57/124, B 10/26: **fail** (late) | A 65/124, B 16/26: **pass** |
| A→C→B | Late answers | A 84/124, B 16/26: **fail** (late) | A 95/124, B 22/26: **pass** |
| B→A→C | Late answers | A 20/98, B 5/22: **fail** | A 30/98, B 10/22: **pass** |
| B→C→A | Late answers | A 21/74, B 4/16: **fail** | A 28/74, B 9/16: **pass** |
| C→A→B | Late answers | A 53/98, B 11/22: **fail** (late) | A 71/98, B 18/22: **pass** |
| C→B→A | Late answers | A 26/74, B 5/16: **fail** | A 38/74, B 10/16: **pass** |

The withdrawal was processed at 18.22 s and both views kept the deletion in all 32 runs.

**What the results show.**
- **Slow document preparation is the problem that matters.** Every unprotected failure involves it. Document tasks take more than 3 s while the fault is active, so without a deadline the caller simply receives an answer too late. A late answer is not a fresh answer, and it also breaks the "every submission finishes within 3 s" rule.
- **The protections convert late answers into on-time reduced guidance.** In the protected matrix, every submission finished within 3 s in all 15 fault schedules. Across the 11 schedules containing slow-documents, the protected run returned 537 clearly marked reduced responses and no late ones.
- **Fresh answers during slow-documents come mostly from quick chat tasks.** A summarize task cannot finish within 3 s while document preparation takes 3 extra seconds, so fresh answers dropped to 30–45% for Alpha in the worst schedules. This still meets the 25% minimum, but with modest margin.
- **The unprotected ai-worker-unavailable schedules passed** because the remaining three workers absorbed the load and failed attempts returned quickly as explicit errors.

## 6. Protection order

**My chain:** `deadline → degrade → bulkhead → retry → attempt-timeout → worker`

- **`deadline` (2.8 s)** is outermost, so its budget starts at the original arrival and covers everything inside, including bulkhead waiting and retries. I used 2.8 s rather than 3 s to leave margin for returning the response.
- **`degrade`** is just inside the deadline, so any failure from the layers below (a bulkhead rejection, a timeout, a worker error) becomes clearly marked reduced guidance instead of an error. It never counts as a fresh answer.
- **`bulkhead`** gives quick (chat) and document (summarize) tasks separate admission allowances of 4 each. When document work slows down, it cannot occupy the slots that quick work needs. **It separates task types, not departments**: Alpha and Beta still share the same AI workers.
- **`retry` (max 2 attempts, exponential backoff)** gives a failed attempt one more try, which helps when one worker is unavailable.
- **`attempt-timeout` (1 s)** limits each individual attempt, so one slow attempt cannot use the whole budget. With `--cancel-remote on`, a timed-out attempt also stops the remote work and frees the AI worker for someone else.

**Changed orders.** I ran two full matrices that each changed one position (each covers every pair and triple). Totals are across all 16 schedules.

| Order | Schedules passing | Completed | Reduced | Refused (overloaded) | Worker attempts | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Final: deadline → degrade → bulkhead → retry → attempt-timeout | 16/16 | 1144 | 566 | 0 | 1796 | [matrix](submission_evidence/use_case_7/matrix-20261216-050026-d8d646/matrix.json) |
| A: deadline → **bulkhead → degrade** → retry → attempt-timeout | 16/16 | 1144 | 257 | **309** | 1796 | [matrix](submission_evidence/use_case_7/matrix-20261216-050816-d5a718/matrix.json) |
| B: deadline → degrade → bulkhead → **attempt-timeout → retry** | 16/16 | 1141 | 569 | 0 | **1653** | [matrix](submission_evidence/use_case_7/matrix-20261216-051236-cda540/matrix.json) |

- **Order A (bulkhead outside degrade):** a bulkhead rejection now happens before `degrade` can see it, so 309 users received a plain refusal instead of reduced guidance. Fresh answers were unchanged. Both outcomes are allowed by the case, but reduced guidance is more useful to a user than a refusal, so I prefer my order.
- **Order B (attempt-timeout outside retry):** the 1 s timeout now limits the whole retry sequence instead of each attempt. A slow first attempt uses up the full second and leaves no time to retry, so there were 143 fewer worker attempts and 3 fewer completed answers. In my order, each attempt gets its own 1 s and the outer 2.8 s deadline is the budget that can expire first.
- In both orders the bulkhead slots stay occupied while a retry waits, because retry is inside the bulkhead.

## 7. Recovery and streaming investigation

All runs use the final protections and STREAM settings, a single problem from 5 to 25 s, and a 60 s run.

| Investigation | Command change | Withdrawal processed | Live deleted | Replay deleted | Evidence |
| --- | --- | --- | --- | --- | --- |
| Broker outage, **no outbox** | no `--outbox on`, `--fault broker-outage@5s` | **never** | **false** | **false** | [run](submission_evidence/use_case_7/run-20261216-052227-830f54/summary.md) |
| Broker outage, with outbox | `--fault broker-outage@5s` | 26.22 s | true | true | [run](submission_evidence/use_case_7/run-20261216-052241-3c4e53/summary.md) |
| Reader loses its local state | `--fault consumer-loss@5s` | 26.12 s | true | true | [run](submission_evidence/use_case_7/run-20261216-052308-60158d/summary.md) |
| Compaction | `--compaction on` | 18.22 s | true | true | [run](submission_evidence/use_case_7/run-20261216-052324-e4e4e0/summary.md) |
| Short retention | `--retention 5s` | 18.22 s | true | **no record** | [run](submission_evidence/use_case_7/run-20261216-052343-dbe215/summary.md) |

- **Transactional outbox.** The withdrawal is published at 18 s, in the middle of the broker outage. Without an outbox the publication was refused and lost: the knowledge reader never learned of it, and the withdrawn policy stayed live forever, the most serious failure I found. Users still received all their answers, so this failure is invisible from the caller's side; it is the **delivery versus processing** distinction. The outbox saved the intention to publish and delivered it after recovery, so it was processed at 26.22 s, before the 30 s deadline. This is why `--outbox on` is part of my final design.
- **State recovery and replay.** When the reader lost its local view, its saved position and the stream's journal remained. After recovery it rebuilt the view from the retained history and processed the withdrawal at 26.12 s, still before 30 s.
- **Compaction.** Compaction keeps only the newest record per key. Because the withdrawal is the newest record for `alpha:policy-catalog`, compaction kept it, and older versions could not restore the policy. I did not select an activity-counting reader; such a reader needs the full history, which compaction would remove.
- **Retention.** With 5 s retention, the policy records were deleted from the stream before the rebuild, so the replay view had no policy record at all. The case says a retention setting that leaves no replayable withdrawal fails. I kept the default retention.

## 8. Recommendation and limitations

**Final configuration:**

```bash
python final_project/distributed_ai_lab.py run --use-case 7 --duration 60s \
  --messaging-streaming STREAM --messaging-use events --event-use knowledge \
  --replay on --outbox on --partitioning HASH_MOD \
  --workers 8 --cancel-remote on --runners 4 --runner-capacity 2 \
  --mitigation deadline --mitigation degrade --mitigation bulkhead \
  --mitigation retry --mitigation attempt-timeout \
  --deadline 2.8s --attempt-timeout 1s --max-attempts 2
```

Everything else is at its case default. The same settings with `DIRECTORY` partitioning produced the main protected matrix; the `HASH_MOD` version also passed all 16 schedules with identical numbers.

**Tradeoffs.**
- **Degradation** keeps every response within 3 s, but many users during slow-documents get stored guidance instead of a fresh answer.
- **The bulkhead** protects quick work from slow document work, at the cost of refusing or reducing some work during a surge that would otherwise have succeeded (10 Alpha requests).
- **4 AI workers with 2 slots each** is the maximum allowed by the budget. In a real service this is the most expensive choice.
- **The outbox** prevents losing the withdrawal during a broker outage, at the cost of holding pending records and delaying delivery until recovery.
- **`HASH_MOD`** spreads the effect of a storage outage across both departments instead of concentrating it on Beta, but loses department locality.

**Requirements.** Every fixed requirement in section 1 is **met** by my final configuration for my three matrix problems and the recovery probes. The items marked **not met** are the unprotected comparison, the 5 s retention setting, and the broker outage without an outbox; each is a configuration I rejected.

**Unresolved weaknesses.**
- Fresh answers fall to about 31% for Alpha in the worst schedule (30/98). This meets the 25% rule, but a longer or stronger slowdown could push it below.
- I did not test the per-department **rate limiter** (`rate-limit`), which could protect Beta more directly from an Alpha surge.
- I did not isolate the separate effects of `--cancel-remote on` and 4 AI workers; I chose both as part of the configuration.
- The storage-loss comparison was one run per setting and is outside the assessed menu.
- Prediction (not measured): a real model server's time depends on input length, and workers are chosen by load rather than strict rotation, so real fresh-answer percentages could differ.

**When I would choose differently.** If the departments needed guaranteed separate capacity, I would test the per-department rate limiter or separate worker pools rather than relying on the task-type bulkhead. If document answers were the main value of the service, I would ask for a longer deadline for document tasks instead of returning reduced guidance. If storage outages were part of the required menu, `HASH_MOD` would become an essential choice rather than an improvement.

## 9. Individual contribution and sources

I ran every experiment in this report myself from a clean checkout, using the commands shown, and saved the complete results in `submission_evidence/use_case_7/`. I counted per-department outcomes, withdrawal times and final view records from each run's saved files with a helper script that only reads those files. I interpreted the results and chose the final configuration.

**Sources:** the project README and `use_cases/use_case_7.md`; `LAB_REFERENCE.md` and `TERMINOLOGY.md`; the resilience study guide (Timeouts, Progressive collapse, Five ways to handle too much work, Bulkheads, Graceful degradation, Retries and idempotency, Circuit breakers); the messaging and streaming outline (Temporal decoupling, Transactional outbox, Delivery vs processing, Compaction, State, Reprocessing); and `REAL_AI_SERVICES.md` for the limitations above.
