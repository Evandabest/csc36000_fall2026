# 1. AI lecture captions — `--use-case 1`

**The situation.** A lecture application sends short requests to a distributed captioning service. Each request represents the next piece of speech. Students need captions quickly enough to follow the lecture, and they also want a saved record to review afterward.

**What happens to a request.** The service sends the request to an AI worker, which returns a caption. The service sends the caption back to the lecture application. It also saves a record of the completion and updates an activity count. These activities may finish at different times.

The lab uses placeholder requests and the same fixed example caption for each completed request. It does not receive audio, process actual lecture segments, or evaluate caption accuracy.

**Why the service is distributed.** Separate parts of the service handle requests, produce captions, store records, and update counts. Your plugin choices determine how those parts communicate, where records are saved, and how copies are maintained. For example, you can investigate whether messages help the saving and counting activities catch up while the service delivers live captions.

**What the service must deliver.** Captions must arrive quickly enough to be useful. If a caption cannot be delivered in time, the service must report that outcome promptly. The saved record and activity counts must account for every generated completion, even when updates arrive late. The exact deadlines and conditions are below.

**What can go wrong.** An AI worker slows down, requests arrive faster than usual, or a component that saves or counts completions falls behind. Updates may also arrive late.

**The decision you investigate.** How can the service keep live captions timely while allowing the saved record and activity counts to catch up?

**Exact requirements and evidence.** Use these checks to decide whether your configuration meets the service's promises.

**Normal service.** All 60 submissions must receive fresh captions within **350 milliseconds**. Every completed caption must meet that limit; a good average cannot hide late captions.

**During failure.** Every submission must finish within **350 milliseconds**, either with a fresh caption or an explicit timeout/rejection. **Load shedding** and **Timeouts** may discard work that cannot meet the live deadline. They may not return a late caption as a successful live result. At least **95% of submissions arriving while the simulated AI worker is not in its slow condition** must still receive fresh captions within the limit. This includes demand surges: dropping every caption during an unrelated background delay is not acceptable. Requests arriving while the dependency is slow may be explicitly refused or timed out; their failure still counts against the percentage receiving fresh captions.

**Required data and recovery.** Enable the supplied archive and metrics activities. By 50 seconds, every unique generated completion event must have one archive record. Metrics must count those events once in **non-overlapping five-second event-time windows**, using the completion event's recorded occurrence time. A message arriving late must be included in its original window, rather than moved to its arrival window or silently discarded. Across those windows, the total must equal the number of unique generated completion events. An abandoned request is not a completed-caption event.

**Essential checks and evidence.** Exercise **Timeouts** with a slow AI worker and **Time Windows; Out-of-Sequence Events** with delayed messages. Check every caller's elapsed time, distinguish fresh captions from explicit failures, and reconcile archive identities and window totals. A fast error is acceptable failure handling; it is not a successfully delivered caption.

## Follow one caption request through the service

Imagine the lecture application sends one request representing a short piece of speech. The descriptions below identify the decisions the supplied plugins make; the lab does not process real audio.

1. **The service accepts and dispatches the request.** The **messaging/streaming plugin** can send the request directly, place it in a queue for a worker, or use a retained stream. Choose whether messaging carries requests with `--messaging-use`. A queue can absorb a brief rush, but time spent waiting counts toward the 350-millisecond limit. Alternatively, the service can call a worker directly and use messaging only for completion notices later.

2. **An AI worker produces the example caption.** The worker takes a simulated amount of time and returns the same fixed caption used throughout this case. Separately selected protections, such as a deadline or rate limit, can limit waiting or refuse excess work. The first listed protection surrounds the ones that follow; the messaging and storage plugins do not automatically turn these protections on.

3. **The service records the completed work.** The **processing guarantees plugin** (`--processing-guarantees`) controls how a supplied one-step storage operation handles uncertain work. If the operation reports an uncertain result, the lab attempts to resume it using the chosen `--resume` setting. Repeating a storage step is not the same as delivering a caption exactly once to a student.

4. **The service finds the storage computer.** The **partitioning plugin** (`--partitioning`) decides which of the three storage computers owns the caption record. The **request routing plugin** (`--request-routing`) affects how the service reaches that computer: for example, whether it contacts the owner directly or relies on forwarding. These decisions apply within the one-step storage operation above and the separate write/read that follows. They concern the saved record, not the choice of AI worker.

5. **The computers save and read a copy.** The **leader replication plugin** (`--leader-replication`) determines who may accept a change. **Replication** (`--replication`) controls how copies are maintained, and **write completion** (`--write-completion`) sets how many acknowledgments the storage operation requires. Requiring more acknowledgments can provide more confirmation but may make the save harder when a computer is unreachable. The lab then reads the record back; the **session models plugin** (`--session-models`) affects the read promises within a session.

   A successful caption response alone does **not** prove that this separate distributed write was acknowledged or that the read matched. The simulator records failed writes and mismatches as evidence without automatically turning the caption into a failure. Inspect the storage results separately.

6. **The service records the result and makes a completion notice.** This local result record is separate from the three simulated storage computers. The **messaging/streaming plugin** can carry the notice to the required archive and counting activities. With direct result handling, the caller waits for those activities. With a queue or stream carrying result notices, the caller can finish before readers do; a notice accepted for delivery is not proof that either reader finished. A queue event destination supports one activity in this lab, while a stream supports independent archive and metrics readers. Select both required activities and verify their records and counts. An optional outbox can retain the intention to publish if the broker is unavailable; verify what actually happened.

7. **The service copes with disagreement or a changed coordinator when relevant.** The **conflicts plugin** (`--conflicts`) controls how competing values are reconciled. Separate caption records may not expose a conflict, so do not assume this choice made a difference without evidence. The **leader election plugin** (`--leader-election`) chooses a storage coordinator at setup and when storage conditions change; it does not hold an election for every caption.

8. **Check whether two-record coordination is needed.** The **atomic commit plugin** (`--atomic-commit`) coordinates two records in the cases that use that operation. This caption case does not execute that two-record transaction. Explain why it is not central here rather than claiming its setting protected the archive and the counter.

The design question is whether the viewer receives a timely response **and**, separately, every generated completion is preserved and counted by the required deadline. The archive is a set of completion records; this lab does not demonstrate a complete, correctly ordered transcript of real audio.

[Return to the project instructions and shared experiment rules](../README.md)
