# Final exam: explain your project decisions

For the final exam, each student chooses one of these options:

1. Present and explain their individual final project submission.
2. Take a 100-question multiple-choice quiz.

Each student completes the exam individually, even though the project is completed within a group. Both options are graded out of 100 points. **Record your choice in the “Final exam choice” field of your individual report** (`final_project/use_case_N.md`), selecting either the presentation or the quiz. You must still submit your individual project report and evidence for your use case, whichever exam option you choose.

## Option 1: individual presentation

Present the work you submitted for your use case. **Your presentation will be recorded for the instructor to evaluate later.** Your presentation must be **no longer than six minutes**. The instructor may ask you to clarify your reasoning during that time; allow time for your answers within the six-minute limit.

The purpose is to show that you understand the decisions in your submission. **Explain your tradeoffs in your own words without reading from a document, a screen, slides, or notes.** You may display a diagram or a result to illustrate your explanation, but do not read your explanation from it. You do not need to memorize complete commands or every number in your evidence.

Choose a few decisions that matter most to your use case. You do not have enough time to list all ten distributed topics or describe all 16 fault schedules. Be ready to explain:

- **The situation and workflow:** Who uses the service, what happens to a request, and what must the service deliver?
- **Distributed choices:** Which storage or coordination settings did you choose? What alternative did you consider, and what does each choice gain or cost the service?
- **Messaging:** What travels between components, and why did you choose direct delivery, a queue, or a stream? What is a disadvantage of your choice?
- **Problems and protections:** Describe a problem you introduced, the protections you selected, and why their order matters. Explain a cost or limitation of the protections.
- **Evidence and conclusion:** Describe a comparison you actually ran and what happened. Identify a requirement your design met or did not meet, support that conclusion with your results, and explain what you would improve or choose differently.

You may discuss a failed experiment. An honest explanation of why a setting failed and what you learned from it is valuable. Distinguish what your simulation showed from what you expect a real service to do. Observability is not graded in this presentation.

### Presentation grade: 100 points

| What is assessed | Points | What to demonstrate |
| --- | ---: | --- |
| Use case and workflow | 15 | Clearly explain the user's need, the path of a request, and the outcome the service must provide. |
| Distributed storage and coordination tradeoffs | 25 | Explain important choices and reasonable alternatives, including their benefits and costs for your case. |
| Messaging and request delivery | 20 | Explain your messaging purpose and transport choice, including a meaningful alternative and tradeoff. |
| Resilience decisions | 20 | Explain a problem, your protections and their order, and a resulting cost or limitation. |
| Evidence and conclusions | 20 | Explain results from your own experiments accurately, including unmet requirements or uncertainty and what you learned. |
| **Total** | **100** | |

The instructor assesses how well you explain and reason about your work independently across these categories. Reading a prepared explanation does not demonstrate that understanding. The presentation grade is separate from the written project's assessment described in the [project README](README.md).

## Option 2: multiple-choice quiz

If you do not want to present, you may take a **100-question multiple-choice quiz** instead. The quiz covers:

- All readings assigned for the midterm. Use the midterm reading list announced in class.
- Your submission for this project, including your use case, decisions, experiments, and conclusions.

Each correct answer is worth one point, for a total of 100 points. Prepare to explain your own project decisions through the questions as well as to apply concepts from the readings. The instructor will provide the quiz schedule and administration details.
