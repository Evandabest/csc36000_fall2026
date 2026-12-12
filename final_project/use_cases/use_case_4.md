# 4. AI document analysis — `--use-case 4`

**The situation.** A librarian has 60 documents and asks an AI service to produce a short summary of each one. The librarian can wait for the collection to finish, but needs every document accounted for. A display saying "finished" is useless if some summaries are missing from the saved collection.

**What happens to a request.** Each document becomes a piece of work. An AI worker creates its summary and sends a completion notice. One part of the service uses that notice to save the summary in the collection. Another uses it to count completed work. Generating a summary, saving it, and counting it are separate steps.

**Why this workflow is distributed.** Multiple AI workers can handle different documents, while separate components save summaries and count completions. Storage computers keep the records those components need. One component can stop while others continue, so they may disagree temporarily about how much work is finished. Your plugins control work delivery, saved copies, repeated notices, and the information available when a stopped component resumes.

**What the service must deliver.** All 60 documents must produce summaries within the assigned time. Each valid completion notice must lead to one saved record and one contribution to the count. If a notice has an unreadable format, the service must keep its identity and the reason it could not be handled for someone to review. It must then continue with the other notices. Nothing may disappear without an explanation.

**What can go wrong.** The part saving summaries stops halfway through and loses its local collection. After restarting, it must restore that collection as well as finish outstanding work. Notices may be held up, arrive twice, or contain an unsupported format.

**The decision you investigate.** How should the service resume interrupted work and prove that every document is accounted for?

**Exact requirements and evidence.** The allowed exception concerns an unreadable completion notice; the document must still have a generated summary. Keeping a notice for review does not count as successfully saving or counting it.

**Normal service.** All 60 documents must have fresh results within **60 seconds of their original submissions**. By 80 seconds, all 60 completion records must appear in the archive and contribute once to the metrics view.

**During failure.** All 60 documents must still have generated results within the same **60-second** budget after the selected components recover. No document may disappear because a reader stopped, a broker was unavailable, or a saved input position advanced. There must be no pending caller work at 80 seconds.

**Required data and recovery.** Enable archive and metrics activities. For valid completion events, both readers must process every unique event by 80 seconds. Use non-overlapping ten-second event-time windows for the metrics reconciliation. For an unsupported-schema completion, **Dead letter queue** handling is permitted after at most five delivery attempts: preserve its identity, reader, and reason for operator review, and allow later valid events to proceed. This is an explicit exception for invalid format, not permission to quarantine a valid event because processing is slow.

For each required reader, report the two disjoint sets **successfully processed** and **quarantined for invalid format**. Their union must contain all 60 unique document completion IDs, with no missing ID. Invalid events must not contribute successful metric counts. Count a quarantined document once as an affected document even when two readers each quarantine it. A generated report is not proof that its archive event was processed.

**Essential checks and evidence.** Exercise **Message replay**, **Delivery vs processing**, and **Dead letter queue** with reader failure, broker unavailability, and invalid completion messages. Show restored state as well as saved input positions. A zero reader backlog with missing archive records is failed recovery, not a pass.

## Follow one document through the service

Imagine that the librarian submits one document from the collection. This walkthrough shows where the supplied plugins can matter; they do not create a real summary. The lab uses a fixed example response and simulates the work, storage, communication, and timing. The service has three simulated storage computers, named `n0`, `n1`, and `n2`.

### 1. A document is submitted

The service accepts a request identified as belonging to this document. If you select messaging for requests, the **messaging/streaming plugin** can carry that work to an AI worker using a queue or a retained stream. If you select direct delivery, the service calls the worker directly. A queue can hold work while workers are busy, but waiting uses some of the document's 60-second response budget. Retained messages can help with recovery, but retention and storage have a cost.

The same plugin can carry completion notices instead of, or as well as, requests. `--messaging-use` selects that path; `--messaging-streaming` selects `DIRECT`, `QUEUE`, or `STREAM`. The archive and the counter are two separate required activities. In this lab, a queue carrying completion notices supports one event activity, while a stream supports independent readers for both activities. A reader receiving a notice does not by itself prove the activity was completed.

### 2. An AI worker produces a result

The simulated worker returns the example summary. Request protections such as deadlines, retries, and a bounded waiting queue are choices separate from the distributed plugins. For this collection, waiting through a temporary outage may be useful if the document still finishes within its budget. A stopped worker or a full queue can delay or reject work; a response alone does not establish that either required reader has processed its notice.

### 3. The service chooses where and how to save a record

The service uses an identifier for the document result when it contacts distributed storage. **Partitioning** (`--partitioning`) decides which storage computer owns the record. **Request routing** (`--request-routing`) determines how the save reaches that computer: for example, by forwarding the request or contacting the owner directly. A placement that spreads records can distribute work, but the chosen route also matters if a computer is unreachable.

**Leader replication** (`--leader-replication`) controls which computer may accept an update. **Replication** (`--replication`) controls how the service maintains copies. **Write completion** (`--write-completion`) controls how many acknowledgments a storage save needs to report success. Waiting for more copies can increase confirmation, but it can also make the save unavailable when a required computer cannot respond.

### 4. The service checks storage work and the saved value

**Processing guarantees** (`--processing-guarantees`, with `--resume`) apply to a supplied one-step storage workflow after the AI worker finishes. If its result is uncertain, the lab can invoke the selected recovery behavior. A storage step repeated safely is a separate question from whether a completion notice is delivered or processed twice.

The service also performs a storage write and read. **Session models** (`--session-models`) describe what a session should see when it reads after its earlier activity. The lab records whether the read matches what was written. For independent library documents, this may be less central than ensuring all documents and completion notices are accounted for. In this case, a failed storage operation or mismatched read is recorded for investigation; it does not by itself prevent the simulator from reporting a successful summary response.

### 5. The archive and counter receive a completion notice

The lab saves the result in its separate local result store and creates a completion notice. The **messaging/streaming plugin** can deliver that notice to the archive and metrics activities. With direct processing, the caller waits for those activities. With queued or streamed events, the caller can receive the result while readers are still working. A local saved result, an accepted notice, and a completed archive entry are different facts.

If the broker becomes unavailable, a notice without protection may fail to publish. The optional **outbox** preserves publication intent alongside the local result; the optional **inbox** helps readers avoid applying duplicate deliveries twice. These are separate settings, not guarantees automatically provided by selecting the transport. Check the archive's completion identities and the counter's ten-second event-time windows to establish whether every valid notice was processed once.

If a reader stops, its saved input position alone is not its restored collection or count. Examine local or external reader state, state recovery, retention, and replay as applicable. If a notice has an unsupported format, the **dead-letter** option can preserve it for review after the allowed attempts. An invalid notice kept for review is not a successfully archived or counted notice.

### 6. Handle disagreement and recovery

**Conflict resolution** (`--conflicts`) decides how competing updates to the same storage record are resolved. Documents in this case generally have separate identifiers, so do not assume conflicts affected the outcome unless your evidence shows competing changes.

**Leader election** (`--leader-election`) chooses a storage coordinator when needed, including setup and relevant changes in storage connectivity. It is not a new election for every document, and a stopped message reader is not itself a failed storage leader.

**Atomic commit** (`--atomic-commit`) coordinates two storage changes as one operation in the lab's transaction cases. This document case does not execute that two-record transaction. Changing its setting here does not demonstrate a transaction tradeoff.

For the final report, use observations of requests, storage operations, and reader outcomes to determine what actually happened. A summary returned to the librarian, a saved result, and a completion notice processed by each reader must be checked separately.

[Return to the project instructions and shared experiment rules](../README.md)
