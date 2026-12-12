# 5. AI reports with fictional credits — `--use-case 5`

**The situation.** You use a career-services application that charges one credit for a resume-review report from the service. You upload your resume and select "Review my resume." The screen appears stuck, so you click again. You want the report you already requested; you have not decided to buy a second one.

**What happens to a request.** The service identifies the purchase, asks an AI worker to create the report, and records the report together with its credit use. It also saves the completed report in an archive and updates the usage history. A repeated submission for that purchase should lead back to the same report.

**Why this workflow is distributed.** Request handling, report generation, storage, and usage bookkeeping happen in separate components. The report record and credit record can belong to different storage computers. A repeated request or notice can reach a component that does not yet know what another component completed. Your plugins decide how the two records are coordinated, how saved copies agree, and how repeated or delayed messages avoid creating a second charge.

**What the service must deliver.** One purchase produces one saved report and uses exactly one credit. Clicking again or receiving the same internal notice twice must not create another purchase or another charge. A successful purchase must have both its report and its associated credit record. Every submitted click must receive its report response within eight seconds, including repeated clicks.

**What can go wrong.** The AI worker finishes, but its reply does not arrive. A completion notice reaches the usage history twice. The service carrying notices becomes unavailable, so a report can be ready while the history update is still waiting.

**The decision you investigate.** How can the service retry uncertain work and finish delayed bookkeeping without turning one purchase into two?

**Exact requirements and evidence.** The lab uses fictional credits. It supplies 60 purchases and six repeated submissions, giving 66 submissions in total. Every tenth purchase, beginning with the first, has a second click 0.5 simulated seconds after the original. That click uses the same purchase ID but has its own arrival time and eight-second response budget. The later deadline for updating usage history is a separate promise.

**Normal service and failure service.** All **66 submissions** of the **60 logical request IDs** must receive fresh report responses within **eight seconds**. Each successful report must have a successful coordinated save of the report and credit records. The two records must both exist; a reported partial effect is a failure requiring reconciliation, not a successful purchase. The six repeated submissions must refer to their existing logical purchases.

**Required data and recovery.** Enable usage and archive activities. By 60 seconds, there must be **exactly 60 distinct stored results, exactly one usage charge for each of those 60 request IDs, zero duplicate charges, and one archive record per logical completion**. Check the per-ID mapping, not just a total of 60: one missing charge plus one double charge is still wrong. A usage message may settle after the caller's eight-second response deadline, but it must settle within **60 seconds of that purchase's original submission and before the run stops**. This downstream allowance is fixed; it does not extend the interactive response budget.

In the healthy baseline, repeated submissions must not start a second AI worker computation for the same logical request: there should be 60 starts. During uncertain worker responses, additional computation attempts are permitted within the attempt budget, but repeated business effects are forbidden. A replay investigation must create **zero new purchases and zero additional charges**.

**Essential checks and evidence.** Exercise **Retries and Idempotency**, **Transactional outbox**, and **Consumer-managed inbox** through a missing worker response, broker unavailability, and duplicate delivery. Check caller submissions, logical purchases, transaction results, and usage effects separately. These are fictional records, not a real payment system.

## Follow one report purchase through the service

Choose the transport with `--messaging-streaming` and where it applies with `--messaging-use`: requests, completion events, or both.

Imagine that a user requests one report and clicks again while waiting. This walkthrough follows the purchase through the supplied simulation. It uses a fixed example report and fictional credit records; it does not process a resume or make a real payment. The service has three simulated storage computers, named `n0`, `n1`, and `n2`.

### 1. A purchase request arrives, and the user clicks again

The 60-purchase workload includes six repeated submissions of existing request IDs. Those submissions are distinct clicks for the same logical purchase. The request **idempotency protection** (`--mitigation idempotency`) can join or reuse work for the same ID. Without it, the second click can start another computation; selecting it does not automatically protect a later message consumer from duplicate charges.

If messaging is selected for requests, the **messaging/streaming plugin** can carry work through a queue or retained stream to an AI worker. Direct delivery calls the worker without a broker. Waiting in a queue consumes the user's eight-second budget. The choice of transport and the choice of where to use it are separate options.

### 2. An AI worker prepares the report

The simulated worker returns a fixed example report. If its first reply is not received, the service may retry if you select a retry protection. In this lab, the reply is lost **before** the application commits the report result; this fault does not simulate losing an acknowledgment after a completed payment. A second computation can be allowed under the failure requirements, but it must not create a second business effect. Deadlines and attempt limits are separate settings from the storage and messaging plugins.

### 3. The service coordinates the report and credit records

For this case, the service invokes **atomic commit** (`--atomic-commit`) on two storage records: one for the report and one for the associated credit. The selected policy determines how the lab attempts to coordinate those two changes. Compare what happens if one side cannot be completed, and inspect the transaction outcome and any observed partial effect. A policy name alone does not prove both records were saved or undone.

The distributed storage operation is **not** the same thing as the later usage-history activity. The two-record transaction and the downstream fictional usage charge have separate boundaries. A successful transaction does not prove that the later usage reader recorded exactly one charge, and preventing a duplicate usage message does not prove the transaction succeeded.

### 4. The service locates, updates, and checks storage records

**Partitioning** (`--partitioning`) selects where each record belongs; **request routing** (`--request-routing`) decides how requests reach the responsible storage computer. The report and credit records can belong to different computers. The design must deal with the possibility that one is reachable while another is not.

**Leader replication** (`--leader-replication`) controls which computer can accept a write. **Replication** (`--replication`) controls how copies are maintained, and **write completion** (`--write-completion`) controls what acknowledgments the storage operation needs before it reports success. More acknowledgments can strengthen confirmation but make a save harder to complete when a computer is unavailable. Do not infer transaction success from a single later read; inspect the two-record result and partial-effect evidence.

**Processing guarantees** (`--processing-guarantees`, with `--resume`) apply to a separate supplied one-step storage workflow after the transaction succeeds. If that workflow is uncertain, the lab can invoke its recovery behavior. This setting is distinct from request idempotency and from deduplicating the usage reader.

The lab also writes and reads a storage view. **Session models** (`--session-models`) describe what a reader can expect after earlier activity in the session. They can affect the check of what is visible after a write, but the recorded view is not itself the downstream credit ledger. Storage-work failures and read mismatches are recorded; a successful transaction does not mean every later storage check passed.

### 5. The report and completion notice are saved

The service saves the result in its separate local result store and creates a completion notice. The **messaging/streaming plugin** can send that notice to the archive and the usage activity. With direct activities the caller waits for their processing; with queued or streamed events, the caller can receive the result while readers are still working. Publishing a notice is not proof that the archive or the charge was processed.

A broker outage can interrupt handoff. The optional **outbox** preserves publication intent with the local result so the service can try to publish after recovery. A repeated notice can reach the usage activity twice; the optional **inbox** or idempotent-consumer setting helps prevent repeated application of that notice. Request idempotency, transaction coordination, outbox handoff, and reader deduplication protect different boundaries. Verify all of them rather than treating any one as proof of the others.

The usage reader may finish after the user's response, but it must satisfy the separate settlement deadline. Check the charge for each request ID, not just the total. The archive must also contain the required record for each completed purchase. A replay investigation should not create new purchases or extra charges.

### 6. Handle disagreements and changes in the storage coordinator

**Conflict resolution** (`--conflicts`) decides how competing changes to a storage record are reconciled. It does not automatically merge fictional charges or make repeated purchases safe. Examine whether a competing update actually occurred before crediting a conflict policy with an improvement.

**Leader election** (`--leader-election`) selects a storage coordinator at setup and when relevant storage connectivity changes. It is not run for every purchase. An unavailable message broker or AI worker is not automatically a failed storage leader.

For the final report, trace repeated submissions by purchase ID and inspect response times, transaction results, stored report identities, archive records, and usage effects separately. A result returned to the user is not, on its own, proof of one complete purchase and one charge.

[Return to the project instructions and shared experiment rules](../README.md)
