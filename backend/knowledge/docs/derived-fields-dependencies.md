---
doc: Derived Fields Formulas and their Dependencies on the other formulas
url: https://toorakcapital.atlassian.net/wiki/spaces/MP/pages/4250828801
last_updated: 2026-09-09
---

## Borrower to Loan roll-ups
Borrower values are aggregated onto the loan. experienceYears (computeBorrowerExperienceYears) is listed across borrowers and summed into loanTotalExperienceYears. ficoScore (computeBorrowerFicoScore) is averaged across borrowers into loanAvgFico. experienceCategory is looked up against the qualification list to give loanBorrowerQualification. borrowerTotalLiquidity is summed across every borrower on the loan into loanTotalBorrowerLiquidity. mmtcCategory is a known gap: it is meant to roll up as the worst category into loanMmtcCategory but is never populated today.

## Loan to Property and Borrower to Property
The only loan-to-property edge is actualAsCompleteLtv (computeActualAsCompleteLtv), which uses the loan's raw totalLoanAmount and downPaymentReserve columns. There is no direct edge between borrower and property; they connect only through the loan they share.

## Associated loans and liquidity shortage
associatedLoansTotalLoanAmountSum is the sum of totalLoanAmount across every associated loan. associatedLoansCashRequirementSum is the sum of totalCashRequirement across every associated loan. totalLiquidityRequiredAcrossAssociatedLoans combines that sum with this loan's own totalCashRequirement, gated by isFunded. liquidityShortage (computeLiquidityShortage) compares loanTotalBorrowerLiquidity with totalLiquidityRequiredAcrossAssociatedLoans. It is a signed result: negative means shortage, positive means surplus, and it is not clamped to zero.

## Borrower formulas (batches 1 and 2)
Batch 1 uses only raw columns: experienceYears (priorExperience, historicalProperties, experienceId, depositionDate, verificationStatus, asOfDate), ficoScore and medianFicoScore (equifax, transunion and experian credit scores), borrowerLiquidity (otherAssets, assetType, finalValue, status, isActive), propertiesCompletedEver, groundUpWithin3Yrs, groundUpEver, avgPurchasePrice, avgSalePrice, avgFlipTime. Batch 2 depends on batch 1: experienceCategory uses experienceYears and the qualificationList; borrowerTotalLiquidity uses borrowerLiquidity and otherAssets.

## Property formulas
actualAsCompleteValue (batch 1) is chosen from valuationType using cmaAsCompleteValue, toorvalCmaAsCompleteValue or appraisalAsCompleteValue. actualAsCompleteLtv (batch 2) uses totalLoanAmount, downPaymentReserve and actualAsCompleteValue.

## Loan formulas: costs and loan amount (batches 1 to 3)
Batch 1 (raw columns): otherPurchaseCosts (assignmentFee, closingCostFundedByLoan, cashOutFundedByLoan, loanPurpose), constCostHeldByLender, interestReserveAccount, borrowerFundedRehab, totalFees (sum of loan_fee rows). Batch 2: totalPurchasePrice (propertyPurchasePrice, otherPurchaseCosts, assignmentFee, sellerCredit, loanPurpose) and totalLoanAmount (loanPurpose, loanToPropertyPurchasePercent, sellerCredit, interestReserve, closingCostFundedByLoan, assignmentFee, otherPurchaseCosts, propertyPurchasePrice, constCostFundedByLenderValue, downPaymentReserve), which feeds nearly everything downstream. Batch 3: totalCost (totalPurchasePrice and constructionCosts), ltpPurchaseValue, initialLoanAmount (totalLoanAmount and constCostHeldByLender), netFundedLoanAmount (totalLoanAmount and totalFees), estimatedMonthlyPayment (totalLoanAmount and interestRate), minEstimatedMonthlyPayment, loanCashInterestReserve, loanFee (totalLoanAmount and loanFeePercent), minAsCompleteValue (totalLoanAmount, downPaymentReserve, maxAsCompleteLtv), requestedAsCompleteValue (totalLoanAmount, requestedLtv), actualRequestedLtvPercent (totalLoanAmount, downPaymentReserve, asCompleteValue).

## Loan formulas: LTC, LTV and down payment (batches 4 and 5)
Batch 4: totalCostPercentage (LTC) uses constCostFundedByLender, totalLoanAmount, downPaymentReserve, totalCost and loanToPropertyPurchasePercent. totalLoanTotalCostPercentage uses totalLoanAmount, downPaymentReserve and totalCost. downPaymentAmount uses sellerCredit, loanToPropertyPurchasePercent, otherPurchaseCosts, totalPurchasePrice, totalLoanAmount, totalCost and more. requestedLtvFromAsCompleteValue and actualRequestedLtvValue follow from batch 3. Batch 5: ltcCostValue (propertyPurchasePrice and totalCostPercentage), totalLoanTotalCostPercentSelector (picks between the two cost percentages by loanPurpose and loanStructure), loanCashDownPaymentReserve.

## Total cash requirement
totalCashRequirement (batch 6, the roll-up) combines loanCashInterestReserve, interestReserveAccount, lenderFundedRehab (a gap: mmtcCategory is always null today), borrowerFundedRehab, loanFee, processingFee, loanCashDownPaymentReserve, closingCost and otherPurchaseCosts. It feeds associatedLoansCashRequirementSum and totalLiquidityRequiredAcrossAssociatedLoans.

## Calculation order (batches)
Batch 1 needs only raw database columns. Each later batch needs only outputs of earlier batches. Loan order: batch 1 raw, 2 totalPurchasePrice and totalLoanAmount, 3 totalCost and amounts, 4 percentages and down payment, 5 LTC value and cash down payment reserve, 6 totalCashRequirement, 7 borrower roll-ups, 8 associated-loan sums, 9 liquidity comparison and liquidityShortage.
