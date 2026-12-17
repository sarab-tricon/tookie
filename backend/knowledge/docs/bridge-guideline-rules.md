---
doc: Bridge guideline rules, version v-05-26
url: https://git.toorakcapital.io/Toorak-Capital/tc-rules-knowledge-base.git (src/main/resources/rules/v-05-26/bridge)
last_updated: 2026-12-08
---

## Bridge minimum FICO
Bridge minimum median FICO is 650 for 1-4 family Rehab loans and 620 for other Bridge loans (rental and ground-up). A median FICO below the minimum fails the minMedianFico guideline test. The test is skipped when an organization-specific guideline eligibility applies.

## Bridge foreign national borrowers
A foreign national borrower is flagged on the Bridge foreign national guideline test. Foreign nationals also get a pricing discount reduction (a foreignNational discount, for example -0.05) in the discounts section of the guideline evaluation response.

## Bridge maximum leverage: Rehab 1-4 family, stabilized
Max LTV and LTC for Rehab loans on 1-4 family properties when the property is stabilized. Purchase with no cash out: max as-is LTV 75%, max LTC 80%. Refinance with no cash out: max as-is LTV 70%. Refinance with cash out: max as-is LTV 60%.

## Bridge maximum leverage: Rehab 1-4 family, experienced customer
Experienced customer, light rehab. Purchase: max as-is LTV 85%, max LTC 85%, max as-repaired (ARV) LTV 70%. Refinance no cash out: as-is 70%, ARV 65%. Refinance cash out: as-is 60%, ARV 55%. Experienced customer, heavy rehab. Purchase: as-is LTV 75%, LTC 75%, ARV 65%. Refinance no cash out: as-is 60%, ARV 60%. Refinance cash out: as-is 50%, ARV 50%.

## Bridge maximum leverage: Rehab 1-4 family, new customer
New customer, light rehab. Purchase: max as-is LTV 80%, LTC 80%, ARV LTV 65%. Refinance no cash out: as-is 65%, ARV 60%. Refinance cash out: as-is 55%, ARV 50%. New customer, heavy rehab. Purchase: as-is LTV 60%, LTC 60%, ARV 50%. Refinance (with or without cash out) by a new customer with heavy rehab is Not Permitted.

## Bridge maximum leverage: SFR and rental (2+1)
Rental (2+1) SFR: purchase max as-is LTV 75% and max LTC 75%; refinance no cash out max as-is LTV 70%; refinance cash out max as-is LTV 65%. SFR with FICO 700+, purchase with no cash out: max as-is LTV 75%.

## Bridge maximum leverage: Multifamily and Mixed Use Rehab
Stabilized: purchase max as-is LTV 70% and LTC 70%; refinance no cash out 65%; refinance cash out 55%. Experienced customer light rehab: purchase as-is 75%, LTC 75%, ARV 70%; refinance no cash out as-is 65%, ARV 60%; refinance cash out as-is 60%, ARV 55%. Experienced customer heavy rehab: purchase as-is 65%, LTC 65%, ARV 60%; heavy rehab refinance is Not Permitted. New customer light rehab: purchase as-is 70%, LTC 70%, ARV 65%; refinance Not Permitted. New customer heavy rehab is Not Permitted for any purpose.

## Bridge loan term limits
Minimum total term is 24 months for rental or 2+1 loans, 12 months for 1-4 family Rehab, 18 months for Multifamily Rehab, and 12 months for ground-up construction. For loans that are not Rental, the maximum original term is 24 months. The extension test fails if the extension months exceed the extension option on the loan.

## Bridge loan size limits
Ground-up minimum loan amount is 100,000 (original maximum loan amount). Ground-up maximum loan amount is 1,500,000 (cut-off date maximum loan amount). Multifamily Rehab maximum loan amount is 5,000,000. For 1-4 family Rehab the rules reference both a 3,000,000 and a 1,500,000 threshold, so confirm the current limit with the business.

## Bridge rehab budget limit
For Rehab loans (not Rental and not Ground-Up), the total budget amount cannot be more than 150% of the as-is value or purchase price (the lower of as-is value and purchase price on a purchase). This is the heavyRehabBudget150OfAsIsPurchasePrice test.

## Bridge origination and broker fees limit
Origination points plus broker fees may not exceed 5% (the originationAndBrokerFees5Percent test). It is checked when the cut-off date maximum loan amount is 100,000 or more.

## Bridge interest reserve months
Purchase loans need 0 months of interest reserve if the borrower has 10 or more years of experience or financed LTC is 75% or less; otherwise 3 months. Refinance loans need 6 months if the borrower has at least 3 years of experience and either 10 or more years of experience or financed as-is LTV is 65% or less; otherwise 12 months.

## Bridge minimum value per unit in high-risk markets
In certain MSAs a minimum value per unit applies. As-is value per unit minimum is 50,000 in Los Angeles, Miami-Fort Lauderdale, Memphis, New Orleans, San Francisco, St. Louis and Oakland; 75,000 in Atlanta, Cleveland, New Haven, Philadelphia and New Jersey; and 100,000 in Baltimore, Chicago, Detroit and Flint. The ARV per unit minimum is 75,000 for the 50,000 group, 100,000 for the 75,000 group, and 125,000 for Baltimore, Chicago, Detroit and Flint (Atlanta, Cleveland, New Haven, Philadelphia and New Jersey are 100,000).
