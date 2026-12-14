# Synthetic demo walkthrough

**Target duration** 2 minutes 40 seconds. Start on New research with the [live public demo](https://talent-market-scout-9uog.onrender.com) (allow 50+ seconds for a Render Free cold start if idle) or the [credential-free local preview](../../README.md#quick-start-without-credentials) running. Keep the fictional Texas report handy for the final import when using the local preview (public import is disabled on Render). [Texas JSON](../examples/texas-mechanical-engineer.json)

| Time | Screen action | Narration |
| --- | --- | --- |
| 0:00–0:15 | Show New research. Point to the synthetic mode label. | “I'm Fardeen Raza. Talent Market Scout turns a hiring request into a brief a recruiter can trace back to observations. Every listing and salary you see in this demo is fictional.” |
| 0:15–0:35 | Enter **Data Analyst, Bangalore** and start. Let the progress screen settle, then open the brief. | “This request already identifies a role and a market, so the workflow goes straight to a search plan. The progress view shows the graph stages and the counts from retrieval and filtering.” |
| 0:35–1:05 | Show the overview, Compensation and Skills. Open an evidence label and close it. | “The overview shows the observed sample and evidence coverage. Compensation groups comparable observations. Skills come from checked excerpts. I can open a citation to inspect the underlying reference. The illustrated pay and skills are only part of the fictional dataset.” |
| 1:05–1:30 | Start another run with **Engineer, Texas**. Wait for the question and refresh once. | “Engineer is ambiguous, so LangGraph interrupts before discovery and asks for the engineering specialty. A refresh returns to the paused run because the checkpoint is still held by the server.” |
| 1:30–1:50 | Choose **Mechanical Engineer** and continue. Open the completed brief and briefly show Run notes. | “The answer resumes the original thread. The approved plan preserves Texas and records my clarification. Run notes show how the search and analysis were performed.” |
| 1:50–2:15 | Go to Examples, select **Import a saved brief**, and open the fictional Texas JSON. Show overview and search notes. | “This second Texas artifact is a saved fictional run. It uses the same interrupt and resume, but none of its searches yielded usable postings. The brief explains the limit and leaves unsupported market conclusions unavailable.” |
| 2:15–2:40 | Return to overview or show the README architecture diagram. | “LangGraph owns the workflow. Deterministic code computes statistics, and model findings need source support. The regression suite includes a 221-posting synthetic run. Provider coverage and rate limits can limit real results, and a server restart ends an in-memory run. A useful brief makes those limits visible.” |

## Recording checklist

- Run the live public demo or local synthetic-only factory and verify its mode before recording. Use a clean browser profile and a 1,440 px viewport.
- Rehearse the two requests and test the local Texas fixture import. Keep the file picker free of unrelated files or trim that segment after recording.
- Minimize unrelated windows, tabs and notifications. Exclude `.env`, private reports and provider logs.
- Capture the clarification and actual progress. If work finishes quickly, use the completed timeline that records the stages.
- Check playback, audio, legibility and duration. Add the final verified video link to the submission checklist. Recording is pending.
