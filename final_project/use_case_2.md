# Individual report: use case 2 — AI writing assistant

**Report due: December 16, 2026, at 6:30 p.m.** Submit it on the main branch of your group's repository.

- Student name: Evan Haque
- Group: [Group name]
- Repository checkout commit: `d1346ca29db1aa73a3fa8166683501b818af246b` (recorded in every run's `config.json` as `repository_commit`; the checkout was clean when the experiments ran)
- Final exam choice: [Choose one: individual presentation or 100-question multiple-choice quiz]

Presentations will be recorded for later evaluation.

All times in this report are **simulated seconds**. The lab is a deterministic single-machine simulation, so none of these numbers are production measurements.

## 1. My use case and its required outcomes

**The situation.** A person pastes an email draft, asks the assistant to make it more polite, then asks for a shorter second paragraph. They expect to continue from the revision they just received and to find all earlier revisions later.

**The roles.** The *request handler* accepts a request and applies protections. The *AI worker* returns a fixed example revision after a simulated delay. Three *storage nodes* (`n0`, `n1`, `n2`) hold the latest-revision record for each conversation. Two *message readers* consume completion notices: **memory** keeps the newest revision per conversation, and **archive** keeps every revision once. The simulation does not run an AI model, does not check answer quality, and does not exercise the two-record transaction plugin (case 2 uses a single key per conversation).

My case description is in `final_project/use_cases/use_case_2.md` in the supplied course repository. The shared rules are in the project README there.

**Acceptance checklist.** Verdicts refer to my **final configuration** (section 8). "Fresh" means `completed` with an acknowledged write, an immediate read that matches, and a response within the limit. I counted these from `observations.jsonl` in each run and counted archive and memory contents from `state.sqlite3`.

| Required outcome | Schedule or probe | Met / not met / not demonstrated | Evidence and explanation |
| --- | --- | --- | --- |
| All 60 submissions get fresh revisions within 2 s | Baseline | **Met** | 60/60 fresh, slowest 0.34 s. [baseline](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/00-baseline/summary.md) |
| Each revision has an acknowledged distributed write and an immediate matching read | Baseline | **Met** | `write_acknowledged` and `read_matches_write` are true for 60/60 in the baseline's `observations.jsonl`. |
| Archive holds every unique generated revision exactly once by 60 s | Baseline | **Met** | 60 archive records for 60 distinct request IDs in `state.sqlite3`. |
| Memory holds the greatest sequence for each conversation | Baseline | **Met** | All 8 conversations match the highest archived sequence number. A delayed older event never replaced a newer one. |
| All 60 fresh within 6 s during required faults | All 15 fault schedules, protected | **Met** | 60/60 fresh in every schedule, slowest 0.83 s. Table in section 5. |
| A lost worker response may cause a bounded retry but no extra logical revision | A (`lost-reply`) and every schedule containing A | **Met** | 105 worker attempts for 60 logical requests (at most 3 per request), 60 distinct archive records, no duplicate. |
| A slow history reader must not make the conversation wait for the backlog | B (`consumer-slow`) | **Met** | With the stream, the slowest caller response is 0.34 s, the same as the baseline. With DIRECT result handling and protections it was **not** met (15/60 fresh, see section 3). |
| A storage node unreachable must not lose revisions | C (`storage-loss`) | **Met** | 60/60 fresh with `SINGLE_LEADER`. With the default configuration it was **not** met (42/60). Evidence in section 2. |
| No generic reduced response may substitute | All schedules | **Met** | `degraded=0` in every run; every result is a real revision. |
| Archive and memory correct after every schedule | All 16 protected schedules | **Met** | 60 unique archive records and newest-sequence memory in all 16 (counted from each `state.sqlite3`). |
| Unprotected configuration meets the failure requirement | All 15 fault schedules, unprotected | **Not met** | Only B, C, B→C and C→B reach 60/60. The other 11 fall short (15–45 fresh). This is the expected result without retries and is the comparison for the protected matrix. |
| Broker unavailable: no completed revision may be missing from the archive | Single `broker-outage` probe | **Met only with `--outbox on`** | Without an outbox the archive kept 15 of 60; with it, 60 of 60. Section 3. (This probe is outside my three matrix problems.) |
| Late or duplicated delivery handled | `duplicate-delivery` | **Not demonstrated** | The lab rejected `duplicate-delivery` as an unknown problem name, so I did not run it. `--inbox on` is enabled in my final configuration but I have no evidence isolating its effect. |

## 2. Storage and coordination decisions

I changed one setting at a time and ran each both healthy and with `storage-loss` from 5 s to 25 s, in the same stream-based, protected configuration. A table of all runs is in [section 2.1](#21-single-setting-comparisons).

| Topic | My choice | Alternative or relevance | Tradeoff and evidence |
| --- | --- | --- | --- |
| Partitioning | `SLOTS` (the default) | `HASH_MOD`, `KEY_RANGE`, `DIRECTORY` | With `SINGLE_LEADER` all four reached 60/60 under `storage-loss`, so once one leader accepts writes the placement choice did not change the outcome here. In the default (no leader) configuration, conversations 2 and 3 failed, which points at their placement on `n2`. I did not run the placement alternatives without `SINGLE_LEADER`, so I cannot say which alternative would have avoided the problem on its own. |
| Request routing | `FORWARD` (default) | `CLIENT_AWARE`, `DIRECTORY_TIER` | Both alternatives gave the same 42/60 as `FORWARD` under `storage-loss` in the default leader configuration. Knowing the owner more directly cannot help when the owner is the unreachable node. |
| Leader replication | **`SINGLE_LEADER`** | `OWNER`, `MULTI_LEADER`, empty default | The deciding choice. `SINGLE_LEADER` and `MULTI_LEADER` reached 60/60 under `storage-loss`; `OWNER` and the default stayed at 42/60. I chose `SINGLE_LEADER` because a conversation's revisions are a single ordered sequence and one writer avoids concurrent-write conflicts. Cost: one leader is a single point of failure that my test did not exercise, because the unreachable node (`n2`) was not the leader. |
| Replication | `STATE` (default) | `LOG`, `LOG_WITH_SNAPSHOT` | No difference in any measured outcome (42/60 under `storage-loss` in the default leader configuration, 60/60 healthy). These change how copies are kept, not who may write, so they did not affect availability in this workload. |
| Write completion | `ACK_QUORUM` (default) | `ACK_ONE`, `ACK_ALL` | `ACK_ALL` was clearly worse under `storage-loss` (**15/60**) because it needs every copy, including the unreachable one. `ACK_ONE` gave the same 42/60 as the quorum, so the quorum was not the limiting factor. I kept the quorum: it matches `ACK_ONE`'s availability here and avoids acknowledging a write that only one node has. |
| Conflict resolution | `APP_RECONCILE` (default) | `OP_CRDT`, `STATE_CRDT` | Both CRDT modes failed **0/60** even when healthy, with every read mismatching the write. The lab's CRDT modes merge comma-separated token sets, so they do not fit "the newest whole revision replaces the old one". `APP_RECONCILE` replaces by timestamp, which matches this case. |
| Processing guarantees and resume | `AT_LEAST_ONCE`, resume `LOG` (defaults) | `AT_MOST_ONCE`, `EXACTLY_ONCE` | No difference in 60/60 outcomes in either condition. It governs the separate one-step storage operation, not retries of the AI worker, so it is not central to case 2's failures. I did not vary `--resume`. |
| Session models | `READ_OWN_WRITES` (default) | `MONOTONIC_READS`, `NO_SESSION` | No measured difference: all three gave 60/60 fresh, with no mismatching reads, healthy and under `storage-loss`. A person expects the revision just received, so `READ_OWN_WRITES` is the right promise to make even though this workload did not distinguish them. I make no claim that the others would stay correct under a read from a lagging copy. |
| Leader election | `RAFT_STYLE` (default) | `BULLY`, `RING` | `RING` failed under `storage-loss` (**15/60**, 45 writes not acknowledged); `BULLY` and `RAFT_STYLE` reached 60/60. Election matters because the outage changes who can coordinate. I did not investigate why `RING` fails. |
| Atomic commit | `SINGLE_KEY_ONLY` (default) | `TWO_PC`, `SAGA` | **Not exercised.** Case 2 writes one key per conversation and does not run the two-record transaction, so changing this option would not affect the result. |

### 2.1 Single-setting comparisons

Fresh responses out of 60. "Default leader" rows use the empty `--leader-replication` of the starting configuration; the rest use my final stream configuration with the one setting changed. Every command repeats `--use-case 2 --duration 60s --event-use memory --event-use archive` plus the stream and protection flags shown in section 8.

| Setting changed | Healthy run | `storage-loss` run | Healthy / `storage-loss` fresh |
| --- | --- | --- | --- |
| default (`SLOTS`, `FORWARD`, `ACK_QUORUM`, `STATE`, no leader) | [`00-baseline`](submission_evidence/use_case_2/matrix-20261212-020126-95ec66/00-baseline/summary.md) | [`03-storage-loss`](submission_evidence/use_case_2/matrix-20261212-020126-95ec66/03-storage-loss/summary.md) | 60 / 42 |
| `--request-routing CLIENT_AWARE` | [`run-20261212-020252-412f6a`](submission_evidence/use_case_2/run-20261212-020252-412f6a/summary.md) | [`run-20261212-020253-78066c`](submission_evidence/use_case_2/run-20261212-020253-78066c/summary.md) | 60 / 42 |
| `--request-routing DIRECTORY_TIER` | [`run-20261212-020253-3fd7b2`](submission_evidence/use_case_2/run-20261212-020253-3fd7b2/summary.md) | [`run-20261212-020254-c29967`](submission_evidence/use_case_2/run-20261212-020254-c29967/summary.md) | 60 / 42 |
| `--write-completion ACK_ONE` | [`run-20261212-020254-27fe5a`](submission_evidence/use_case_2/run-20261212-020254-27fe5a/summary.md) | [`run-20261212-020254-5600e1`](submission_evidence/use_case_2/run-20261212-020254-5600e1/summary.md) | 60 / 42 |
| `--write-completion ACK_ALL` | [`run-20261212-020255-7f1933`](submission_evidence/use_case_2/run-20261212-020255-7f1933/summary.md) | [`run-20261212-020255-2a083e`](submission_evidence/use_case_2/run-20261212-020255-2a083e/summary.md) | 60 / **15** |
| `--replication LOG` | [`run-20261212-020255-90ccc7`](submission_evidence/use_case_2/run-20261212-020255-90ccc7/summary.md) | [`run-20261212-020256-935c20`](submission_evidence/use_case_2/run-20261212-020256-935c20/summary.md) | 60 / 42 |
| `--replication LOG_WITH_SNAPSHOT` | [`run-20261212-020256-8d443c`](submission_evidence/use_case_2/run-20261212-020256-8d443c/summary.md) | [`run-20261212-020257-918254`](submission_evidence/use_case_2/run-20261212-020257-918254/summary.md) | 60 / 42 |
| `--leader-replication SINGLE_LEADER` | [`run-20261212-020257-e2676b`](submission_evidence/use_case_2/run-20261212-020257-e2676b/summary.md) | [`run-20261212-020257-ffb589`](submission_evidence/use_case_2/run-20261212-020257-ffb589/summary.md) | 60 / **60** |
| `--leader-replication OWNER` | [`run-20261212-020258-05ce4f`](submission_evidence/use_case_2/run-20261212-020258-05ce4f/summary.md) | [`run-20261212-020258-620b74`](submission_evidence/use_case_2/run-20261212-020258-620b74/summary.md) | 60 / 42 |
| `--leader-replication MULTI_LEADER` | [`run-20261212-020258-dfb0a7`](submission_evidence/use_case_2/run-20261212-020258-dfb0a7/summary.md) | [`run-20261212-020259-14acaf`](submission_evidence/use_case_2/run-20261212-020259-14acaf/summary.md) | 60 / **60** |

Runs for the remaining topics (all with `SINGLE_LEADER`, `--outbox on --inbox on`, healthy / `storage-loss`):

| Setting changed | Healthy run | `storage-loss` run | Fresh |
| --- | --- | --- | --- |
| `--partitioning HASH_MOD` | [`run-20261212-020856-236f16`](submission_evidence/use_case_2/run-20261212-020856-236f16/summary.md) | [`run-20261212-020857-e12010`](submission_evidence/use_case_2/run-20261212-020857-e12010/summary.md) | 60 / 60 |
| `--partitioning KEY_RANGE` | [`run-20261212-020857-975748`](submission_evidence/use_case_2/run-20261212-020857-975748/summary.md) | [`run-20261212-020858-14983e`](submission_evidence/use_case_2/run-20261212-020858-14983e/summary.md) | 60 / 60 |
| `--partitioning DIRECTORY` | [`run-20261212-020858-d0afe2`](submission_evidence/use_case_2/run-20261212-020858-d0afe2/summary.md) | [`run-20261212-020858-2557df`](submission_evidence/use_case_2/run-20261212-020858-2557df/summary.md) | 60 / 60 |
| `--session-models NO_SESSION` | [`run-20261212-020859-e05357`](submission_evidence/use_case_2/run-20261212-020859-e05357/summary.md) | [`run-20261212-020859-faee16`](submission_evidence/use_case_2/run-20261212-020859-faee16/summary.md) | 60 / 60 |
| `--session-models MONOTONIC_READS` | [`run-20261212-020859-678b92`](submission_evidence/use_case_2/run-20261212-020859-678b92/summary.md) | [`run-20261212-020900-d3bf60`](submission_evidence/use_case_2/run-20261212-020900-d3bf60/summary.md) | 60 / 60 |
| `--conflicts OP_CRDT` | [`run-20261212-020900-87d811`](submission_evidence/use_case_2/run-20261212-020900-87d811/summary.md) | [`run-20261212-020901-f8b933`](submission_evidence/use_case_2/run-20261212-020901-f8b933/summary.md) | **0** / **0** |
| `--conflicts STATE_CRDT` | [`run-20261212-020901-4fdb95`](submission_evidence/use_case_2/run-20261212-020901-4fdb95/summary.md) | [`run-20261212-020901-2f2221`](submission_evidence/use_case_2/run-20261212-020901-2f2221/summary.md) | **0** / **0** |
| `--leader-election BULLY` | [`run-20261212-020902-add9db`](submission_evidence/use_case_2/run-20261212-020902-add9db/summary.md) | [`run-20261212-020902-b10ae4`](submission_evidence/use_case_2/run-20261212-020902-b10ae4/summary.md) | 60 / 60 |
| `--leader-election RING` | [`run-20261212-020903-d80517`](submission_evidence/use_case_2/run-20261212-020903-d80517/summary.md) | [`run-20261212-020903-304d06`](submission_evidence/use_case_2/run-20261212-020903-304d06/summary.md) | 60 / **15** |
| `--processing-guarantees AT_MOST_ONCE` | [`run-20261212-020903-283d65`](submission_evidence/use_case_2/run-20261212-020903-283d65/summary.md) | [`run-20261212-020904-b92ba2`](submission_evidence/use_case_2/run-20261212-020904-b92ba2/summary.md) | 60 / 60 |
| `--processing-guarantees EXACTLY_ONCE` | [`run-20261212-020904-166ce8`](submission_evidence/use_case_2/run-20261212-020904-166ce8/summary.md) | [`run-20261212-020905-837361`](submission_evidence/use_case_2/run-20261212-020905-837361/summary.md) | 60 / 60 |

**Why `storage-loss` hurt the default (not a measured fact).** In the default run all 18 failed requests were for two conversations (`alpha-conversation-2` and `-3`), arriving between about 5.7 s and 19.3 s, and every one was reported `completed` with `write_acknowledged` false and `read_matches_write` false. The lab's separate result store marked them successful, which is the mismatch the case file warns about. I did not trace the storage code, so my explanation that `n2` owns those two conversations is an inference from the pattern.

## 3. Messaging and streaming

**What the messages carry.** In my final design, a **completion notice** for each generated revision travels on a retained stream. Two independent readers consume it: **memory** (latest revision per conversation) and **archive** (full history). Requests to the AI worker go **directly** (`--messaging-use events`). The caller finishes when the revision is saved, not when the readers catch up.

| Configuration | Purpose and activities | Result and evidence | Benefit / cost |
| --- | --- | --- | --- |
| **STREAM, events** (final) | Result notices on a stream; memory and archive read independently | Healthy 60/60; slow reader (B) 60/60 in the protected matrix | Caller is decoupled from readers. Cost: notices can be lost if the broker is down and no outbox is used (below). |
| DIRECT result handling, default storage, protected | Caller runs memory and archive itself | B (`consumer-slow`) fell from 60/60 unprotected to **15/60** protected; 39 timed out, 6 overloaded. [matrix](submission_evidence/use_case_2/matrix-20261212-014129-0424a0/02-consumer-slow/summary.md) | Simple, but the caller waits for the slowest reader. With a 5 s deadline and retries that wait became timeouts. |
| STREAM, events, default storage, protected | Same as final but without `SINGLE_LEADER` | B back to 60/60. [matrix](submission_evidence/use_case_2/matrix-20261212-020126-95ec66/02-consumer-slow/summary.md) | Shows the stream, not the leader setting, fixed the slow reader. |
| QUEUE for events | A queue event destination supports one activity in this lab | Not run | The case needs both memory and archive reading independently, so a queue cannot serve both. This is from the lab's documentation, not a measurement. |

My reading of why DIRECT plus protection failed under a slow reader is the study guide's point on timeouts that are too short: a request that would have finished gets cut off and retried, adding load. I did not isolate the cause beyond the counts. This ties to the guide's *Temporal decoupling* section: a broker lets the producer finish without the consumer being ready, and moves the durability concern to the broker.

### Stream investigations (retained stream, at least two required)

I investigated four: broker acknowledgments and the outbox, reader state recovery, keys/partitions/consumers, and retention/replay. All use the final protected stream configuration unless stated.

**1. Producer acknowledgments and the outbox, under `broker-outage` from 5 s to 25 s.** Fresh caller responses were 60/60 in all runs, so callers did not notice. The archive did:

| Run | Outbox | Producer acks | Archive records | Memory correct |
| --- | --- | --- | --- | --- |
| [`run-20261212-020800-c444f8`](submission_evidence/use_case_2/run-20261212-020800-c444f8/summary.md) | off | all | **15** of 60 | no (6 of 8 keys) |
| [`run-20261212-020803-f54ebe`](submission_evidence/use_case_2/run-20261212-020803-f54ebe/summary.md) | off | 0 | **15** of 60 | no |
| [`run-20261212-020803-6e86d7`](submission_evidence/use_case_2/run-20261212-020803-6e86d7/summary.md) | off | 1 | **15** of 60 | no |
| [`run-20261212-020801-e2635a`](submission_evidence/use_case_2/run-20261212-020801-e2635a/summary.md) | on | all | 60 of 60 | yes |
| [`run-20261212-020803-51fc37`](submission_evidence/use_case_2/run-20261212-020803-51fc37/summary.md) | on | 1 | 60 of 60 | yes |
| [`run-20261212-020802-0591ad`](submission_evidence/use_case_2/run-20261212-020802-0591ad/summary.md) | on (+ inbox) | all | 60 of 60 | yes |

Producer acknowledgments alone did not help: with no outbox, every setting lost 45 notices that were published while the broker was unavailable. The outbox saved the intention to publish and delivered it after recovery. This is the delivery-versus-processing point: "the caller got a revision" is not "the archive has it".

**2. Reader failure with local state loss (`consumer-loss` from 5 s).**

| Run | State location | State recovery | Archive records |
| --- | --- | --- | --- |
| [`run-20261212-020804-f204ea`](submission_evidence/use_case_2/run-20261212-020804-f204ea/summary.md) | local | none | **46** of 60 |
| [`run-20261212-020805-eccc30`](submission_evidence/use_case_2/run-20261212-020805-eccc30/summary.md) | local | changelog | 60 |
| [`run-20261212-020805-d381da`](submission_evidence/use_case_2/run-20261212-020805-d381da/summary.md) | external | none | 60 |
| [`run-20261212-020806-f40179`](submission_evidence/use_case_2/run-20261212-020806-f40179/summary.md) | external | changelog | 60 |

A reader that keeps its running state locally and has no changelog lost 14 archive records when it crashed. A changelog, or keeping state outside the reader, recovered all of them. The saved cursor is not the same as the saved view; this run shows the view being lost while the cursor survived.

**3. Keys, partitions and consumers, under `consumer-slow`.** I compared `--event-key conversation` with 1 partition and 1 consumer ([`run-20261212-020807-9f802b`](submission_evidence/use_case_2/run-20261212-020807-9f802b/summary.md)), 3 and 2 ([`run-20261212-020806-c60c14`](submission_evidence/use_case_2/run-20261212-020806-c60c14/summary.md)), and 6 and 6 ([`run-20261212-020807-a93ea8`](submission_evidence/use_case_2/run-20261212-020807-a93ea8/summary.md)), and `--event-key request` with 3 and 2 ([`run-20261212-020806-4bfb42`](submission_evidence/use_case_2/run-20261212-020806-4bfb42/summary.md)). All four gave 60/60 fresh responses and 60 archive records. I saw **no measurable difference** in these checks, so I cannot claim an effect of partitioning for this workload. Ordering is only within a partition, which matters for the memory view's "newest wins" rule but was not exercised by a failure here.

**4. Retention and replay** ([`run-20261212-020807-3e92d4`](submission_evidence/use_case_2/run-20261212-020807-3e92d4/summary.md) with 120 s retention and [`run-20261212-020808-14ca43`](submission_evidence/use_case_2/run-20261212-020808-14ca43/summary.md) with 5 s, both `--replay on`). Both gave 60/60 and a correct archive and memory. I did not trigger a new reader that needed the retained history, so **replay is not demonstrated**.

The lab's broker is a simulation. A real system would also need broker metadata, partition leaders, in-sync replicas, and stored log segments, none of which is present here.

### Getting requests to the AI worker

I kept the same case, workload, protection chain, result activities and fault schedule, and compared how requests reach the worker. All runs use `SINGLE_LEADER` and the 5 s deadline protected chain, with no outbox (this applies to the surge runs below too). "Broker outage" is `broker-outage` from 5 s to 25 s.

| Delivery | Healthy: fresh, slowest | Broker outage: fresh | Archive records after outage |
| --- | --- | --- | --- |
| DIRECT requests ([`run-20261212-020740-9af25c`](submission_evidence/use_case_2/run-20261212-020740-9af25c/summary.md), [`run-20261212-020740-0a7179`](submission_evidence/use_case_2/run-20261212-020740-0a7179/summary.md)) | 60, 0.36 s | **60** | 60 |
| QUEUE requests ([`run-20261212-020740-a43fbf`](submission_evidence/use_case_2/run-20261212-020740-a43fbf/summary.md), [`run-20261212-020741-9d06b3`](submission_evidence/use_case_2/run-20261212-020741-9d06b3/summary.md)) | 60, 0.58 s | **15** (45 `dependency-error`) | 15 |
| STREAM requests ([`run-20261212-020741-70c75f`](submission_evidence/use_case_2/run-20261212-020741-70c75f/summary.md), [`run-20261212-020741-30a08c`](submission_evidence/use_case_2/run-20261212-020741-30a08c/summary.md)) | 60, 0.58 s | **15** | 15 |
| STREAM events, my design ([`run-20261212-020742-586ac3`](submission_evidence/use_case_2/run-20261212-020742-586ac3/summary.md), [`run-20261212-020742-97b96c`](submission_evidence/use_case_2/run-20261212-020742-97b96c/summary.md)) | 60, 0.34 s | 60 | **15** (without outbox) |
| STREAM both ([`run-20261212-020742-196a67`](submission_evidence/use_case_2/run-20261212-020742-196a67/summary.md), [`run-20261212-020743-1f16ac`](submission_evidence/use_case_2/run-20261212-020743-1f16ac/summary.md)) | 60, 0.63 s | **15** | 14 |

- **A request that cannot be handed off fails.** When the broker carries requests and is unavailable, 45 of 60 requests had no path to a worker. Retry starts only after a broker delivers the work, so it does not retry a failed handoff.
- **Queuing adds time.** Healthy QUEUE and STREAM request paths took 0.58 s against 0.36 s direct, because each consumer handles one request at a time and the broker polls every 0.1 s. A queue does not make the worker faster.
- **The AI worker call does not need the broker.** Sending requests directly means a broker outage does not stop callers. Notices still need the outbox (investigation 1).
- I did not run a case where a message arrives twice or waits past the caller's deadline, so I make no claim about those from measurements.

**Recommendation:** send requests **directly** and use the stream for result notices, with an outbox.

### Normal demand versus a surge

A `surge` adds two extra submissions per scheduled arrival from 5 s to 25 s, so 150 requests are offered instead of 60. Surge is not in my three matrix problems, so these runs are an exploration, not a change to the failure requirements.

| Run | Offered | Fresh | Other outcomes | Worker attempts | Slowest |
| --- | --- | --- | --- | --- | --- |
| Unprotected, healthy ([`run-20261212-020744-e39501`](submission_evidence/use_case_2/run-20261212-020744-e39501/summary.md)) | 60 | 60 | none | 60 | 0.34 s |
| Unprotected, surge ([`run-20261212-020744-9b2274`](submission_evidence/use_case_2/run-20261212-020744-9b2274/summary.md)) | 150 | 146 | 4 refused as overloaded | 150 | 0.34 s |
| Protected, surge ([`run-20261212-020743-960b75`](submission_evidence/use_case_2/run-20261212-020743-960b75/summary.md)) | 150 | **150** | none | **163** | 0.45 s |

The protected chain absorbed the surge with no refusals. Its retries added 13 worker attempts beyond the 150 requests, which is the extra load the study guide warns retries can create. I did not measure it at a higher surge rate, so this says nothing about where it would collapse.

## 4. My three problems and predictions

I chose the README's three problems, which are also case 2's three essential checks. **Honest note on predictions:** I wrote the predictions below after running the experiments, from the study guide's terminology. They explain the results; they are not blind predictions.

| Problem | What happens and why it matters | CLI name | My prediction |
| --- | --- | --- | --- |
| A | The AI worker finishes but its first reply is not received. The service cannot tell whether the request or the reply was lost, so retrying is only safe if repeating the work gives the same result (*Retries and Idempotency — Is Retrying Safe?*). | `lost-reply` | Without retries, requests whose reply is lost fail. With a bounded retry and an idempotent write, they succeed and no revision is duplicated. |
| B | The history reader processes notices slowly. The caller should not wait for the whole backlog (*Temporal decoupling*). | `consumer-slow` | If the caller waits for the reader (DIRECT), protections with timeouts will cut it off. With a stream the caller finishes first and the backlog drains later. |
| C | Storage node `n2` becomes unreachable; its data is not deleted. A retry cannot succeed if the same unreachable node must accept the write (*When retries are appropriate*). | `storage-loss` | Conversations that depend on `n2` fail, and retries do not help unless another node can accept the write. |

## 5. Experiments and evidence

The command for both matrices is below. The protected one adds the last two lines.

```bash
python final_project/distributed_ai_lab.py matrix --use-case 2 \
  --messaging-streaming STREAM --messaging-use events \
  --event-use memory --event-use archive \
  --leader-replication SINGLE_LEADER --outbox on --inbox on \
  --problems lost-reply consumer-slow storage-loss --duration 60s \
  --mitigation deadline --mitigation retry --mitigation attempt-timeout \
  --deadline 5s --attempt-timeout 500ms --max-attempts 3 \
  --backoff exponential --jitter on
```

- Unprotected matrix (no `--mitigation`, `--deadline`, `--attempt-timeout`, `--max-attempts`, `--backoff`, `--jitter`): [`matrix-20261212-020822-b442de`](submission_evidence/use_case_2/matrix-20261212-020822-b442de/matrix.json)
- Protected matrix: [`matrix-20261212-020826-4a7326`](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/matrix.json)
- Resources are the defaults: 2 AI workers, 2 computations each, 4 application workers; within the project limits. I did not increase any capacity.

"Fresh" counts requests that completed within 6 s with an acknowledged write and a matching read. Every request was accounted for; there were no pending requests in any schedule. Unfresh requests in the unprotected matrix were `dependency-error` responses.

| Schedule | Prediction | Without protections: outcome and evidence | With protections: outcome and evidence |
| --- | --- | --- | --- |
| No problem | 60 fresh | 60/60 fresh, see [00-baseline](submission_evidence/use_case_2/matrix-20261212-020822-b442de/00-baseline/summary.md) | 60/60 fresh, see [00-baseline](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/00-baseline/summary.md) |
| A | Many fail: nothing retries the lost reply | 15/60 fresh, see [01-lost-reply](submission_evidence/use_case_2/matrix-20261212-020822-b442de/01-lost-reply/summary.md) | 60/60 fresh, see [01-lost-reply](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/01-lost-reply/summary.md) |
| B | Caller unaffected (DIRECT reader would block it; STREAM decouples) | 60/60 fresh, see [02-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020822-b442de/02-consumer-slow/summary.md) | 60/60 fresh, see [02-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/02-consumer-slow/summary.md) |
| C | Conversations owned by n2 fail unless another node can lead | 60/60 fresh, see [03-storage-loss](submission_evidence/use_case_2/matrix-20261212-020822-b442de/03-storage-loss/summary.md) | 60/60 fresh, see [03-storage-loss](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/03-storage-loss/summary.md) |
| A→B | Fails like A | 15/60 fresh, see [04-lost-reply-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020822-b442de/04-lost-reply-then-consumer-slow/summary.md) | 60/60 fresh, see [04-lost-reply-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/04-lost-reply-then-consumer-slow/summary.md) |
| A→C | Fails like A | 15/60 fresh, see [05-lost-reply-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020822-b442de/05-lost-reply-then-storage-loss/summary.md) | 60/60 fresh, see [05-lost-reply-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/05-lost-reply-then-storage-loss/summary.md) |
| B→A | Fails like A, slower | 30/60 fresh, see [06-consumer-slow-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020822-b442de/06-consumer-slow-then-lost-reply/summary.md) | 60/60 fresh, see [06-consumer-slow-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/06-consumer-slow-then-lost-reply/summary.md) |
| B→C | Same as C | 60/60 fresh, see [07-consumer-slow-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020822-b442de/07-consumer-slow-then-storage-loss/summary.md) | 60/60 fresh, see [07-consumer-slow-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/07-consumer-slow-then-storage-loss/summary.md) |
| C→A | Both A and C | 30/60 fresh, see [08-storage-loss-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020822-b442de/08-storage-loss-then-lost-reply/summary.md) | 60/60 fresh, see [08-storage-loss-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/08-storage-loss-then-lost-reply/summary.md) |
| C→B | Same as C | 60/60 fresh, see [09-storage-loss-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020822-b442de/09-storage-loss-then-consumer-slow/summary.md) | 60/60 fresh, see [09-storage-loss-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/09-storage-loss-then-consumer-slow/summary.md) |
| A→B→C | Dominated by A | 15/60 fresh, see [10-lost-reply-then-consumer-slow-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020822-b442de/10-lost-reply-then-consumer-slow-then-storage-loss/summary.md) | 60/60 fresh, see [10-lost-reply-then-consumer-slow-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/10-lost-reply-then-consumer-slow-then-storage-loss/summary.md) |
| A→C→B | Dominated by A | 15/60 fresh, see [11-lost-reply-then-storage-loss-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020822-b442de/11-lost-reply-then-storage-loss-then-consumer-slow/summary.md) | 60/60 fresh, see [11-lost-reply-then-storage-loss-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/11-lost-reply-then-storage-loss-then-consumer-slow/summary.md) |
| B→A→C | Dominated by A | 30/60 fresh, see [12-consumer-slow-then-lost-reply-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020822-b442de/12-consumer-slow-then-lost-reply-then-storage-loss/summary.md) | 60/60 fresh, see [12-consumer-slow-then-lost-reply-then-storage-loss](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/12-consumer-slow-then-lost-reply-then-storage-loss/summary.md) |
| B→C→A | Dominated by A | 45/60 fresh, see [13-consumer-slow-then-storage-loss-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020822-b442de/13-consumer-slow-then-storage-loss-then-lost-reply/summary.md) | 60/60 fresh, see [13-consumer-slow-then-storage-loss-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/13-consumer-slow-then-storage-loss-then-lost-reply/summary.md) |
| C→A→B | Dominated by A | 30/60 fresh, see [14-storage-loss-then-lost-reply-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020822-b442de/14-storage-loss-then-lost-reply-then-consumer-slow/summary.md) | 60/60 fresh, see [14-storage-loss-then-lost-reply-then-consumer-slow](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/14-storage-loss-then-lost-reply-then-consumer-slow/summary.md) |
| C→B→A | Dominated by A | 45/60 fresh, see [15-storage-loss-then-consumer-slow-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020822-b442de/15-storage-loss-then-consumer-slow-then-lost-reply/summary.md) | 60/60 fresh, see [15-storage-loss-then-consumer-slow-then-lost-reply](submission_evidence/use_case_2/matrix-20261212-020826-4a7326/15-storage-loss-then-consumer-slow-then-lost-reply/summary.md) |

**Reading the table.**
- Without protections, **every schedule containing A is hurt** (15, 30, or 45 fresh) and no other schedule is. The number of failed requests follows how many of the 3 problems include A and when it starts: 45 fail when A is active from the start, 30 when it starts second, 15 when third.
- Protections bring every schedule to 60/60 and the slowest response to 0.83 s (limit 6 s). Worker attempts rise from 60 to 75–105 (up to 3 per request) in schedules that contain A. Archive and memory were correct in all 32 runs.
- B and C alone do not fail here because my final configuration already contains the stream (for B) and `SINGLE_LEADER` (for C). Earlier runs with weaker configurations show both failing:

| Earlier configuration | Evidence | Result |
| --- | --- | --- |
| Default storage, DIRECT, unprotected | [`matrix-20261212-014105-215a5a`](submission_evidence/use_case_2/matrix-20261212-014105-215a5a/matrix.json) | A 15, B 60, C **42** |
| Default storage, DIRECT, protected | [`matrix-20261212-014129-0424a0`](submission_evidence/use_case_2/matrix-20261212-014129-0424a0/matrix.json) | A 60, B **15**, C 42 |
| Default storage, STREAM, protected | [`matrix-20261212-020126-95ec66`](submission_evidence/use_case_2/matrix-20261212-020126-95ec66/matrix.json) | A 60, B 60, C **42** |
| `SINGLE_LEADER`, STREAM, protected, no outbox | [`matrix-20261212-020408-e4a2db`](submission_evidence/use_case_2/matrix-20261212-020408-e4a2db/matrix.json) | 60 in all 16 schedules |
| `SINGLE_LEADER`, STREAM, unprotected, no outbox | [`matrix-20261212-020710-35401a`](submission_evidence/use_case_2/matrix-20261212-020710-35401a/matrix.json) | A 15, B 60, C 60 |

This sequence is the argument for the final design: retries fix A, the stream fixes B, and `SINGLE_LEADER` fixes C. No single change fixes all three.

## 6. Protection order

My chain, outermost first: **`deadline → retry → attempt-timeout`**, with `--deadline 5s --attempt-timeout 500ms --max-attempts 3 --backoff exponential --jitter on`.

- The **deadline** surrounds everything: it covers all attempts and the waits between them, so the caller's total budget is bounded.
- **Retry** surrounds each attempt and its backoff wait.
- The **attempt timeout** surrounds one worker call only.

I changed the order while keeping every other setting the same, and ran **full 16-schedule matrices** (so it covers every pair and triple) for each. All use `SINGLE_LEADER`, the stream, and no outbox.

| Order, outermost first | Deadline | Fresh in `lost-reply` (A) | A→B→C | Slowest response (A) | Evidence |
| --- | --- | --- | --- | --- | --- |
| deadline → retry → attempt-timeout | 5 s | 60 | 60 | 0.83 s | [`matrix-20261212-020408-e4a2db`](submission_evidence/use_case_2/matrix-20261212-020408-e4a2db/matrix.json) |
| retry → deadline → attempt-timeout | 5 s | 60 | 60 | 0.83 s | [`matrix-20261212-020538-9f4c99`](submission_evidence/use_case_2/matrix-20261212-020538-9f4c99/matrix.json) |
| **attempt-timeout → retry → deadline** | 5 s | **15** | **15** | 0.50 s | [`matrix-20261212-020543-7b27a8`](submission_evidence/use_case_2/matrix-20261212-020543-7b27a8/matrix.json) |
| deadline → retry → attempt-timeout | **700 ms** | 47 | 47 | **0.70 s** | [`matrix-20261212-020714-3696b3`](submission_evidence/use_case_2/matrix-20261212-020714-3696b3/matrix.json) |
| retry → deadline → attempt-timeout | **700 ms** | 47 | 47 | **1.10 s** | [`matrix-20261212-020718-1b4758`](submission_evidence/use_case_2/matrix-20261212-020718-1b4758/matrix.json) |

- **Attempt-timeout outermost breaks retry.** The 500 ms limit then surrounds the whole retry loop. When the first reply is lost, the limit expires at 0.50 s before the retry can finish, so 45 requests time out. This is an interpretation of the 0.50 s timeouts; I did not read the lab code. It matches the study guide: a timeout that is too short kills work that would have succeeded.
- **The deadline's position did not matter at 5 s.** The first two rows are identical in every one of the 16 schedules, because no request needed anywhere near 5 s (slowest 0.83 s). That test could not show a difference.
- **A tighter deadline does show it.** With a 700 ms deadline, the outer deadline stopped work at exactly 0.70 s, while the inner deadline gave each attempt its own 700 ms and let a request run to 1.10 s, past the caller's stated 700 ms budget. The count of fresh responses was the same (47) because both run well under the 6 s limit; the difference is **which timeout expires first**. This matches the guide's example of retries exceeding the overall timeout when the limit is not propagated.
- **Resources held.** With the deadline outermost, the queue slot and capacity are released as soon as the deadline ends; with retry outermost, an attempt can keep its slot through backoff waits. I did not enable `queue`, so I did not measure slot holding directly.

## 7. Recovery and streaming investigation

Section 3 reports four stream investigations: broker acknowledgments with the outbox, reader state recovery, keys/partitions/consumers, and retention/replay. What matters for case 2:

- **Delivery versus completed processing.** The caller can receive a fresh revision while its notice is still waiting, or never published at all. During a broker outage without an outbox, 60 callers succeeded and only 15 archive records existed. The case's requirement (every revision in the archive by 60 s) was **not met** until the outbox was enabled.
- **Reader recovery.** A reader that loses local state without a changelog lost 14 of 60 archive records. Changelog recovery, or external state, restored all 60. "Saved cursor" and "saved view" are different things.
- **Late and out-of-order events.** The memory view applies a sequence check, so an older delivered event never replaced a newer one. This held in every run: memory matched the newest archived sequence for all 8 conversations. I did not run `late-events`, so **late-data handling and time windows are not demonstrated**.
- **Replay.** Not demonstrated (section 3).
- **Duplicates.** `duplicate-delivery` is not a problem name in this lab, so duplicates were not tested. `--inbox on` is enabled but its effect is not isolated.

## 8. Recommendation and limitations

**Final configuration** (the command in section 5, protected):

```bash
python final_project/distributed_ai_lab.py run --use-case 2 --duration 60s \
  --messaging-streaming STREAM --messaging-use events \
  --event-use memory --event-use archive \
  --leader-replication SINGLE_LEADER --outbox on --inbox on \
  --mitigation deadline --mitigation retry --mitigation attempt-timeout \
  --deadline 5s --attempt-timeout 500ms --max-attempts 3 \
  --backoff exponential --jitter on
```

Everything else is at its default (`SLOTS`, `FORWARD`, `ACK_QUORUM`, `STATE`, `APP_RECONCILE`, `READ_OWN_WRITES`, `RAFT_STYLE`, `AT_LEAST_ONCE`).

**Tradeoffs.**
- **Retry** fixes lost replies at the cost of extra worker attempts (105 instead of 60 in the worst schedules) and depends on the write being safe to repeat.
- **The stream** decouples callers from history at the cost of eventual consistency: the archive and memory trail the caller, and a lost notice is invisible to the caller.
- **The outbox** prevents losing notices during a broker outage at the cost of holding pending records (up to the 200-record limit) and delaying delivery until recovery.
- **`SINGLE_LEADER`** keeps one ordered writer, at the cost of a single point of failure.

**Requirements.** Every fixed requirement in section 1 is **met** for the three matrix problems in my final configuration, **except** the items marked not demonstrated (duplicate delivery, late data and replay) and the unprotected comparison, which is intentionally not met.

**Unresolved weaknesses.**
- I never made the leader unreachable. `storage-loss` always affects `n2`, so I have not shown what `SINGLE_LEADER` does when the leader itself fails. The lab's election setting (`RAFT_STYLE`) was not tested for that case.
- `MULTI_LEADER` also reached 60/60 in a single run, but I did not run its full matrix or check its conflict behavior.
- The lab does not test answer quality, and its worker returns the same fixed answer on retry. A real model might produce a different answer on retry, so real retries would need the idempotency to cover the *content* of the revision. This is a prediction, not a measurement.
- The tight-deadline comparison used one deadline value. The surge test used one surge rate.

**When I would choose differently.** If the case needed several departments to edit the same conversation (as in case 3), I would use a multi-writer mode with a merge rule. If broker outages were more likely than storage outages, I would put more emphasis on the outbox and its limit. If callers needed history updates visible immediately, I would accept DIRECT result handling and a longer deadline.

## 9. Individual contribution and sources

**What I did.**
- Read the project instructions, the use case description and the course study guide, and proposed which experiments to run.
- Set up the lab's Python environment and ran every command in this report, after I approved each step.
- Wrote small scripts to count fresh responses, archive records and memory contents from each run's `observations.jsonl` and `state.sqlite3`, and compared runs against each other.
- Flagged limits it found: the unknown `duplicate-delivery` problem name, the unverified explanations noted below, and the size of the evidence folder.t.

**Limits.** Every number in the tables was computed from the run folders linked in this report. The explanations of *why* some results happened are interpretations and are marked as such. The assistant did not read the lab's source to confirm two of them: why an outermost `attempt-timeout` breaks retries, and why conversations 2 and 3 failed in the default configuration. The section 4 predictions were written after the runs, as noted there.

Evidence is under `final_project/submission_evidence/use_case_2/`. Each claim links to its run folder (`summary.md`, with `config.json`, `observations.jsonl` and `state.sqlite3` alongside).
