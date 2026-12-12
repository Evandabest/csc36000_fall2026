# 7. Department AI policy assistants — `--use-case 7`

**The situation.** Two university departments share an AI assistant service. Department Alpha has many people asking questions; Department Beta has fewer. Someone in Beta should still receive useful service when Alpha is busy. The departments also maintain a policy list for the assistants. If an old policy is withdrawn, that withdrawal must remain recorded, including after a restart.

**What happens to a request.** A department submits a question, and the service sends it to an AI worker and saves the resulting answer. Separately, policy updates arrive and change the service's saved policy list. A withdrawal marks a policy as no longer available. The service may later need to rebuild that list from its saved history.

**Why this workflow is distributed.** Both departments share a pool of AI workers. Their saved answers are placed on storage computers, while another component maintains the policy list from update notices. Heavy demand or a delayed update can affect these participants differently. Your plugins determine record placement and routing, how copies are kept, and whether the policy component can rebuild the correct list. Resilience settings determine how the departments share the remaining service capacity during problems.

**What the service must deliver.** Every request must receive a response within three seconds. Normally, everyone gets a new answer. During the assigned problems, at least one quarter of requests in each department must still get new answers; giving all of Beta's users refusals is unacceptable. The policy list must record the withdrawal by the required deadline, and rebuilding the list must not bring the old policy back.

**What can go wrong.** Alpha sends a rush of requests, work that needs document preparation slows down, or an AI worker becomes unavailable. The part maintaining the policy list may stop, fall behind, or receive older updates after newer ones.

**The decision you investigate.** How can a shared service give both departments useful responses while keeping its policy records current through delays and restarts?

**Exact requirements and evidence.** Check each department separately and inspect the saved policy list. The fixed example answers do not prove that an AI model in a real service used the latest policy when writing an answer.

**Normal service.** Every submission from each department must receive a fresh answer with an acknowledged write within **three seconds**. Report Alpha and Beta separately; a combined average is insufficient.

**During failure.** Every submission must finish within **three seconds** with a fresh answer, explicitly reduced guidance, or an explicit failure. In **each department separately**, at least **25% of all its offered submissions** must still receive fresh, acknowledged answers within three seconds. The remaining responses may use **Graceful degradation** while the dependency is impaired. Giving Alpha useful answers while Beta receives only refusals fails the contract, even if the overall percentage exceeds 25%.

**Required data and recovery.** Enable the knowledge activity. The supplied policy versions arrive at 2 and 8 seconds; the withdrawal is produced at 18 seconds. After components recover at 25 seconds, the knowledge reader must process that withdrawal by **30 seconds**. At the end, the live view must retain its versioned deletion. In a separate replay run, the rebuilt view must also retain the deletion. Older events must not restore the withdrawn policy. A retention setting that leaves no replayable withdrawal fails this recovery requirement. An activity-counting reader is optional; if selected, explain whether its full-history requirement is compatible with compaction.

**Essential checks and evidence.** Exercise **Five ways to handle too much work**, **Bulkheads**, and **Graceful degradation** under a demand surge and slow document work. Use **Compaction**, **State**, and **Reprocessing** to check the policy view. Show the per-department denominators and qualifying answers, the withdrawal's processing time, and the final live/rebuilt deletion records. The fixture evaluates catalog state and service behavior; its fixed response text cannot demonstrate whether a generated answer is supported by the current policy or is otherwise correct.

## Follow one request through the distributed service

Choose the transport with `--messaging-streaming` and where it applies with `--messaging-use`: requests, completion events, or both.

Suppose someone in department Beta asks the assistant a policy question while department Alpha is busy. The service must respond to Beta and save the result. Independently, it must keep track of policy changes and a later withdrawal. The walkthrough shows where the supplied plugins fit; choosing a mode is not proof that its intended benefit occurred.

1. **The department sends a request.** Each simulated request identifies its department. The **messaging/streaming plugin** may carry the request to an AI worker if you choose messaging for requests. `DIRECT` calls the work handler directly; `QUEUE` or `STREAM` sends work through the selected transport. Any waiting still counts from the original request toward the three-second limit. Request delivery and the delivery of later notices are separate choices.

2. **The service manages shared capacity.** Selected protections can limit arrivals, queue work, set a time budget, retry eligible failures, or return explicitly reduced guidance. Their `--mitigation` order matters. Examine Alpha and Beta separately: a good combined percentage can hide poor service to Beta. The lab's rate limiter keeps allowances by department; its bulkhead separates quick and document tasks, not departments, and both departments still share the AI workers. Do not describe the bulkhead as dedicated capacity for Beta.

3. **An AI worker produces an example answer.** The worker is simulated and returns a fixed response after simulated work time. Slow document preparation, high demand, or an unavailable worker can affect the request. The fixed response does not demonstrate that an actual AI model read, understood, or used the latest policy.

4. **The service chooses where and how to save the answer.** **Partitioning** (`--partitioning`) determines which storage computer owns the answer record; **request routing** (`--request-routing`) determines how the write reaches it. The lab identifies records by department and request. When the `DIRECTORY` partitioning mode is selected, it supplies a placement hint for each department; this is a record-placement decision, not a separate pool of AI workers or a promise of equal service.

5. **The storage computers accept and copy the answer.** **Leader replication** (`--leader-replication`) chooses who may accept changes, **replication** (`--replication`) controls how other copies are maintained, and **write completion** (`--write-completion`) determines the acknowledgment needed for the write. A stricter acknowledgment can improve confirmation of copies while making success harder during a storage problem. **Conflict resolution** (`--conflicts`) controls how competing updates are reconciled; independent answer records may not expose a meaningful difference, so use observations instead of assuming one.

   **Leader election** (`--leader-election`) selects a storage coordinator at setup and when relevant storage conditions change. An AI worker failure does not itself trigger a storage election. Coordinator choice does not reserve capacity for either department.

6. **The service performs a storage workflow and a read.** **Processing guarantees** (`--processing-guarantees`, with `--resume`) govern the lab's one-step storage workflow when work is uncertain or resumed. This is distinct from retries of the AI worker and from duplicate message delivery. **Session models** (`--session-models`) influence what a session's read can expect after a write. The lab records the ordinary storage write acknowledgment and a read comparison; it may still report a completed response if that separate write failed. This case explicitly requires an acknowledged write for a fresh answer, so inspect that evidence instead of counting every response as a valid answer.

7. **The service records the result and distributes notices.** The **messaging/streaming plugin** can carry completion notices to selected activities independently of carrying requests. With direct result handling, the caller waits for those activities; with a queue or stream for events, the caller can finish after the local result is saved while a reader continues. That local result store is separate from the distributed storage computers. A published notice does not prove a reader processed it, and an outage may lose a notice without suitable protection.

8. **A separate policy update arrives.** The simulated policy updates and withdrawal are supplied independently of an individual user's request. Enable the `knowledge` activity so its reader can maintain the current policy record. The messaging/streaming choice affects how those updates reach that reader. For a retained stream, consider the effects of delayed delivery, reader failure, retention, and compaction. Check that the withdrawal is processed by the fixed deadline and that older notices do not restore the policy. `--replay on` builds a separate `replay-memory` view from retained non-work events; inspect its version and deletion flag as well as the live knowledge view. It does not prove that a generated answer used the policy.

9. **Which plugin is not exercised?** **Atomic commit** (`--atomic-commit`) coordinates two records in the lab's two-record exercise. This case does not run that exercise. Changing its option here is not evidence that the policy list and the answer were saved as one transaction.

10. **Check both departments and policy recovery.** Count offered and timely fresh acknowledged answers for Alpha and Beta separately. Account for reduced responses, failures, and unfinished requests. Then inspect the withdrawal's processing time and the final live and rebuilt deletion records. No single response or combined average proves that both the service and the policy-update requirements were met.

[Return to the project instructions and shared experiment rules](../README.md)
