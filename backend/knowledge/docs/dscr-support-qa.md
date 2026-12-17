---
doc: Support of MMTC DSCR product - Sep 2026
url: https://toorakcapital.atlassian.net/wiki/spaces/MP/pages/4270030849
last_updated: 2026-10-13
---

## Waiver escalation
Processor is not part of the waiver escalation process. The LO can escalate directly to UW/CC. CC can escalate further to Credit if pricing is needed.

## Termsheet and broker fees
The LOS termsheet is currently the same as the Sizer termsheet. The termsheet is the same for direct and broker loans: direct loans have no broker fee and carry a lender fee; broker loans carry a broker fee configured in the termsheet.

## Rate lock expiration and extension
If the rate lock has expired, the MMTC team cannot fund the loan and TRK cannot purchase it. The processor extends the rate lock as part of processing steps. If docs are drawn and the rate lock expires, the wire should not happen. When a rate is extended the interest rate can change, so thresholds are to be created for when CC resubmission is not needed. Rate lock does not need to be handled in post close; the MMTC loan is funded and purchased by TRK immediately. Tech is to create the workflow.

## Purchase workflow
DSCR loans leverage the current purchase workflow: they are submitted as advance funded (AF) in preclose, purchased in preclose, and moved to postclose. The preclose purchase triggers the post close purchase, then due diligence for final grade and collateral is cleared. Purchase should happen as soon as possible, before post close review. Post close conditions (for example insurance discrepancy or appraisal updates) must be monitored. An email is sent to the LAT team.

## Critical test failures
All critical fails need to be addressed in Sizer; loans will not be submitted to LOS with critical fails. In LOS, a critical fail must be addressed before rate lock. If a rate-locked loan became ineligible due to critical fails, that scenario cannot occur because fails have to be caught before rate lock.

## Internal conditions and LOS access
Whether internal MMTC conditions and LBT conditions need to sync between LOS and TC is open; initially LAT can have access to LOS to see MMTC loans.

## Duplicate properties
LOS has no duplicate property check. Ideally an LO works independently on different loans with different addresses. What should happen when a loan with the same address already exists in TC is an open question.

## Open reporting and policy items
Open items owned by Ashton or MMTC with no answer recorded: total active DSCR loans calculation, borrower concentration limit calculation, multi-property loan behaviour, whether a program is shown as eligible while waivers are requested or only when approved, restrictions on data changes after a stage, white label loan purchase, and whether funding a loan in LOS changes its status in TC (needs the MMTC treasury team).
