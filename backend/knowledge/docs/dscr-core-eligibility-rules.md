---
doc: DSCR (30-year) eligibility rules, Core version v-09-26-Core
url: https://git.toorakcapital.io/Toorak-Capital/tc-rules-knowledge-base.git (src/main/resources/rules/v-09-26-Core/30year)
last_updated: 2026-12-09
---

## Minimum FICO
The minimum median FICO for a DSCR loan is 660 (rule "Min FICO one", global variable "Original Credit Score Median Compare 5"). The test fails with "Min FICO required is 660". Every borrower must have an eligible credit score, otherwise the test fails with "All borrowers must have an eligible credit score". For rural properties the minimum FICO is 720 ("Min FICO required for Rural Properties is 720"). Note: the leverage grid still has a "FICO 650-679" band, but the FICO test itself fails anything below 660.

## Minimum DSCR
The base minimum DSCR is 0.75x (minDscrTest fails below 0.75). Stricter minimums apply by case: Foreign National borrowers must have at least 1.00x; Short Term Rentals at least 1.00x; Multifamily 5-8 units at least 1.30x; rural properties at least 1.2. Loans with DSCR below 0.90x must have an entity borrower only (no individual borrowers).

## Loan size limits (minimum and maximum loan amount)
Minimum loan amount is 100,000 ("Loan amount less than 100000 is not eligible"). For Multifamily the minimum is 250,000. Short Term Rentals need at least 150,000. Maximum loan amount is 2,000,000 for a single-unit property and 2,500,000 when there is more than one unit. Portfolio loans larger than 1,500,000 must be pre-approved by Toorak.

## Maximum leverage (LTV and LTC)
Max as-is LTV and max LTC come from the leverage grid and depend on loan purpose and FICO band. Purchase: 75% for FICO 720+ and 680-719, 70% for FICO 650-679 and for Foreign National. Rate/Term Refinance: max LTV 75% (720+), 70% (680-719), 65% (650-679), 65% (Foreign National). Cash Out Refinance: max LTV 70% (720+), 65% (680-719), 60% (650-679), 60% (Foreign National). Max LTC applies only to Purchase (75% / 75% / 70% / 70% for the same bands) and is N/A for refinances. Rural properties have a maximum leverage of 65%. After pricing adjustments, a loan whose LTV exceeds the max fails the leverageTest.

## Cash-out limits
Max cash-out amount is 1,000,000 for loans with LTV below 65%, and 500,000 for loans with LTV of 65% or more.

## Borrower liquidity (PITIA reserves)
Minimum 3 months PITIA reserves for loan amounts up to 1,000,000. Minimum 6 months PITIA for loan amounts above 1,000,000. Minimum 6 months PITIA for loans with DSCR below 1. Minimum 12 months PITIA for 5+ unit properties.

## Short Term Rentals
Short Term Rentals need minimum DSCR 1.00x, a minimum loan amount of 150,000 and a maximum of 70% LTV/LTC. Foreign National guarantors are not permitted. 5-8 unit Multifamily and rural properties are ineligible for Short Term Rentals.

## Portfolio loans
Portfolio loans are limited to at most 20 properties per loan and at least 2. Multifamily (5-8 units) is ineligible. Maximum eligible rent per unit is 5,000. Minimum DSCR is 1.00x per property and 1.10x in aggregate. Loans larger than 1,500,000 must be pre-approved by Toorak.

## Location restrictions
Properties in Cook County, IL, Baltimore City, MD, and zip codes 19121 and 19132 (Philadelphia, PA) are ineligible. Properties in Punta Gorda, Cape Coral and Fort Myers, Florida are reviewed case by case. Condominiums in Florida may be considered case by case. Rural properties are ineligible for cross-collateralized loans.

## Current loan balance checks
Current loan balance cannot be zero and cannot be more than the loan amount.
