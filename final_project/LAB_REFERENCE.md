# Lab reference: options and investigations

Use this reference when you need an explanation of an option or a comparison. The project requirements and submission instructions are in the [project README](README.md). Run `python final_project/distributed_ai_lab.py run --help` for the complete option list.

## The ten distributed storage and coordination choices along the request flow

The system uses the ten supplied storage and coordination plugins. You select their behavior through command-line options.

| When a request needs a decision | CLI option | Plain-English question |
| --- | --- | --- |
| Find the right place for a record | `--partitioning` | Which node owns this key? Does the key choice spread work or concentrate it? |
| Reach that place | `--request-routing` | Does the caller know the location, ask a directory, or let a node forward the request? |
| Decide who may accept an update | `--leader-replication` | Can one writer, several writers, or any node accept it? `OWNER` delegates to ordinary owner routing. |
| Replace a leader | `--leader-election` | How is a coordinator chosen when communication changes? |
| Maintain copies | `--replication` | Do nodes copy current values, replay changes, or also use a snapshot? |
| Decide when a write is acknowledged | `--write-completion` | How many copies must acknowledge before the caller is told it succeeded? |
| Reconcile competing updates | `--conflicts` | Should independent additions be merged, or should the application resolve a replacement? |
| Resume uncertain work | `--processing-guarantees`, `--resume` | May a step be repeated, and what information is used to resume it? |
| Read after earlier activity | `--session-models` | What does a reader expect to see after earlier reads or its own writes? |
| Coordinate two records | `--atomic-commit` | Must both changes succeed together, or can an earlier change be compensated? |

For example, these are valid overrides; they are **not a solution**:

```bash
python final_project/distributed_ai_lab.py run --use-case 2 \
  --partitioning SLOTS --request-routing CLIENT_AWARE \
  --leader-replication OWNER --replication LOG \
  --write-completion ACK_QUORUM --conflicts APP_RECONCILE \
  --processing-guarantees AT_LEAST_ONCE --resume LOG \
  --session-models READ_OWN_WRITES --leader-election RAFT_STYLE \
  --atomic-commit SINGLE_KEY_ONLY
```

Discuss all ten decisions. It is acceptable to say a topic is not central to your case, provided you identify why. For example, only cases 5 and 6 execute the two-key transaction exercise. Changing `--atomic-commit` in case 1 is not evidence of a transaction tradeoff. Change at least **three relevant storage or coordination choices**, one at a time initially, and use observations to defend your final combination.
## Choose what messaging is for

The messaging/streaming plugin is provided in `week06/messaging_streaming.py`. The request-handling code in `distributed_ai_lab.py` uses it to deliver work and events for the activities you select. Choose those activities with command-line flags.

First choose the transport:

| Option | What happens | Main question |
| --- | --- | --- |
| `--messaging-streaming DIRECT` | Call the selected activity directly; no broker history is kept. | Is the immediate dependency and potential waiting acceptable? |
| `--messaging-streaming QUEUE` | Hold work until a matching worker finishes, then remove it. Workers share the work. | Do you mainly need work distribution and buffering? |
| `--messaging-streaming STREAM` | Retain records. Each reader group has its own place in each partition. | Do independent readers or later replay justify retained history? |

Then choose where it applies:

- `--messaging-use requests`: the transport carries requests to AI workers. Selected result activities run directly.
- `--messaging-use events`: requests go directly to AI workers; the transport carries result and supplied policy events.
- `--messaging-use both`: use the transport for work and events.

Select any supported result activities with repeated `--event-use` options:

| Activity | Supplied behavior |
| --- | --- |
| `archive` | Keep the full event envelope for later inspection. Each processed delivery adds a record, so a repeated delivery that is not suppressed appears as a second record. Each record retains the original event ID. |
| `notifications` | Record a simulated notification. It never sends email or messages to real people. Like the archive, it adds one record per processed delivery, so an unsuppressed repeat becomes a second notification. |
| `knowledge` | Maintain a latest-value view and respect versioned withdrawals. |
| `metrics` | Count activity in the selected time windows. |
| `memory` | Maintain the latest conversation value, ignoring older versions. |
| `usage` | Record one fictional credit effect per answer delivery, unless duplication is prevented. |
| `none` | Disable all supplied result activities. Use this option by itself. |

If you omit `--event-use`, the starting activities are metrics, memory, and usage. These are examples, not required purposes. For QUEUE result events, choose at most one activity: a queue distributes work rather than keeping an independent history for each reader. STREAM supports multiple activities. Work delivery and result activity are distinct logical destinations even when both use the selected transport.

For example, use a queue only to distribute document jobs:

```bash
python final_project/distributed_ai_lab.py run --use-case 4 \
  --messaging-streaming QUEUE --messaging-use requests --event-use none \
  --outbox on --inbox on
```

Or use a retained stream for a history and notifications:

```bash
python final_project/distributed_ai_lab.py run --use-case 5 \
  --messaging-streaming STREAM --messaging-use events \
  --event-use archive --event-use notifications --outbox on --inbox on
```

Explain your purpose before choosing the transport. You can describe a further application purpose in your report, but clearly separate a proposed extension from a supplied behavior you actually measured.

### Getting requests to an AI worker

A user cannot receive an answer until their request reaches a worker and the worker finishes. Think about that trip separately from sending the later completion notice to an archive or another reader.

| What can happen on the way to the worker? | What to consider |
| --- | --- |
| **The message service is unavailable.** | With a queue or stream, the service may be unable to hand off a request. An outbox can save the intention to send it later, but waiting until recovery can still exceed the user's deadline. A direct request does not use the broker for this trip. |
| **A message is lost before the worker receives it.** | A sender may believe a request was handed off even though it was not stored. In the lab, this can happen during a broker outage when no acknowledgment is requested. Check whether the worker actually started, not just whether sending appeared to succeed. |
| **Too many requests arrive at once.** | Workers have limited capacity. Requests may wait, be refused, or time out. A queue can absorb a short burst, but it does not make the worker faster, and an excessive backlog can make answers too late to be useful. |
| **A message is delivered more than once.** | The same piece of work may reach a worker repeatedly. The service must consider duplicate work and any repeated effects. A repeated click by a user is a separate submission, even if it refers to the same logical purchase. |
| **The worker's reply does not arrive.** | The worker may have finished even though the service did not receive its response. Trying again can increase the number of worker attempts. This is different from a message that never reached the worker. |
| **The caller stops waiting.** | A queued request may reach the worker after the caller's deadline. A timed-out caller also does not necessarily mean work already started elsewhere has stopped. Check the saved outcomes and capacity use. |

For your case, **compare direct request delivery with a queue or stream carrying requests**. Keep the same use case, workload, protections, result activities, and fault schedule so the comparison is meaningful. You may use runs already required for another part of the project. If your case needs independent result readers, one useful comparison is STREAM with `--messaging-use events` versus the same STREAM settings with `--messaging-use both`; this changes whether requests go through the stream while keeping the result readers on it. If you compare DIRECT with QUEUE using `--messaging-use requests`, the selected result activities run directly in both. Explain the effect on request waiting, completion, and any work still pending; the final design may use direct requests if it meets the requirements.

Also examine an **unusual surge in requests**. The `surge` fault adds four submissions at each scheduled arrival in case 1 and two in other cases while it is active; it increases demand offered to the service, not necessarily the number of requests that reach a worker. Compare a normal run with a surge run and examine how your chosen capacity and protections affect waiting, refusals, timeouts, and worker attempts. Retries can create additional worker attempts on top of the incoming demand. If your selected matrix already includes `surge`, reuse its baseline and single-surge runs. Otherwise run one additional single-surge experiment with the same base workload and resource budget. For a case whose assessed problem menu does not include surge, treat this extra run as an exploration; it does not change that menu or its failure-service requirements.

To start that surge at five simulated seconds and remove it at 25 seconds, add `--fault surge@5s --recover-at 25s` to a `run` command. Use the observation period required for your case. Each run automatically receives its own evidence folder. Keep the other settings the same as the normal run you compare it with.

For example, these two writing-assistant runs change only how requests reach the worker. Both use the same temporary broker outage and the same direct memory and archive activities. They illustrate a comparison, not a guaranteed passing configuration:

```bash
python final_project/distributed_ai_lab.py run --use-case 2 --duration 60s \
  --messaging-streaming DIRECT --messaging-use requests \
  --event-use memory --event-use archive \
  --fault broker-outage@5s --recover-at 25s \
  --mitigation deadline --deadline 6s

python final_project/distributed_ai_lab.py run --use-case 2 --duration 60s \
  --messaging-streaming QUEUE --messaging-use requests \
  --event-use memory --event-use archive \
  --fault broker-outage@5s --recover-at 25s \
  --mitigation deadline --deadline 6s
```

The outage affects the queue handoff in the second run; it does not affect the direct request path in the first. You can compare the queue run with another queue run using `--outbox on` to investigate saved handoff intentions. In this lab, the ordered request-retry protection starts **after** a queued or streamed request is delivered to the work handler; selecting retry alone does not retry a failed broker handoff. A queue acknowledges a work message after the handler finishes, even if the handler returns a failure. Do not assume it will automatically redeliver failed worker calls.

When a queue or stream carries requests, each consumer handles one request message at a time, across all the partitions it owns, and keeps it until the AI worker finishes or the caller gives up. The broker is checked every 0.1 simulated seconds. So the number of requests in progress through the broker is limited by `--consumers` and `--partitions`, not only by `--runners`, and requests in a busy partition wait behind the one being handled. This waiting can increase response time even when AI workers have spare capacity. Explain it when comparing request delivery paths.

The lab simulates these activities and delays on one machine. Its outbox is local to the lab; it does not establish the behavior of a real broker after a machine crash. A broker accepting a message, a worker starting it, and a user receiving a completed answer are separate outcomes.
## Introduce three problems

Select three distinct problems from your case's permitted menu. Also cover its essential single-problem checks; matching matrix runs count. Explain how each problem affects your chosen path using the reading's terminology. If an option does not affect that path, demonstrate that and use a relevant comparison; it does not waive any required outcome.

Use [Study-guide terminology and the simulator](TERMINOLOGY.md) for the exact reading sections, explanations, and protection names. The first column names the concept from the readings; the last column gives the lab's command identifier. These identifiers are not names taken from the study guide.

| Study-guide connection | What happens in plain English | Problem flag |
| --- | --- | --- |
| **Timeouts** | AI worker computation takes eight times as long. | `ai-worker-slow` |
| **Timeouts / Progressive Collapse** | Document preparation takes three additional seconds and holds capacity longer. | `slow-documents` |
| **When retries are appropriate / Circuit breakers** | The last configured AI worker refuses new attempts until recovery. Computations already in progress are not stopped by this fault. Other workers remain available; no AI software or stored data is deleted. | `ai-worker-unavailable` |
| **Five ways to handle too much work / Thundering Herds** | Each scheduled arrival produces four extra submissions in case 1 and two in the other cases. This simulates increased demand, not every herd mechanism. | `surge` |
| **Retries and Idempotency — Is Retrying Safe?** | The first worker response is not received after computation, before the application result is committed. | `lost-reply` |
| **Temporal decoupling / Transactional outbox** | The broker cannot accept or deliver messages. | `broker-outage` |
| **Temporal decoupling / Delivery vs processing** | A reader takes two seconds instead of 0.02 seconds to handle a message. | `consumer-slow` |
| **Delivery vs processing / Message replay** | Readers stop and their local views are lost; saved positions and the journal remain. | `consumer-loss` |
| **Delivery guarantees / Idempotent operations** | An event appears twice with the same identity. | `duplicate-events` |
| **Time Windows; Out-of-Sequence Events** | While the fault is active, the first publication attempt for every third distinct message is delayed by eight seconds. Requests and completion events both count. The original occurrence time is retained; later messages may arrive first. A refused attempt is retried without another fault delay. DIRECT delivery is unaffected. In `summary.json`, `delayed_publications` counts messages that actually arrived late; `delayed_attempts_not_stored` counts delayed attempts the broker then refused or lost. | `late-events` |
| **Dead letter queue** | A completion message has an unsupported format. | `poison-event` |
| **When retries are appropriate**, with storage replication and request routing | Storage node n2 is temporarily unreachable. Stored data is not deleted. | `storage-loss` |
| Storage replication and conflict resolution | A network partition separates n2 from n0/n1. | `network-split` |
| **Message-broker Replication / Produce Requests; Fetch Requests** | Only the broker leader is in sync, affecting acknowledgment conditions. | `replica-lag` |

Start a problem at a chosen simulated time:

For example, `--fault ai-worker-unavailable@5s --recover-at 25s` makes one AI worker unavailable for new attempts from 5 to 25 simulated seconds. This exercises **When retries are appropriate** and **Circuit breakers**. To simulate slow service instead, use `--fault ai-worker-slow@5s`, which exercises **Timeouts**.

To combine three problems in the writing-assistant case:

```bash
python final_project/distributed_ai_lab.py run --use-case 2 \
  --fault lost-reply@5s --fault consumer-slow@10s --fault storage-loss@15s \
  --recover-at 25s --duration 60s
```

Problems **overlap**: the first remains active when the next begins. All selected problems are removed at `--recover-at`. Recovering components may still need time to catch up. Changing the order changes the history of the system. `--fault` does not activate a mitigation automatically.
## Apply protections in an order you can explain

Repeat `--mitigation` in the order you want the request to enter the protections. The **first is outermost**: it surrounds everything that follows. Results return through the protections in reverse order.

For example:

```text
deadline → queue → retry → circuit-breaker → attempt-timeout → worker
```

Here the total deadline includes waiting in the queue, retries, and attempts. The queue slot remains held while retry waits. The circuit breaker sees each attempted call. A retry outside the queue would release its queue slot between attempts. If the attempt timeout surrounds retry instead, it limits the whole inner retry sequence.

| Protection | Behavior and associated settings |
| --- | --- |
| **Timeout propagation across service calls** (`deadline`) | Use the request's original arrival time plus `--deadline`, such as `5s`. The caller also stops waiting for broker-dispatched work when this budget expires; expired queued jobs are discarded when later read. |
| **Pattern: Timeout** (`attempt-timeout`) | Allow `--attempt-timeout`, such as `500ms`, for the inner operation each time this wrapper is entered. |
| **Retry limits / Exponential backoff / Jitter** (`retry`) | Try inner work up to `--max-attempts` total attempts. Choose `--backoff fixed\|exponential`, `--jitter on\|off`, and `--retry-policy transient\|all`. Retries rotate runners. Retry behaves the same under every `--processing-guarantees` mode; that option governs only the supplied one-step storage workflow. |
| **Load shedding / Leaky bucket and token bucket** (`rate-limit`) | Limit each tenant with `--rate-limit` and `--rate-policy token-bucket\|leaky-bucket`. Excess work is rejected. |
| **Five ways to handle too much work — queuing** (`queue`) | Bound active operations with `--workers`, and waiting operations with `--queue-limit`. A full queue sheds new work. This is distinct from a broker work queue. |
| **Back pressure** (`backpressure`) | Observe inner overload/circuit refusals and make later requests from that tenant wait before submitting again. It must surround the protection whose feedback it should see. |
| **Circuit breakers** (`circuit-breaker`) | Stop calling a repeatedly failing runner. Set `--breaker-threshold` and `--breaker-cooldown`; later allow one trial call. Capacity rejections alone do not open it. |
| **Bulkheads** (`bulkhead`) | Give quick and document tasks separate admission allowances, each half of `--workers` with a minimum of one. No waiting queue is added. |
| **Graceful degradation** (`degrade`) | Return a clearly marked reduced response when inner work fails: stored guidance is available, but no fresh grounded answer was produced. |
| **Idempotent operations** (`idempotency`) | Join repeated in-flight request IDs and reuse their recorded outcome within this run. This is separate from deduplicating event delivery. |

Other options protect specific boundaries and are **not rearrangeable middleware**:

- `--cancel-remote on` lets cancellation release simulated AI worker capacity. With it off, a timed-out caller can leave remote work running.
- `--outbox on` saves publication intent before sending. For result events it shares a local transaction with saving the result. For work messages it saves the work envelope before handing it to the broker.
- `--pending-limit` bounds admission when the outbox is enabled; an extended outage cannot imply unlimited accepted pending work.
- `--inbox on` or `--idempotent-consumers on` deduplicates event effects. Supplied local views update the effect, receipt, and cursor in one transaction. External worker execution is a separate boundary and also needs application idempotency.
- `--dead-letter on` quarantines an invalid completion event after `--max-attempts` deliveries so later records can proceed. Quarantine is not successful processing.
- `--runners` and `--runner-capacity` change supplied capacity. They represent provisioned resources, not an automatic cloud scaling service.

Moving options such as `--outbox` earlier in the command does not move a transaction boundary. Moving repeated `--mitigation` options **does** change the request chain.
## Messaging and streaming investigation

Every student must make a messaging decision supported by a comparison. A final DIRECT design is acceptable only if it meets every requirement of your case. First compare it with a meaningful QUEUE or STREAM configuration. Identify what the messages represent and who consumes them.

If you select a retained stream, choose at least two of these investigations. If your case can meet its required outcomes without a retained stream, perform a smaller stream comparison and explain the decision. A case that requires a replayable source cannot omit that capability merely because DIRECT is cheaper.

| Investigation | Flags and evidence |
| --- | --- |
| Work distribution versus independent readers | Compare QUEUE and STREAM; select activities with `--event-use`. A queue removes finished work; a stream retains it for other readers. |
| Keys, partitions, and parallelism | Change `--event-key conversation\|request`, `--partitions`, and `--consumers`. A worker can own multiple partitions; extra workers beyond the partition count remain idle. Ordering is within a partition, not global. |
| Time and windows | Compare `--time-basis event\|append\|processing` under `late-events`. Use equal `--window-size` and `--window-advance` for tumbling windows; a smaller advance creates hopping windows. |
| Late data | Compare `--late-policy drop\|revise` and `--allowed-lateness`. Check window revisions and dropped updates. The teaching watermark is the greatest timestamp seen by a reader, not a production distributed watermark algorithm. |
| State and recovery | Compare `--state-location local\|external` and `--state-recovery none\|changelog` under `consumer-loss`. A saved cursor is not the running total or current view. |
| Retention and replay | Change `--retention` and enable `--replay on`. The new reader rebuilds a memory view from retained non-work events; it does not ask AI workers to generate new reports or replay charges. |
| Compaction and deletion | With STREAM result events, compare `--compaction on\|off`. It retains the latest appended record per key, including withdrawals. Examine what a rebuild can and cannot recover. Compaction is disallowed for delivery of requests to AI workers. |
| Producer acknowledgments | Compare `--producer-acks 0\|1\|all` and `--min-in-sync` under broker outage/replica lag. Broker “all” means the eligible in-sync set; it is not the storage-write quorum setting. |

A suggested knowledge/history exploration is:

```bash
python final_project/distributed_ai_lab.py run --use-case 7 --duration 60s \
  --messaging-streaming STREAM --messaging-use events \
  --event-use knowledge --event-use archive --event-key conversation \
  --outbox on --inbox on --compaction on --retention 120s --replay on
```

Explain why compaction can fit a latest-value view yet undermine a complete audit history. Similarly, overlapping windows may count the same event several times; adding all window totals is not a valid count of unique completed requests.

Relate your observations to the messaging and streaming outline. Explain where a real system would need broker metadata, partition leaders, in-sync replicas, storage segments/indexes, change-data capture, stream/table enrichment, repartitioning, or joins. This lab provides a smaller simulation of these ideas, not a complete Kafka or stream-processing engine. For example, policy events resemble a change feed, but there is no database CDC connector; reference enrichment uses a supplied table, not a full join operator.
## Connect your results to the resilience study guide

Use the study guide to explain causes, not just name patterns:

| Study guide topic | What to examine |
| --- | --- |
| Timeouts and propagation | Whole-request versus per-attempt budgets; time spent waiting; late remote completion. Explain why a real connection timeout would be separate. |
| Retries and idempotency | Error classification, bounded attempts, exponential backoff, jitter, duplicate work and effects. Explain why malformed input should not be retried like a temporary outage. |
| Too much work | Compare rejecting, queuing, backpressure, provisioned capacity, and reduced service. Account for requests that never complete. |
| Thundering herds | Compare a surge with retry-generated demand; combine runner loss and surge. Explain how sending work to remaining capacity can make overload spread. |
| Progressive collapse | Explain how one slow component occupies slots and delays other work; compare limits, bulkheads, and degradation. |
| Message brokers and recovery | Separate producer acceptance, delivery, processing, outbox recovery, inbox deduplication, replay, and dead-letter handling. |

Discuss a cell-based architecture or critical standby as an advanced alternative where useful. Those are design arguments here: the lab does not deploy independent cells, a standby site, a cache herd, separate network connection setup, or automatic provisioning. Distinguish measured results from predictions about those extensions.
