# Individual report: use case {{CASE_NUMBER}} — {{CASE_TITLE}}

**Report due: December 16, 2026, at 6:30 p.m.** Submit it on the main branch of your group's repository.

- Student name: [Your name]
- Group: [Group name]
- Repository checkout commit: [Commit used for your experiments]
- Final exam choice: [Choose one: individual presentation or 100-question multiple-choice quiz]

Presentations will be recorded for later evaluation.

> **How to use this template:** Generate your own copy with the `report-template` command in the project README, or copy this file to `final_project/use_case_N.md` and replace `N`, the placeholders, and the bracketed instructions with your own work. Do not edit this shared template. This file is a guide; a table row by itself does not prove a requirement. Add rows and explanations where needed. Submit your own report on your group's main branch.

## 1. My use case and its required outcomes

[Describe what the user asks the service to do and what the service must deliver. Explain the roles of the request handler, AI worker, storage computers, and any message readers. Describe the actual simulation, including its limits.]

My case description and exact requirements are in `final_project/use_cases/use_case_{{CASE_NUMBER}}.md` in the supplied course repository. The project README there gives the shared workload, fault, recovery, and resource rules.

[Copy every specific requirement from your case into the checklist. Add rows for every required schedule and essential probe. Record met, not met, or not demonstrated using evidence; an unknown or missing observation is not a pass. The following empty rows show the format, not answers.]

| Required outcome | Schedule or probe | Met / not met / not demonstrated | Evidence and explanation |
| --- | --- | --- | --- |
| [Exact normal-service requirement] | [Baseline] | [Verdict] | [Relative link and explanation] |
| [Exact failure-service requirement] | [Schedule] | [Verdict] | [Relative link and explanation] |
| [Exact data or recovery requirement] | [Schedule or probe] | [Verdict] | [Relative link and explanation] |

## 2. Storage and coordination decisions

[Discuss all ten topics. Identify where the case actually uses each one. If a topic is not exercised or not central, say so and explain why; do not claim that changing an unused option affected the result. Compare at least three relevant choices, changing one at a time initially.]

| Topic | My choice | Alternative or relevance | Tradeoff and evidence |
| --- | --- | --- | --- |
| Partitioning | | | |
| Request routing | | | |
| Leader replication | | | |
| Replication | | | |
| Write completion | | | |
| Conflict resolution | | | |
| Processing guarantees and resume | | | |
| Session models | | | |
| Leader election | | | |
| Atomic commit | | | |

## 3. Messaging and streaming

[Explain what the messages carry, who receives them, which required activities are enabled, and whether messaging is used for requests, completion notices, both, or neither. Compare DIRECT with a meaningful QUEUE or STREAM configuration. Explain your choice, its costs, and how it meets the case's requirements.]

| Configuration | Purpose and activities | Result and evidence | Benefit / cost |
| --- | --- | --- | --- |
| [First configuration] | | | |
| [Comparison] | | | |

[For a retained stream, investigate at least two of the options listed in the project README. If your final design does not need a retained stream, perform the required smaller stream comparison. Include every recovery/view check required by your case.]

### Getting requests to the AI worker

[Compare direct delivery with a queue or stream carrying requests, keeping the workload, other settings, result activities, and fault schedule the same. You may reuse other required runs. Explain what happens if a message cannot be handed off, arrives twice, or waits past the caller's deadline. Identify the command and link the evidence for each side of the comparison. Explain which path you recommend and why.]

[Compare a normal run with a single `surge` run to investigate unusually high incoming demand. Reuse the matching matrix runs if your matrix includes `surge`; otherwise run one extra single-surge experiment. Explain how many requests were offered, how many reached workers, which waited or failed, and how the selected protections affected the result. Extra surge probes for cases whose assessed menu omits `surge` are explorations, not changes to the case's failure-service requirements.]

## 4. My three problems and predictions

[Choose three permitted problems. Use the reading's terminology, explain each situation in everyday words, and record its CLI name. Include your case's essential single-problem checks separately if they are not already in your matrix.]

| Problem | What happens and why it matters | CLI name | My prediction |
| --- | --- | --- | --- |
| A | | | |
| B | | | |
| C | | | |

## 5. Experiments and evidence

[Run all 16 schedules with no request protections and the same 16 with your chosen protection chain. A→B means A starts first and remains active when B starts. The lab automatically saves each run or matrix under `submission_evidence/use_case_{{CASE_NUMBER}}/` and prints its folder. Include exact commands, configuration files, resource settings, and relative links to those complete saved folders and results. Do not use `--no-evidence` for work you need to submit. A row may link to a supporting table with more detail.]

| Schedule | Prediction | Without protections: outcome and evidence | With protections: outcome and evidence |
| --- | --- | --- | --- |
| No problem | | | |
| A | | | |
| B | | | |
| C | | | |
| A→B | | | |
| B→A | | | |
| A→C | | | |
| C→A | | | |
| B→C | | | |
| C→B | | | |
| A→B→C | | | |
| A→C→B | | | |
| B→A→C | | | |
| B→C→A | | | |
| C→A→B | | | |
| C→B→A | | | |

[Show exact commands and relative links to your case's complete evidence folders for the baseline, both matrices, essential single-problem checks, and any additional probes. Each run saves the command and settings in `config.json`. For every conclusion, identify the recorded result that supports it. Explain failures, pending work, and unexpected results. Do not count only successful requests.]

## 6. Protection order

[Show the exact ordered protection flags and explain what each protection surrounds. Change at least one order while keeping other settings the same; test the changed order on at least one ordered pair and two different ordered triples. Compare resource use, waiting, retries, and which timeout can expire first. Link the commands and results.]

## 7. Recovery and streaming investigation

[Describe your selected investigations, commands, and results. Address your case's required views and recovery checks; explain delivery versus completed processing, and any relevant late events, retention, replay, or duplicate handling. Relate observations to the course readings.]

## 8. Recommendation and limitations

[Provide the final command or configuration and explain the tradeoffs. State whether every fixed requirement is met, not met, or not demonstrated. Describe unresolved problems and when another configuration might be preferable. Label all measured times as simulated.]

## 9. Individual contribution and sources

[Explain what you personally ran, observed, and analyzed. Cite readings and link the evidence in your case's `submission_evidence/use_case_{{CASE_NUMBER}}/` folder. Commit your report and complete evidence folder to your group repository's main branch.]
