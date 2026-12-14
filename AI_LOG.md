# AI work log

Use this log to keep AI-assisted changes reviewable. Replace the prompt summaries with the exact prompt/version used for meaningful changes, and record what was checked by a person.

## Key prompts used in this project

1. **Clarify a meeting:** “Extract explicit client requirements from this transcript. Keep unknowns as questions, use stable item IDs, and do not turn assumptions into commitments.”
2. **Check existing features:** “Does the Knowledge Brain document a built-in setting for this requirement? Use only documented evidence, cite the source, and say when it is unknown.”
3. **Estimate work:** “Break each requirement into implementation and validation tasks with realistic hours, assumptions, and risks. Treat missing provider or CRM details as dependencies.”
4. **Write a proposal:** “Summarize this scope for a client. Use the supplied estimate, state open dependencies, promise no dates or prices, and keep it marked as a draft pending human approval.”
5. **Compare scope versions:** “Compare the new meeting with the existing SOW. Return additions, modifications, removals, questions, and distinguish baseline work from a new change order.”

## Review note — launcher command fixed

- **Suggestion rejected:** the initial startup script used `npm --prefix task2_inbox_agent install`.
- **Observed issue:** on Windows Git Bash, npm initially tried to open the monorepo-root `package.json` and exited with `ENOENT`; after correcting that, the launcher could not find `node` because this shell exposes `node.exe` instead.
- **Fix:** run `npm install` after changing the working directory to `task2_inbox_agent`, and let the launcher select `node` or `node.exe` from `PATH`.
- **Validation:** npm installed the package set successfully and the installed `tsx` CLI ran through `node.exe`. A full end-to-end startup/evaluation still needs to complete before claiming all services are verified.

## Entry template

- Date / change:
- Prompt or model suggestion:
- Accepted, edited, or rejected:
- Reason and evidence:
- Human check / test:
