# Study-guide terminology and the simulator

Use the course's terminology when naming a concept, followed by a plain-English explanation of the situation. The short strings accepted by `--fault` are simulator identifiers created for this lab. They are not quotations or section titles from the readings. A problem and the protection used to address it are different things: a missing response is a situation; **Retries and Idempotency** is the topic used to reason about it.

The resilience source is **StudyGuide-TopicsInResilience.pdf**, supported by **ResilienceStudyGuideOverview.pdf**. The streaming source is **Week_07_Messaging_Streaming_and_Event_Driven_Systems_Outline.docx**. Use the copies supplied in the course. Chapter/section names below identify the source; quoted textbook page numbers in the study guide use a different pagination from the study guide itself.

## Service workflows, AI workers, and AI models

The **AI service** is the whole application. Its **distributed AI service workflow** is the sequence of steps across separate components that accepts a request, obtains a response, saves records, handles related messages, and responds to the user. In a real deployment these components can run on different computers, communicate through requests and messages, and become unavailable independently. Storage, messaging, retries, and charging are ordinary application operations within that workflow.

The lab simulates those separate participants on one machine: AI workers, three storage nodes, and message readers. The plugins decide how work and records are placed, copied, coordinated, and delivered between participants. This is distribution of the service workflow, not distributed training of an AI model.

The **AI worker** is specifically the component responsible for producing a caption, revision, label, summary, or plan. In a real service it would run or call an **AI model**, the trained software that generates that output. The lab **simulates** the worker using fixed responses, a simulated clock, and limited capacity. It does not run an AI model. Making an AI worker unavailable affects that component; it does not mean the whole workflow stops, AI software is erased, stored data is deleted, or a training loss is measured.

The `--workers` option controls application admission capacity; `--runners` controls the number of simulated AI workers. Request protections, the AI worker, storage, and message readers are distinct parts of the workflow. When describing a problem, name the affected part.

The command `--fault ai-worker-unavailable@5s --recover-at 25s` makes the last configured worker refuse new attempts during that interval. Other configured workers remain available. Work already in progress is not terminated by this fault. `--fault ai-worker-slow@5s` instead increases the duration of computations started while the fault is active by a factor of eight.

The term **session models** describes read-consistency promises. Keep that course term and its `--session-models` option; it does not refer to AI software.

## Problems and their connection to the readings

| Reading terminology | Plain-English situation and the exact simulated behavior | Command identifier |
| --- | --- | --- |
| Resilience study guide, Chapter 2: **Timeouts**; **Why waiting forever is dangerous** | The AI worker responds slowly. New computations take eight times their usual simulated time, occupying capacity while callers wait. | `ai-worker-slow` |
| Resilience study guide: **Timeouts**; Chapter 7: **Progressive Collapse** | Document preparation takes three additional seconds. Work can accumulate and consume capacity needed by other requests. A slowdown can contribute to collapse; selecting this flag alone does not prove that collapse occurred. | `slow-documents` |
| Resilience study guide, Chapter 3: **When retries are appropriate**; Chapter 5: **Circuit breakers** | One AI worker becomes unavailable and refuses new work. The other workers remain. The student must investigate whether another attempt can succeed and whether repeated calls worsen the problem. | `ai-worker-unavailable` |
| Resilience study guide, Chapter 5: **Five ways to handle too much work**; Chapter 4: **Thundering Herds** | Demand suddenly increases: each scheduled arrival creates four extra submissions in case 1 and two in the other cases. This is an excess-demand experiment. It does not simulate every cause of a thundering herd, a cache stampede, or a load-balancer domino effect. | `surge` |
| Resilience study guide, Chapter 3: **Retries and Idempotency**; **Is Retrying Safe?** | The worker completes its computation, but its first response is not received. In this fixture that happens before committing the application result. It exposes uncertain computation and retry decisions; it does not simulate losing the acknowledgment after a completed payment. | `lost-reply` |
| Resilience study guide, Chapter 6: **Temporal decoupling**; **Transactional outbox** | The broker is unavailable and cannot accept or deliver messages. The application must account for work awaiting handoff. The outbox is a possible protection, not the name of the outage. | `broker-outage` |
| Resilience study guide, Chapter 6: **Temporal decoupling**; **Delivery vs processing** | A message-processing component becomes slow. Handling takes two seconds instead of 0.02 seconds. For example, an archive reader may fall behind while the main service continues. | `consumer-slow` |
| Resilience study guide, Chapter 6: **Delivery vs processing**; **Message replay**. Messaging and streaming outline: **State; Stream-Table Duality**; **Kafka Streams: Architecture Overview** | Readers stop. Their selected local materialized state is erased, while the lab's saved positions and journal remain. Recovery must restore accumulated state as well as input positions. This is the scenario that actually simulates losing a local view. | `consumer-loss` |
| Resilience study guide: **Delivery guarantees**; **Idempotent operations**; **Consumer-managed inbox** | A published event appears twice with the same identity. An application effect such as a fictional charge must not happen twice merely because delivery repeats. | `duplicate-events` |
| Messaging and streaming outline, Chapter 11: **Time**; **Time Windows; Out-of-Sequence Events** | While the fault is active, the first publication attempt for every third distinct message is delayed eight seconds. The occurrence time stays unchanged and later messages may arrive first. If the broker refuses a delayed attempt, a retry does not repeat the delay. DIRECT delivery is not affected. | `late-events` |
| Resilience study guide, Chapter 6: **Dead letter queue**; cited pattern **Dead Letter Channel** | Some completion messages have an unsupported schema. They cannot be processed as valid records. Keeping them for operator review must not block later valid work or be counted as successful processing. | `poison-event` |
| Resilience study guide, Chapter 3: **When retries are appropriate**, connected to storage replication and request routing decisions | Storage node n2 becomes temporarily unreachable. Its existing data is not deleted. The identifier's word “loss” refers to loss of access, not disk erasure. | `storage-loss` |
| Replication, write admission, and conflict resolution | A network partition prevents n2 from communicating with n0/n1. Students examine which updates can be accepted and how copies reconcile. “Network partition” is the earlier distributed-systems concept; it is not a resilience study guide chapter title. | `network-split` |
| Messaging and streaming outline, Chapter 5: **Replication**; **Produce Requests; Fetch Requests** | Only the simulated broker leader is in sync. Producer acknowledgment rules may refuse publication. This is distinct from a quorum of storage nodes. | `replica-lag` |

For example, write: **“Retries and Idempotency: the worker finishes, but its response does not arrive. I will investigate how to retry without repeating a business effect.”** Put `--fault lost-reply@5s` in the associated command. Do not use an unexplained identifier as the whole scenario description.

## Protection names

| Study-guide term | Plain-English purpose | Lab option |
| --- | --- | --- |
| **Timeout propagation across service calls** | Carry one overall waiting budget through the work. | `--mitigation deadline`, `--deadline` |
| **Pattern: Timeout**; **Setting A Timeout** | Limit how long an inner attempt may take. The lab does not separately simulate connection establishment. | `--mitigation attempt-timeout`, `--attempt-timeout` |
| **Retry limits**; **Exponential backoff**; **Jitter** | Limit repeated attempts and spread them out so failures do not trigger synchronized extra demand. | `--mitigation retry`, `--max-attempts`, `--backoff`, `--jitter` |
| **Load shedding**; **Leaky bucket / token bucket ideas** | Refuse demand beyond an allowance instead of accepting unbounded work. | `--mitigation rate-limit`, `--rate-policy`, `--rate-limit` |
| **Five ways to handle too much work** — queuing | Hold a bounded amount of work until capacity is available, accepting the added waiting time. | `--mitigation queue`, `--workers`, `--queue-limit` |
| **Back pressure** | Let downstream refusal slow later submissions. Verify that the resulting waiting still meets the original user budget. | `--mitigation backpressure` |
| **Circuit breakers** | Temporarily stop calling a repeatedly failing dependency, then test recovery. | `--mitigation circuit-breaker` |
| **Bulkheads** | Limit how far a problem spreads by separating admission pools. This implementation separates task types, not whole departments. | `--mitigation bulkhead` |
| **Graceful degradation** | Return an explicitly reduced service when the case permits it. It is not a completed fresh answer or a confirmed booking. | `--mitigation degrade` |
| **Idempotent operations** | Reuse or join work for the same logical request instead of repeating its business effect. | `--mitigation idempotency` |
| **Transactional outbox** | Preserve the intention to publish alongside a locally saved result. | `--outbox on` |
| **Consumer-managed inbox**; **Idempotent operations** | Protect local reader effects from repeated delivery. The lab's inbox is a receipt/effect transaction; it is a simplified subset of the guide's broader inbox pattern. | `--inbox on`, `--idempotent-consumers on` |
| **Dead letter queue** | Retain an unprocessable message for inspection while allowing other work to proceed. | `--dead-letter on` |
| **Message replay** | Rebuild a supplied view from retained records without creating new purchases or replaying charges. | `--replay on` |

A study-guide term explains the concept. The command identifier selects this particular teaching implementation. Neither the name nor the presence of a flag proves that the required outcome occurred.
