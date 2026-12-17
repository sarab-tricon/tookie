---
doc: MMTC DSCR product E2E workflow
url: https://toorakcapital.atlassian.net/wiki/spaces/MP/pages/3803480065
last_updated: 2026-09-23
---

## Origination: Sizer and LO
LO uses only detailed sizing; quick loan sizing is removed. The LOS id is created when the loan scenario is submitted to LOS. All fields LOS needs must be captured in Sizer at the point of submit to LOS. A primary guarantor and an individual are mandatory. For DSCR, TC takes the lower FICO as a user input irrespective of who is primary. For Bridge, the primary guarantor is auto-calculated from the higher FICO with a minimum of 25% ownership.

## Escalation
When Sizer validation fails the LO escalates to the processor and then to UW (implemented in Sizer). As of 9/23 the escalation process in Sizer is to be redone; the goal is for the LO to submit to UW/CC directly. Delegated authority: LOS can be configured with delegated authority and CC voting as 0 so CC can be bypassed.

## Processing and conditions
Initial processing and final processing are separate; based on the doc checklist a loan moves from initial to final processing. Documents go to TPR at final preclose, when the loan is locked and pushed from LOS into TC. For internal conditions, items can be marked to close in post close; for external conditions this is not settled. All conditions need to be cleared before closing, with a senior-level override to send conditions to post close. With zero conditions the system moves the loan to UW final.

## CC resubmission
Any data point change after approval requires resubmission, and closing documents must match the UW approval. A change in interest rate, liquidity, loan fee or discount points triggers resubmission. Tolerances are to be defined later.

## Rate lock
Rate lock is done by the processor; UW and CC have view-only access and can see pricing and leverage information. If the rate lock is expired, MMTC cannot fund and TRK cannot purchase. Rate extension does not happen in TC and get sent back to LOS.

## LOS to TC submission and purchase
LOS submits to TC at Postclose IR (decided 9/16/2026, replacing Preclose RIP). MMTC DSCR is purchased in preclose, which triggers the post close purchase; then due diligence for final grade and collateral is cleared. Purchase is done as soon as possible before post close review.

## Post close and data warehouse
Post close data updates synced from TC to LOS follow the same process as TPR. The data warehouse can capture DSCR preclose loans from the LOS common module and reports are not impacted.
