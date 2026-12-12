# Final project: making decisions for a distributed AI service

You will run an instructor-provided system, change its command-line options, introduce problems, and explain what you learn. **You do not need to write application code.** The project lasts **2.5 weeks**. Your individual report is due **December 16, 2026, at 6:30 p.m.**

The system is called `distributed_ai_lab.py`. It simulates seven **distributed AI service workflows**: applications whose request handling, response generation, record storage, and message processing are shared among components that can run on different computers. Those components must communicate to accept a user's request, obtain an answer, save records, and return an outcome. Each run handles **one use case**, using a finite, repeatable set of requests. The lab supplies fixed example responses, distributed storage policies, the optional messaging/streaming plugin, and failure simulations. You decide how the service should behave.

Your goal is to meet the stated outcomes and defend the configuration that you choose for your case. A configuration that works well for live captions may be a poor choice for a paid report. Turning on every option is not a good argument: each choice has a cost.

## Words used in this lab

- **AI service** means the whole application used by a person, such as the writing assistant. It includes ordinary request-handling code, storage, message delivery, and the component responsible for producing an answer. The case titles name these applications.
- **Distributed AI service workflow** means the sequence of steps that handles a request across those separate components. They exchange requests, results, and updates; they can become slow or unavailable independently. Accepting a request, retrying a failed call, saving a revision, and recording a charge are workflow steps. They do not require an AI model to make those decisions; your command-line settings control them in this lab.
- **AI model** means the trained AI software that would produce an answer in a real service. This lab supplies fixed example answers; it does not train or run an AI model.
- **AI worker** means the service component responsible for producing the requested caption, revision, label, summary, or plan. A real worker would run or call an AI model. The lab simulates that component with fixed responses, elapsed time, and limited capacity. The `--runners` option sets how many AI workers are available; `--runner-capacity` sets how many computations each can handle at once.
- **Application workers** provide request-handling capacity outside response generation. The `--workers` setting controls admission capacity used by protections such as queues and bulkheads; it does not set the number of AI models or AI workers.
- **Storage nodes** are the three simulated storage computers, named `n0`, `n1`, and `n2`. They hold records and exchange updates according to your placement, copying, and coordination choices. They are separate from the AI workers. A record's **key** is its identifier, such as the name of the photograph whose labels are being saved.
- **Simulation** means the lab's representation of service behavior, including delays and failures. We use this word for the experiment, rather than calling the experiment a "model."
- **Fault** means the particular problem you introduce. `ai-worker-unavailable` makes one worker refuse new attempts until recovery. `ai-worker-slow` makes computations take eight times as long. Neither fault deletes AI software or stored data, or refers to an AI training-loss measurement.
- **Session models** describe promises about what a user sees when reading data, such as seeing their own latest write. This term is separate from the meaning of AI model.

## Why the distributed plugins matter

Imagine several computers working together: some accept requests, some produce responses, some hold copies of saved records, and some process notices about completed work. A response-producing worker can be available while a storage computer is unreachable. A user can receive a response while another component is still updating the history. Two computers can temporarily hold different versions of the same record.

The distributed storage and coordination plugins control the decisions needed between those components: where a record belongs, how to reach it, who can change it, how copies are maintained, when a save is confirmed, and how competing or repeated work is handled. The messaging/streaming plugin controls how work or completion notices move between components and whether they remain available to read again. The resilience options control what the workflow does when a component or communication path has a problem.

The terminal program **simulates this distributed service on one machine**. Its AI workers, three storage nodes, and message readers represent distinct participants. You do not start a cluster of real AI servers. You investigate the effects of distributing the work and data by changing the supplied plugins and introducing failures. Distributing the service workflow does not mean training one AI model across multiple computers.

To see how each part of the lab corresponds to a production AI service, and which simplifications can change your conclusions, read [How the lab compares with real AI services](REAL_AI_SERVICES.md).

## Individual work within a group

Each member selects **one different use case**. Two people in the same group may not select the same case. Different groups may reuse a case. There are seven cases, so this allocation supports groups of up to seven members.

Record your choices in `final_project/group_choices.md` in your group's repository:

| Member | Use case | Individual report |
| --- | --- | --- |
| Your name | 1 — AI lecture captions | `final_project/use_case_1.md` |

Each student submits their own Markdown file, named for their case: `use_case_1.md`, `use_case_2.md`, and so on. Put it in `final_project/` on the **main branch of your group's repository** by **December 16, 2026, at 6:30 p.m.** A file left only on a personal branch is not the final submission. Coordinate changes so that you preserve your teammates' files.

You may help each other install the lab, discuss concepts, and compare the requirements of your different cases. Each student's commands, observations, comparisons, and final reasoning must be their own. Submit your report and the complete experiment results in the evidence folder for your use case, as described below. You are not submitting new Python code.

## What happens to a request in a distributed AI service workflow?

Think of an AI service as an office that accepts requests and coordinates the work needed to answer them:

1. **A request arrives.** The service knows which customer and conversation it belongs to. Some requests are quick; others need longer document work. Some may be repeated.
2. **The service decides how work should enter.** It can call a worker directly, put the work in a queue, or put it in a retained stream. You choose whether messaging belongs here.
3. **The service applies your protections.** It may limit arrivals, wait for a free slot, enforce a time budget, try again, isolate a kind of work, or return a reduced service. The order matters.
4. **An AI worker performs the supplied task.** The lab produces a fixed example response and simulates the time and capacity used. There is no AI model training or real inference.
5. **The service records the outcome.** It uses the supplied storage and coordination policies to place, copy, read, and sometimes coordinate changes to records. It also records the authoritative lab result in a local database. These are separate stores so you can see when the distributed storage records disagrees with the recorded result.
6. **Other interested parts of the application may act.** For example, they might notify a user, retain a history, update a knowledge view, count activity, or record a fictional credit. You decide whether these activities should run directly or receive messages.
7. **The caller receives an outcome, and the experiment continues.** Some messages or work may still be waiting. A successful publication is not proof that a reader completed its task. A caller timeout is not proof that work stopped elsewhere.

Messaging can therefore be on the main work path, on an event path, on both, or absent. **It is not limited to background metrics, conversation memory, or usage records.**

## Get started

Keep the supplied course repository and your group's repository in separate folders. Run the commands below from the root of the **supplied course repository**, the directory containing both `week06/` and `final_project/`. The lab uses the supplied storage-node code and plugin implementations in that checkout. At submission time, copy your report and evidence into your group's repository as described below. Use Python 3.12 or later; the lab is checked with Python 3.12.

```bash
python3 -m venv .venv-ai-lab
source .venv-ai-lab/bin/activate
python -m pip install -r final_project/requirements.txt
python final_project/distributed_ai_lab.py list
python final_project/distributed_ai_lab.py describe --use-case 2
python final_project/distributed_ai_lab.py run --help
```

`list` gives a short introduction to each case. `describe --use-case 2` displays the writing-assistant story, follows a request through the service, and gives its exact requirements. Replace `2` with another case number to read that case.

On Windows, activate the environment with `.venv-ai-lab\Scripts\activate` instead. You do not need an API key, a paid AI account, Kafka, Docker, or separately running servers.

Try one baseline:

```bash
python final_project/distributed_ai_lab.py run \
  --use-case 2 --requests 60
```

This command runs **only use case 2**, the writing assistant. `--requests 60` supplies 60 simulated base requests to that one use case; it does not run the other cases or divide 60 requests among them. Each request is one simulated submission, not a real person. With the default rate of three per simulated second, the 60 base requests arrive over about 20 simulated seconds. A request can succeed, fail, or still be pending; 60 requests does not mean 60 successful answers. A selected surge can add submissions, and use case 5 also supplies repeated submissions of some request IDs.

The lab automatically uses the same base workload when you repeat a use case with the same workload settings. This lets you compare configurations. Faults such as a surge can deliberately add submissions or change what happens.

Each `run` and `matrix` automatically creates a new, uniquely named folder under `final_project/submission_evidence/use_case_N/` for the selected case, such as `use_case_2/` for this example. The terminal prints the location. Existing experiments are never overwritten. Simulated time advances immediately; a 40-second experiment does not require waiting 40 real seconds.

For a practice experiment you do not intend to submit, add `--no-evidence`. The lab uses temporary files and removes them when the command finishes, so there is no saved evidence for your report. Do not use this option for experiments you need to submit. You may instead use `--output PATH` to choose a different new output folder; it cannot be combined with `--no-evidence`.

```bash
python final_project/distributed_ai_lab.py run --use-case 2 --no-evidence
```

The case defaults are starting configurations, not recommended answers. The saved `config.json` lists the full configuration, including defaults you did not type.

## Choose one distributed AI service workflow

Start with the situation in each case. Picture the person using the service, follow their request, and identify what would disappoint them if something went wrong. Then read the exact requirements beneath the story.

**The outcomes in each case file are requirements set by the instructor. You choose the settings that help the service meet those requirements.** The numerical targets are assignment requirements, not numbers quoted from a study guide. The terminology for explaining problems and protections comes from the resilience study guide and the messaging and streaming outline.

The lab represents these stories with supplied requests, fixed example responses, and saved records. You run it from the terminal. Its evidence shows whether work finished on time and whether the right records survived; it does not evaluate the correctness or usefulness of generated answers. The shared experiment rules and permitted problems follow this table.

| Use case | What the user needs | Main service decision |
| --- | --- | --- |
| [1. AI lecture captions](use_cases/use_case_1.md) | View captions during a lecture and review saved records afterward. | Keep live responses timely while saving and counting completed captions. |
| [2. AI writing assistant](use_cases/use_case_2.md) | Receive revisions and find the latest version and conversation history later. | Keep the conversation moving while preserving revisions through delays and retries. |
| [3. AI wildlife labeling](use_cases/use_case_3.md) | Let two departments add animal and habitat labels to shared photographs. | Preserve both departments' additions when storage computers cannot communicate. |
| [4. AI document analysis](use_cases/use_case_4.md) | Summarize a collection of documents and account for every one. | Resume interrupted work without losing, double-counting, or silently skipping results. |
| [5. AI reports with fictional credits](use_cases/use_case_5.md) | Receive a purchased report and use exactly one credit, even after repeated clicks. | Retry uncertain work without creating duplicate purchases or charges. |
| [6. AI study-session planner](use_cases/use_case_6.md) | Receive a confirmed study plan with both a room and a tutor. | Coordinate both reservations and respond honestly when a complete booking fails. |
| [7. Department AI policy assistants](use_cases/use_case_7.md) | Serve both departments and retain policy withdrawals after recovery. | Share service capacity fairly while keeping policy records current. |

Open your case's link for its story, exact requirements, essential checks, and a step-by-step explanation of how the distributed plugins participate. Each case has different requirements; the short table above does not replace them. The lab uses supplied example responses and does not evaluate answer quality.

### Rules for evaluating every case

- Use 60 base requests at three arrivals per simulated second for the required comparisons. A surge adds simulated submissions to the denominator: four extra per scheduled arrival in case 1, and two extra in the other cases. Case 5 also includes six repeat clicks, each arriving 0.5 simulated seconds after the original submission.
- Start selected problems at 5, 10, and 15 seconds in the order being tested. Remove them at 25 seconds. Run case 1 for 50 seconds, case 4 for 80 seconds, and the other cases for 60 seconds. Apply each case's requirements to every required schedule, not just the best order.
- The resource budget is at most four AI workers, two active computations per AI worker, eight application workers, 60 waiting requests, 200 pending outbox records, six partitions, and six consumers per reader group. Allow at most five attempts per operation. The lab enforces these limits unless you explicitly select `--exploratory`. Exploratory runs are additional investigations, not assessed evidence. Report the capacity you select and the cost of increasing it; unlimited capacity is not a solution.
- Time starts at the original submission, including waiting before dispatch, queueing, retries, and message delivery. A 95% target means at least `ceil(0.95 × eligible requests)` qualifying requests. Every offered request belongs in the accounting, including rejected and unfinished work.
- A fresh result means `completed` plus the required data effects. `degraded` is reduced service, not a fresh result. A timeout, rejection, missing message, missing write, and unfinished request cannot be relabeled as successful work.
- The normal-service requirements apply to the no-fault baseline. The failure-service requirements apply to the single, pair, and triple fault schedules. Data-correctness requirements apply in both. By the stopping time, every submission must have an explained terminal outcome; pending requests, undelivered required events, and unexplained records are failures.
- Choose three matrix problems from your case's permitted menu below. Also run the essential single-problem checks listed for your case; an existing single in your matrix counts. Use the same workload and resource budget. Those checks prevent a design from avoiding the problem most important to its users.
- An experiment can fail a requirement and still provide useful evidence. Label that requirement **not met**. An unknown outcome is **not demonstrated**, not a pass. A report earns reasoning/evidence credit for diagnosing a limitation; it must not claim that a noncompliant configuration satisfies the customer. Do not lower targets, remove required activities, shorten the workload, or change the denominator to make it pass.

Each case identifies the application activities it needs. Students still decide whether messaging carries requests, result events, both, or neither; whether to use DIRECT, QUEUE, or STREAM; and which additional activities are useful. Omitting a required view is a missing feature. Choosing the transport is a design decision, not permission to omit that feature. The supplied `metrics` activity is an application view; diagnostic instrumentation is always provided separately.

### Permitted problems for assessed matrices

Choose three different situations from your case's row. These menus define the failures the customer expects the design to withstand. Use the terminology/command table below to find the corresponding flags. Other problems are useful additional investigations, but do not replace assessed runs or redefine the promised failure conditions.

| Case | Choose three of these situations |
| --- | --- |
| 1 — captions | Slow AI worker; demand surge; late messages; slow message reader; unavailable broker. |
| 2 — writing | Worker response not received; slow message reader; unreachable storage node; unavailable broker; duplicate delivery; reader failure with local state loss. |
| 3 — labels | Network partition; slow document preparation; duplicate delivery; unavailable broker; reader failure with local state loss. |
| 4 — documents | Reader failure with local state loss; unavailable broker; invalid message format; duplicate delivery; late messages; slow message reader. |
| 5 — reports/credits | Worker response not received; unavailable broker; duplicate delivery; slow message reader; reader failure with local state loss; broker replica lag. |
| 6 — planner | Slow document preparation; unavailable AI worker; demand surge; worker response not received; duplicate delivery; unavailable broker. |
| 7 — departments | Slow document preparation; unavailable AI worker; demand surge; reader failure with local state loss; unavailable broker; late messages; broker replica lag. |

### Required acceptance table in each individual report

Copy every outcome or explicit condition from your case file into a checklist. For each required schedule and essential probe, report **met**, **not met**, or **not demonstrated**, with the exact command and evidence. Separate response timing, useful completion, data correctness, and recovery. Your final recommendation must identify every unmet requirement; a policy explanation does not turn a failed outcome into a passing one.

## Choose distributed storage and coordination settings

The lab uses ten supplied distributed computing plugins. Their settings control where records are placed, how they are reached and copied, who may write, how writes are acknowledged, how conflicts and repeated work are handled, what a reader sees, how leaders are chosen, and how multiple changes are coordinated. The [options reference](LAB_REFERENCE.md#the-ten-distributed-storage-and-coordination-choices-along-the-request-flow) lists each option and its purpose; `run --help` lists available values.

Discuss all ten decisions in your report. If a topic is not central to your case, explain why. Only cases 5 and 6 execute the two-key transaction exercise. Change at least **three relevant storage or coordination settings**, one at a time initially, and use the results to defend your final combination.

## Decide how to use messaging

You choose whether messaging carries requests to AI workers, result events, both, or neither. With `--messaging-streaming DIRECT`, the selected activity is called directly. `QUEUE` distributes work among consumers; `STREAM` retains records for independent readers and replay. Select the path with `--messaging-use requests`, `events`, or `both`, and choose result activities with repeated `--event-use` options. The [messaging reference](LAB_REFERENCE.md#choose-what-messaging-is-for) describes the available activities and examples. Your case specifies which activities must be present; you choose how to deliver them.

**Compare direct request delivery with a queue or stream carrying requests.** Keep the workload, fault schedule, protections, and result activities the same. Explain waiting, completed and pending work, and what can happen when a broker is unavailable or a response is lost. A queued or streamed request occupies one consumer until handling finishes or the caller gives up; busy partitions can make later requests wait. A queue does not make AI workers faster. Request retry starts after a broker delivers the work; it does not by itself retry a failed handoff.

Also compare normal demand with a **surge**. The surge creates additional submissions at scheduled arrivals while the fault is active. Those submissions count in the results, whether they reach an AI worker or are rejected. Compare waiting, refusals, timeouts, and worker attempts; retries can add further attempts. Reuse the baseline and single-surge matrix runs if available. Otherwise, run an additional surge experiment with the same base workload and budget. For a case whose permitted matrix menu excludes surge, this is an exploration, not a change to its required failure-service conditions. To start a surge at five seconds and remove it at 25 seconds, add `--fault surge@5s --recover-at 25s` to a `run` command.

## Introduce three problems

Choose three distinct problems from your case's permitted menu, and also run its essential single-problem checks. A matching matrix run counts. Explain how the problems affect your chosen workflow, using the study guide terminology. The [problem reference](LAB_REFERENCE.md#introduce-three-problems) and [terminology guide](TERMINOLOGY.md) explain the available conditions and their CLI names; `run --help` also lists them.

For example, `--fault ai-worker-unavailable@5s --recover-at 25s` makes one AI worker unavailable for new attempts between five and 25 simulated seconds. Add multiple `--fault` options to combine conditions. They overlap until the recovery time; removing the conditions does not instantly finish work that accumulated. Faults do not automatically activate protections.

## Apply protections in an order you can explain

Repeat `--mitigation` in the order a request enters the protections. The first surrounds everything that follows; results return in reverse order. For example:

```text
deadline → queue → retry → circuit-breaker → attempt-timeout → worker
```

Here the deadline includes queue waiting and retries, while the queue slot remains occupied during retry waits. Changing the order changes what each protection sees. The [protections reference](LAB_REFERENCE.md#apply-protections-in-an-order-you-can-explain) explains each choice. Run `run --help` for available flags.

Options such as `--outbox`, `--inbox`, and `--cancel-remote` protect specific boundaries; their position in the command does not change those boundaries. By contrast, the order of repeated `--mitigation` options changes the request chain. Storage `--processing-guarantees` controls the supplied storage workflow and does not turn request retries on or off.

## Required experiments: the matrix of singles, pairs, and triples

A **matrix** is a batch of experiments. In this lab, the `matrix` command runs **16 experiments for one use case with one configuration**. You choose three problems and the system tries each problem alone, every pair in both orders, and all three in every order. It also runs a healthy baseline for comparison. One command saves you from typing 16 separate `run` commands.

For example, `--problems lost-reply consumer-slow storage-loss` selects these problems:

- **A: a worker's first reply is not received** (`lost-reply`, related to retries and idempotency).
- **B: a message reader processes messages slowly** (`consumer-slow`, related to temporal decoupling and delivery versus processing).
- **C: a storage node is unreachable** (`storage-loss`, related to replication and deciding when to retry; the node's data is not deleted).

A, B, and C are just shorthand for your three selected problems. The batch contains:

- One run with no problems.
- Three single-problem runs: A, B, C.
- Six ordered pairs: A→B, B→A, A→C, C→A, B→C, C→B.
- Six ordered triples: A→B→C, A→C→B, B→A→C, B→C→A, C→A→B, C→B→A.

That is **1 + 3 + 6 + 6 = 16 schedules per configuration**.

The arrow means **“starts first, then,” not “finishes, then.”** With the default `--fault-spacing 5s` and `--recover-at 25s`, A→B means:

1. At 5 simulated seconds, worker replies start being lost.
2. At 10 seconds, the message reader also becomes slow. Both problems are now active.
3. At 25 seconds, both injected conditions are removed. Work that accumulated may still need to finish; recovery does not undo earlier losses or duplicate effects.

B→A reverses which problem starts first. A→B→C adds the unreachable storage node at 15 seconds, so all three problems overlap from 15 to 25 seconds. The matrix runs every listed schedule automatically.

**Within a matrix, your use case, configuration, mitigation order, and base workload stay the same; only the fault schedule changes.** Surges intentionally add requests. The command does not choose settings or mitigations for you. Running one matrix without request protections and another with your chosen protections produces **32 experiments: 16 for each configuration**. Compare matching schedules to see what your choices changed.

For assessed runs, starts are at 5, 10, and 15 seconds as needed and recovery is at 25 seconds. Set `--duration` to the observation period required by your case; the CLI default of 40 seconds is only a quick-start setting. These are simulated times, so a 60-second experiment does not require waiting a real minute.

First measure a configuration without request protections:

```bash
python final_project/distributed_ai_lab.py matrix --use-case 2 \
  --messaging-streaming STREAM --messaging-use events \
  --event-use memory --event-use archive \
  --problems lost-reply consumer-slow storage-loss --duration 60s
```

Then repeat the same schedules with a candidate protection chain:

```bash
python final_project/distributed_ai_lab.py matrix --use-case 2 \
  --messaging-streaming STREAM --messaging-use events \
  --event-use memory --event-use archive \
  --problems lost-reply consumer-slow storage-loss --duration 60s \
  --mitigation deadline --mitigation queue --mitigation retry \
  --mitigation circuit-breaker --mitigation attempt-timeout \
  --deadline 5s --attempt-timeout 500ms --max-attempts 3 \
  --backoff exponential --jitter on --queue-limit 12
```

These commands illustrate the method, not the best design. “Unprotected” means no selected request middleware; the case's storage settings and finite capacity still apply. If your experiment concerns broker protection, compare the relevant inbox/outbox settings explicitly as well.

Then change **at least one mitigation order**, keeping all other settings the same. Run the changed order on at least one ordered pair and two different ordered triples. Explain what the first protection sees, what resources remain held while retry waits, and which budget can expire first. You may use another complete matrix if that makes comparison easier.

Use the fixed workload, fault times, recovery time, observation period, and resource limits in the case requirements for assessed runs. The 60 base requests at three per second continue arriving until about 20 seconds. You may run additional exploratory workloads, but they do not replace these comparisons or change the acceptance criteria.

## Investigate messaging and streaming

Every student must compare messaging choices and identify what each message represents and who consumes it. A final DIRECT design is acceptable only if it meets every requirement of your case. Compare it with a meaningful QUEUE or STREAM configuration. A case requiring a replayable source cannot omit that capability.

If you select a retained stream, investigate at least two of the following: distribution versus independent readers; keys, partitions, and parallelism; time windows; late data; state recovery; retention and replay; compaction and deletion; producer acknowledgments. If your case can meet its requirements without a retained stream, perform a smaller stream comparison and explain the decision. The [investigation reference](LAB_REFERENCE.md#messaging-and-streaming-investigation) provides the relevant flags and explains what to examine.

Connect your observations to the messaging and streaming outline. Explain the difference between what the lab actually demonstrates and what a real service would need, such as broker metadata, partition leaders, storage, or stream processing.

## Connect your results to the resilience study guide

Explain the causes of the outcomes you observe. Address applicable topics such as timeouts, retries and idempotency, overload, thundering herds, progressive collapse, and message recovery. The [resilience reference](LAB_REFERENCE.md#connect-your-results-to-the-resilience-study-guide) suggests questions for each. Distinguish results you measured from predictions about designs the lab does not deploy, such as separate cells or a standby site.

## Save and submit evidence for your use case

Each use case has its own evidence folder. When you run the supplied lab, each `run` or `matrix` automatically saves its results in a new folder for the selected case in the checkout containing the lab. Copy that case folder to your group repository for submission:

```text
final_project/
  use_case_2.md                              # Your individual report
  submission_evidence/
    use_case_2/                              # Evidence for the writing assistant
      run-.../                               # One run and all its files
      matrix-.../                            # Matrix and its 16 run folders
      matrix-.../                            # Your comparison matrix
      run-.../                               # Your other runs and probes
```

This example is for use case 2. Replace `use_case_2` with your own selected case number. The `...` stands for the unique date, time, and identifier in each actual folder name. Because group members select different cases, each member uses a different case folder. Each command prints its automatically generated folder; keep track of which experiment it contains so you can link it in your report.

**Include the complete output of every run you use in your report**, including both required matrices, essential checks, changed-order tests, request-delivery comparisons, the surge investigation, and other experiments supporting your conclusions. Results are saved automatically; no `--output` flag is needed. Do not use `--no-evidence` for these experiments because it removes the temporary results. If you used an optional `--output` location elsewhere, copy its entire output folder into your use case evidence folder without changing its contents.

Each run contains a `config.json` file with the command that was run, its settings, and the commit of the checkout that ran it, plus `summary.md`, `summary.json`, and the other generated results and data files. The recorded commit does not capture uncommitted code changes; run from a clean supplied checkout and record any changes separately. Keep the complete run folders, including the `.sqlite3` files, as well as each matrix's `matrix.json` and all 16 child folders. These files can be large; do not include virtual environments, unrelated files, or temporary database files.

In your report, give the command you ran, the result you observed, and a **relative link** to the relevant evidence folder or file for every important claim. For example, a report saved in `final_project/use_case_2.md` can link to `[the baseline](submission_evidence/use_case_2/RUN_FOLDER/summary.json)` for case 2; replace `RUN_FOLDER` with the actual folder printed by the lab. For a matrix, each child `config.json` records the matrix command and that child's particular fault schedule. A successful command alone does not establish that a requirement was met; link to the results that support your conclusion, and mark an outcome **not demonstrated** when the saved evidence does not establish it. The files support review and reproduction, but cannot by themselves prove who ran a command.

The example commands above save your report and evidence in the supplied course checkout. Before committing, copy them into the **separate group repository**. For example, while in the supplied course repository, replace `/absolute/path/to/group-repository` with the actual path to your group's checkout and replace `2` with your case number:

```bash
mkdir -p /absolute/path/to/group-repository/final_project/submission_evidence
cp final_project/use_case_2.md /absolute/path/to/group-repository/final_project/
cp -R final_project/submission_evidence/use_case_2 \
  /absolute/path/to/group-repository/final_project/submission_evidence/
```

You may use your file manager instead. Coordinate with your group before copying so you do not overwrite anyone's work. If you already ran the supplied lab from a complete copy in your group checkout, the files are already there; do not copy over your group's earlier project files.

Then work from the **group repository** and follow your group's Git workflow. For example, replace the case number with yours:

```bash
cd /absolute/path/to/group-repository
git add final_project/use_case_2.md
git add -f final_project/submission_evidence/use_case_2/
git status
git commit -m "Submit my use case 2 report and evidence"
git push origin main
```

The `-f` on the evidence folder includes generated data files even if the group repository ignores them. Check `git status` before committing to confirm the report and complete case folder are present, without a virtual environment or unrelated files. Confirm that your work is on your group's **main branch** and that your evidence links open there. The push command assumes you are on the group's `main` branch and `origin` names its remote; follow your group's workflow if it differs. Do not push your submission to the supplied course repository.

### What to look at in the saved results

Start with `config.json`, `summary.md`, and `summary.json`: they show your settings, command, and recorded outcomes. `requests.jsonl` records finished submissions; `observations.jsonl` also includes submissions still pending. Other saved files preserve detailed events and application state for checking the case's data and recovery requirements. Compare matched schedules from your two matrices. Explain completed, failed, reduced, and unfinished work; a fast failure is not a successful answer.

The lab also provides optional diagnostic tools, but **observability is not taught or graded in this project**. You do not need to learn tracing, monitoring terminology, or special diagnostic commands. The case requirements still apply: use the supplied result files as evidence for response timing, correct records, and recovery. The `metrics` activity required by some cases is part of the simulated application, not an observability assignment.

## Write your individual report

Use the [individual report template](REPORT_TEMPLATE.md) as a guide. Generate a copy for your chosen case:

```bash
python final_project/distributed_ai_lab.py report-template \
  --use-case 2 --output final_project/use_case_2.md
```

The command fills in the case name and description path and refuses to overwrite an existing report. You may instead copy the template and replace its placeholders yourself. Edit your individual copy, then copy it to your group repository as described above; the case descriptions in `use_cases/` are supplied reading, not your submission. Include:

1. Your name, group, case, and the commit of the checkout used to run the experiments.
2. The fixed case requirements, including an acceptance checklist with a verdict and evidence for every required outcome.
3. A decision table covering the ten storage and coordination topics, with alternatives and costs. Include experiments changing at least three relevant choices.
4. Your messaging purpose, transport decision, selected activities, and comparison with an alternative, including how requests reach the AI worker and what happens during a surge.
5. Why your three problems are relevant; predictions and observations for all 16 schedules in both initial and protected configurations.
6. The exact ordered mitigation chain, a changed-order comparison, and an explanation of why order affects behavior.
7. Your streaming/recovery investigation and connections to the messaging and streaming outline and the resilience study guide.
8. A final recommended command/configuration, unresolved weaknesses, and a situation in which you would choose differently. [How the lab compares with real AI services](REAL_AI_SERVICES.md) can help; label any claim about a real service as a prediction.
9. Your individual contribution and sources. Link each conclusion to the saved evidence for your use case.

A table can summarize the 32 main runs. Spend the most explanation on surprising results, important tradeoffs, and causal evidence. An unsuccessful configuration can be excellent evidence if you explain what failed and why.

## Final exam

Each student will either give an individual presentation of their submitted project work, lasting no more than six minutes, or take a 100-question multiple-choice quiz. Presentations will be recorded for later evaluation. Record your choice in your individual report using the field in the report template. Read the [final exam instructions and presentation grading breakdown](FINAL_EXAM.md) for the requirements and quiz coverage. The exam does not replace your individual project submission.

## Suggested schedule and assessment

| Time | Work |
| --- | --- |
| First 3 days | Allocate unique cases, install, run a baseline, copy the fixed acceptance criteria and state predictions. |
| Rest of week 1 | Compare relevant storage and coordination choices and decide where messaging might help. |
| Week 2 | Run the two fault matrices, investigate mitigation ordering, and examine recovery/streaming. |
| Final half week | Check reproducibility, compare conclusions within the group, finish individual reports on main. |

The assessment considers both the fixed requirements and the evidence used to explain the design. A well-supported diagnosis can earn investigation credit while its unmet service requirement remains recorded as a failure.

| Assessment | Weight |
| --- | --- |
| Understanding the use case and sound storage and coordination tradeoffs | 25% |
| Complete fault schedules and reproducible experiment evidence | 25% |
| Resilience reasoning and mitigation ordering | 25% |
| Messaging/streaming purpose and recovery reasoning | 15% |
| Clear individual explanation and honest limitations | 10% |

## What the simulator does and does not establish

The lab is a deterministic, single-machine teaching simulation. It uses the supplied storage-node implementation and instructor reference policies in an isolated interpreter, using in-process links to simulate communication. SQLite supplies real local transactions for the lab's result/event/view store. Simulated times, capacities, and faults are not production benchmarks or process-crash tests.

The storage and coordination policies are teaching implementations. Their in-memory logs, session metadata, duplicate tracking, election behavior, and prepared transactions do not establish production durability or consensus. Some modes interact imperfectly; failed writes, mismatches, and partial effects are evidence to report. `ACK_ONE` may still attempt copying to peers, and choosing log/snapshot modes does not make this adapter a disk-recovery benchmark. CRDT modes merge comma-separated token sets, not arbitrary JSON documents. The `APP_RECONCILE` reference uses timestamp-based replacement. Do not infer a guarantee from a mode's name.

The broker's replicas/in-sync acknowledgments are simulated; it is not running three broker processes. Reader loss erases selected local state while preserving the lab's journal/offset store. Application idempotency is in memory for the duration of a run. Outbox and inbox boundaries protect the simulated local operations; they do not make arbitrary external actions exactly once.

The fixed responses do not assess generated-answer quality, authorization, prompt safety, real token streaming, or private data handling. “Streaming” here means a retained sequence of application records. The LLM-serving reading explains the surrounding service work; AI model training and inference internals are outside this project.

The simulated AI worker also differs from a real model server in ways that matter for your conclusions: it is chosen by strict rotation rather than by load, its time does not depend on input or answer length, it repeats the same answer on retry, and it never reads the conversation history or policies it would depend on. [How the lab compares with real AI services](REAL_AI_SERVICES.md) explains each difference and what it means for your recommendation.
