# 2. AI writing assistant — `--use-case 2`

**The situation.** You are writing an email to your professor. You paste a draft and ask, "Can you make this more polite?" The assistant returns a revised email. You then say, "Make the second paragraph shorter." You expect to continue from the revision you just received. When you return to the conversation later, you expect to find the earlier revisions too.

**What happens to a request.** The service accepts your draft and asks an AI worker for a revision. It saves the revision and makes it available to the conversation. It also updates two records: the latest revision for that conversation and the history of all its revisions. Those records serve different purposes: one tells the application where to continue; the other lets you look back.

**Why this workflow is distributed.** The component accepting your message, the AI worker producing a revision, the computers holding saved copies, and the components updating conversation history are separate participants. A revision might be saved on one computer before another receives it. Your plugins decide which computer to contact, how many copies must confirm a save, what a subsequent read should return, and how the latest-revision and history components receive updates.

**What the service must deliver.** Each request must receive a revision within two seconds normally, or six seconds during the specified temporary problems. The revision returned to you must have a confirmed save and must be readable immediately. A slow history update must not make the conversation wait for the entire backlog. By the end of the experiment, the history must contain every generated revision once, and the latest-revision record must contain the newest version. A delayed older revision must never replace it.

**What can go wrong.** The AI worker finishes, but its reply does not reach the part of the service waiting for it. The service may need to try again. Meanwhile, the part recording conversation history becomes slow, or one computer holding saved revisions becomes unreachable.

**The decision you investigate.** How can the conversation keep moving while history is being saved, without forgetting revisions or creating duplicate ones when work is retried?

**Exact requirements and evidence.** In this lab, check the saved revision and its version number. The supplied response text does not demonstrate whether an AI model in a real service understood the previous paragraph.

**Normal service.** All 60 submissions must receive fresh revisions within **two seconds**. Each completed revision must have an acknowledged write to distributed storage and an immediate read that matches that revision.

**During failure.** All 60 submissions must receive fresh revisions within **six seconds** under the required fault experiments. A lost worker response may cause a bounded retry; it may not create an extra logical revision. A slow history reader must not force the interactive conversation to wait for the full history backlog. A generic reduced response does not satisfy this case's revision requirement.

**Required data and recovery.** Enable memory and archive activities. By 60 seconds, the archive must contain every unique generated revision exactly once, and the memory view must contain the greatest completed sequence number for each conversation. A delayed older event must not replace a newer revision. Check the actual versions and identities; eight memory keys alone does not prove the right eight values survived. A completed caller with a failed write acknowledgment or a stale read fails the contract even if the separate lab result store contains an answer.

**Essential checks and evidence.** Exercise **Retries and Idempotency — Is Retrying Safe?** when the worker's response is not received, **Temporal decoupling** when a history reader is slow, and **When retries are appropriate** when a storage node is temporarily unreachable. Show matched caller, write/read, and reader evidence. The unreachable-node test does not erase stored data.

## Follow one writing request through the service

Imagine someone asks the assistant to revise an email. The steps below trace the supplied simulation. The response text is fixed, so the experiment tests service timing and saved records; it does not establish that an AI model understood the email or a previous revision.

1. **The request enters the service.** The **messaging/streaming plugin** can carry requests directly, through a queue, or through a retained stream. `--messaging-use` selects whether that transport is used for requests, result notices, or both. Putting requests in a queue can absorb brief overload, but waiting takes time from the user's two-second normal or six-second failure budget. You can instead send requests directly and use messaging for the later history updates.

2. **An AI worker returns a revision.** The worker produces a supplied example response. If the simulated worker response is not received, a selected retry protection may attempt the work again. The **processing guarantees plugin** (`--processing-guarantees`) is a separate decision used later for a supplied one-step storage operation; it is not, by itself, the retry protection for the AI worker or a guarantee that every history update occurs exactly once.

3. **The service identifies the conversation record.** The **partitioning plugin** (`--partitioning`) selects the storage computer responsible for the conversation's latest revision. The **request routing plugin** (`--request-routing`) decides how the service reaches that computer. An unreachable storage computer can expose the availability costs of that choice.

4. **The service saves and checks the latest revision.** The **leader replication plugin** (`--leader-replication`) determines who may accept an update. **Replication** (`--replication`) determines how copies are maintained, and **write completion** (`--write-completion`) decides how many acknowledgments the storage operation requires. The lab also reads the record back. The **session models plugin** (`--session-models`) affects what a read in that conversation's session is allowed to see; a user expects the revision they just received rather than an older copy.

   The lab first performs a separate one-step storage run under the selected processing guarantee; if that run is uncertain, `--resume` chooses its recovery approach. It then performs the regular write and read. The caller can still receive a completed response when this distributed write failed or the read did not match, so check the acknowledgment and matching-read evidence for each response. The local result store is a different store and does not prove this requirement.

5. **Competing or delayed updates may need reconciliation.** The **conflicts plugin** (`--conflicts`) controls how competing values on storage computers are resolved. Replacing an older complete revision and combining independent additions are different kinds of update; explain which behavior fits a conversation and check actual values. The memory reader also has its own sequence check so an older delivered event does not replace a newer memory value; this reader behavior is separate from the storage conflict plugin.

6. **The service records the result and informs the history activities.** The lab stores the result locally and creates a completion notice. With the **messaging/streaming plugin**, the memory and archive activities can independently process notices from a retained stream. With direct result handling, the caller waits for the selected activities; when a queue or stream carries result notices, the caller can finish before those readers. A queue event destination supports one activity in this lab, so it cannot independently serve both required memory and archive activities. Check each required result, not just whether a notice was published.

   If the broker is unavailable, an optional outbox can preserve the intention to publish. Repeated deliveries can be handled by the supplied inbox or idempotent consumer settings. These mechanisms protect different boundaries from the ordered request-retry protection; verify every revision identity in the archive and the newest sequence in each memory record.

7. **Storage leadership may change.** The **leader election plugin** (`--leader-election`) selects a storage coordinator during setup and when relevant storage conditions change. It does not elect a new leader for each revision. Compare behavior under the permitted unreachable-storage test rather than assuming the election or an acknowledgment mode alone proves the revision was saved.

8. **Two-record coordination is not exercised here.** The **atomic commit plugin** (`--atomic-commit`) is for the lab's two-record transaction cases. This writing case does not execute that operation. It does not automatically tie the latest-revision record and the separate archive together.

For each revision, distinguish the user's response time, the distributed write/read evidence, the locally saved result, and the later memory/archive updates. All are needed to evaluate the stated outcome; success at one boundary does not prove success at the others.

[Return to the project instructions and shared experiment rules](../README.md)
