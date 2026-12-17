---
doc: DSCR GuidelineUpdate
url: https://toorakcapital.atlassian.net/wiki/spaces/MP/pages/4150951985
last_updated: 2026-08-11
---

## Current logic and target logic
Currently every time the frontend calls the DSCR guideline API, LOS hits TC, stores the result in the database and returns it. Target: a frontend GET reads the guideline from the LOS database and does not call TC; LOS calls the TC API and stores the result only when the loan is updated. This was done as part of the Bridge guideline work.

## Keeping guidelines in sync with the rate sheet
The TC rate sheet can change daily, which would leave stored guidelines stale. To avoid that, TC publishes an event to its topic whenever the rate sheet is updated, LOS subscribes, validates the payload, and publishes an internal event to start batch processing of loan updates, then acknowledges the TC event.

## Batch processing of stale loans
The internal batch listener calls the task API; if messages remain it publishes the next internal message and acknowledges the current one until all are processed. If the API errors and the failed count equals the batch count, the failure is logged (and alerted) and the message acknowledged. The task API fetches stale loans in batches of 50. A loan is stale if it is active, not rate locked, program eligible, and its last batch run timestamp is earlier than the TC event timestamp. For each, getAndSaveDscrguideline updates the guideline and the batch executed timestamp is saved in the loan detail flags column.
