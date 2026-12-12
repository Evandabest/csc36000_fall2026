# How the lab compares with real AI services

The lab is built like a real AI service. It takes requests, protects limited capacity, saves records, and passes messages between parts. That part is close to real life. What the lab keeps simple is the **AI worker**, the part that produces the answer.

This page explains what each part of the lab stands for in a real service, and where the lab is simpler than real life.

## How to use this page

- Use it when you write your recommendation and the "situation in which you would choose differently" in your report.
- Your results must still come from your saved runs. Anything you say about a real service is a **prediction**, not a measurement. Say so in your report.

## What each part of the lab stands for

| In the lab | In a real AI service |
| --- | --- |
| Protections (`--mitigation`) | The same ideas. Real services limit how fast each customer can send requests, set time limits, retry failed calls after a pause, stop calling a part that keeps failing, and give a simpler answer when needed. |
| AI workers (`--runners`, `--runner-capacity`) | Computers that run the AI model. Each one works on many requests at once. How many it can handle depends mostly on its memory. |
| Application workers (`--workers`) | The ordinary servers that receive requests and decide how many to let in before passing them to the AI model. |
| Sending requests (`--messaging-use requests`) | Chat requests usually go straight to the model. Big jobs, like summarizing a stack of documents, usually wait in a job queue and are picked up later. |
| Storage computers `n0`–`n2` and the ten storage choices | A database. A real database makes the same kinds of choices inside it: where data goes, how many copies to keep, and when a save counts as done. You usually pick them with settings instead of writing them yourself. |
| Result store and outbox (`--outbox`) | The app's own database. Saving the result and a note to "send this message later" in one step is a common real pattern. |
| Result activities (`archive`, `memory`, `usage`, `notifications`, `metrics`, `knowledge`) | Message streams that feed separate parts of the service: a history log, saved conversations, billing, notifications, usage charts, and search. |
| Fictional credits (`usage`) | Real services charge by how much text goes in and comes out. Each charge must be recorded exactly once. |
| Knowledge view and policy withdrawal | The search index an assistant looks things up in before answering. When a document is removed, it must also disappear from the index and stay gone if the index is rebuilt. |
| Reduced answers (`degrade`) | A smaller, cheaper model, an answer saved earlier, or a clear "please try again later." |
| Two linked records (cases 5 and 6) | If both records are in one database, one database transaction is enough. If a step uses an outside company, such as a payment or booking service, the usual approach is a saga: do each step, and undo the earlier steps if a later one fails. |

## Five ways the lab is simpler than real life

### 1. How a request picks an AI worker

- **In the lab:** requests go to the AI workers in a fixed turn order. If the chosen worker is full, the request is turned away, even if another worker is free. A retry sends it to the next worker.
- **In real life:** a load balancer sends each request to the least busy worker and stops sending work to a worker that is down. When things get busy, requests usually wait and get slower before any are turned away.
- **For your report:** some "overloaded" results come from the fixed turn order, not from a real lack of capacity. If a retry helped mainly by moving work to another worker, say that a real load balancer would usually do this without a retry.

### 2. How long an answer takes

- **In the lab:** each case has a set time for the AI worker, give or take 20%. Quick questions and documents take the same time unless you turn on `slow-documents`.
- **In real life:** longer questions and longer answers take more time. Summarizing a long document can take much longer than a short chat reply.
- **For your report:** keeping document work apart from quick questions, for example with a bulkhead, matters more in real life than your normal runs show.

### 3. How the answer arrives

- **In the lab:** the whole answer arrives at once, or not at all.
- **In real life:** chat and caption services usually show the answer a few words at a time as it is produced. Speed is often measured by how soon the first words appear. A time limit can cut off an answer halfway.

### 4. What a retry returns

- **In the lab:** every attempt returns the same fixed answer.
- **In real life:** asking an AI model again usually gives a different answer. So a retry raises new questions: which version did the user see, which one was saved, and which one was charged?
- **For your report:** in a real service, handling a repeated request safely means returning the first saved answer instead of making a new one. It also means not charging twice.

### 5. Whether the AI worker reads saved records

- **In the lab:** records such as conversation history and policies are saved after the answer. The AI worker never reads them, so old or missing records can only cause a wrong *record*.
- **In real life:** a writing assistant reads the conversation so far before writing the next revision, and a policy assistant looks up the current policies first. Old or missing records can cause a wrong *answer*.
- **For your report:** when you discuss session models, memory, or the knowledge view, explain what the next answer would have been in a real service.

## What the lab leaves out

- **Adding capacity takes time.** Starting a new AI worker in real life can take minutes. In the lab, `--runners` stays the same for the whole run.
- **Cost.** Real services pay for computer time and for the amount of text handled. The lab counts AI worker starts and fictional credits instead.
- **Reusing answers.** Real services can save and reuse answers to repeated questions.
- **Safety and access.** Content filters, logins, and private data are outside this project.
- **New model versions.** Switching to a new version of the AI model is not part of the lab.
- **"Try again in N seconds."** Real services often tell a client how long to wait. The lab's back pressure always waits one simulated second.

## Example

Keep what you measured separate from what you predict, and link evidence only for what you measured. Replace the brackets with your own numbers and link:

> **Measured:** with `--runners 2`, [N] of [M] requests failed with a dependency error while one AI worker was unavailable. Adding `--mitigation retry` reduced that to [K] ([link to your run's `summary.json`]).
>
> **Prediction:** a real load balancer usually stops sending requests to a worker that is down, so fewer requests would fail in the first place. I would still keep retry, because it also helps when a reply is lost.

[Return to the project instructions](README.md)
