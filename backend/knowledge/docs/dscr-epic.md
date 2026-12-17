---
doc: DSCR (epic MER-1414)
url: https://toorakcapital.atlassian.net/wiki/spaces/MP/pages/3754721281
last_updated: 2026-08-21
---

## Schema changes
UAT feedback added new columns under properties: number_of_properties INTEGER, flood_zone BOOLEAN, assignment_fee NUMERIC.

## API changes
All POST, PUT, PATCH and GET APIs support the new fields. The Create Loan API exposed in the BFF includes the new fields so the TC team can use the same API for Sizer to LOS. New APIs: TC guideline API integration, program selection update, rate lock and extension, and waiver request handling.

## Functional changes
New field addition with Elasticsearch support, LOS to TC integration for DSCR, guideline changes, program selection, rate lock expiry and extension (handled by the TC team; required params are passed in the request), waivers, new email notifications for rate lock, extension and program, new Landmark stages, termsheet and versioning, external document generation data mapping, Silverlake data mapping, tasklist configuration, condition and due diligence sync (TC team), Sizer to LOS (TC team), TF sync, and order tracking template changes.

## Code changes
New util in the common SDK to tell whether a loan is Bridge or DSCR; cc comments data config changes for DSCR; ccltvapprovedvalue logic update; the snapshot stores only the TC guideline instead of MMTC plus TC; utilities remove unwanted DSCR fields before pushing to Elasticsearch; execute rule is no longer called on every patch/put for DSCR (or replaced by a TC API call); property valuation trigger adjustments are skipped for DSCR.

## Out of scope
No change in the Orkes workflow. No change in borrower (except 2 new fields), entity or documents. The Experience page is not considered for DSCR. No write-up. Existing notification flow and templates stay. No change in conditions (a new TPR condition is added) or notes creation in LOS. No change in internal closing doc templates (DSCR uses external doc generation).

## Open questions
Who approves an interest rate waiver, who approves a guideline test waiver, and whether rush loans need a separate interest rate waiver process are all unanswered.
