-- Mock slice of the toorak-data-warehouse (gold / reporting / bronze) for Tookie report development.
-- Column names follow the warehouse so report SQL ports with little change. Only columns the target
-- reports use are included (Daily Highlight, Purchased Loan Weekly, PST subset). Synthetic data only.
-- Load: see backend/db/seed_mock_warehouse.py (it runs this file first).

DROP SCHEMA IF EXISTS gold CASCADE;
DROP SCHEMA IF EXISTS reporting CASCADE;
DROP SCHEMA IF EXISTS bronze CASCADE;
CREATE SCHEMA gold;
CREATE SCHEMA reporting;
CREATE SCHEMA bronze;

-- ---------- calendar ----------
CREATE TABLE gold.date_index (
    date_index INT PRIMARY KEY,
    date_ DATE NOT NULL UNIQUE,
    day_ INT,
    month_ VARCHAR,
    week_number INT,
    weekday_name VARCHAR,
    year_ INT,
    week_checkpoints DATE,              -- Monday of the week
    eom_flag BOOLEAN,
    eoy_flag BOOLEAN,
    mm_yyyy_wk_dd_dd_format VARCHAR,
    us_holiday BOOLEAN
);
CREATE TABLE bronze.holiday_calendar (holiday_date DATE PRIMARY KEY, holiday_name VARCHAR);

-- ---------- loan master / attributes (one row per loan) ----------
CREATE TABLE gold.originator (
    partner_id VARCHAR PRIMARY KEY,
    originator VARCHAR NOT NULL
);

CREATE TABLE gold.purchased_loan_latest (
    toorak_loan_id VARCHAR PRIMARY KEY,
    originator_loan_number VARCHAR,
    loan_type VARCHAR,                  -- Bridge / DSCR
    loan_structure VARCHAR,
    loan_stage VARCHAR,
    loan_fund VARCHAR,
    disbursement_date DATE,
    original_loan_amount NUMERIC,
    original_maximum_loan_amount NUMERIC,
    current_principal_balance NUMERIC,
    updated_at TIMESTAMP
);

CREATE TABLE gold.snapshot_loan_latest (
    toorak_loan_id VARCHAR PRIMARY KEY,
    loan_type VARCHAR,
    loan_structure VARCHAR,
    loan_purpose VARCHAR,
    loan_stage VARCHAR,
    toorak_product VARCHAR,
    originator VARCHAR,
    partner_id VARCHAR,
    origination_date DATE,
    original_loan_amount NUMERIC,
    cut_off_date_loan_amount NUMERIC,
    original_maximum_loan_amount NUMERIC,
    cutoff_date_maximum_loan_amount NUMERIC,
    original_as_is_ltv NUMERIC,
    original_as_repaired_ltv NUMERIC,
    original_interest_rate NUMERIC,
    current_interest_rate NUMERIC,
    toorak_yield NUMERIC,
    toorakinterests_toorak_yield NUMERIC,
    pricing NUMERIC,
    updated_at TIMESTAMP
);

CREATE TABLE reporting.property_level_detail (
    toorak_loan_id VARCHAR,
    loan_stage VARCHAR,
    property_address VARCHAR,
    city VARCHAR,
    state VARCHAR,
    zip_code VARCHAR,
    property_type VARCHAR,
    aggregate_property_type VARCHAR,    -- '1-4 Units' / 'Multiple Units'
    purchase_price NUMERIC,
    original_as_is_appraisal_value NUMERIC,
    original_as_repaired_appraised_value NUMERIC,
    recent_property_valuation_date DATE,
    cost_basis NUMERIC,
    expansion_scope VARCHAR,
    category VARCHAR,
    us_category VARCHAR,
    updated_at TIMESTAMP
);
CREATE INDEX ON reporting.property_level_detail (toorak_loan_id);

CREATE TABLE gold.guideline_loan_test (
    toorak_loan_id VARCHAR PRIMARY KEY,
    loan_stage VARCHAR,
    riskscores_risk_bucket VARCHAR,
    loaneconomics_monthly_qualifying_payment NUMERIC,
    loaneconomics_months_of_qualifying_payment_in_reserves NUMERIC,
    multifamilymixeduse_actual_debt_yield NUMERIC,
    updated_at TIMESTAMP
);

-- Personal data (names, credit score). Kept out of the read-only user's grants where sensitive.
CREATE TABLE gold.borrower_info_result (
    toorak_loan_id VARCHAR PRIMARY KEY,
    loan_stage VARCHAR,
    partner_id VARCHAR,
    original_credit_score_median INT,
    experience INT
);
CREATE TABLE reporting.loan_level_bg (
    toorak_loan_id VARCHAR PRIMARY KEY,
    first_name VARCHAR,
    last_name VARCHAR,
    borrower_entity_name VARCHAR,
    guarantor_name VARCHAR,
    borrower_experience INT,
    guarantor_experience INT
);

CREATE TABLE gold.settlement_statement (
    toorak_loan_id VARCHAR PRIMARY KEY,
    maximum_principal_balance NUMERIC,
    dry_credit_reserve_holdback NUMERIC
);

-- ---------- weekly history (snapshot per loan per data_date) ----------
CREATE TABLE gold.purchased_loan (
    toorak_loan_id VARCHAR NOT NULL,
    originator_loan_number VARCHAR,
    servicer VARCHAR,
    servicer_loan_number VARCHAR,
    unpaid_principal_balance NUMERIC,
    data_date DATE NOT NULL,
    PRIMARY KEY (toorak_loan_id, data_date)
);
CREATE INDEX ON gold.purchased_loan (data_date);

CREATE TABLE gold.purchased_loan_status (
    toorak_loan_id VARCHAR NOT NULL,
    loan_status VARCHAR,                -- Active / Foreclosure / REO / Paid Off / Sold
    original_loan_status VARCHAR,
    is_end_status BOOLEAN,
    pending_remittence_flag BOOLEAN,
    liquidation_date DATE,
    data_date DATE NOT NULL,
    updated_at TIMESTAMP,
    PRIMARY KEY (toorak_loan_id, data_date)
);

CREATE TABLE gold.delinquency_status (
    toorak_loan_id VARCHAR NOT NULL,
    servicer_loan_number VARCHAR,
    next_payment_date DATE,
    as_of_date DATE,
    source_servicer VARCHAR,
    days_delinquent INT,
    delinquency_status VARCHAR,
    delinquency_status_mba VARCHAR,
    delinquency_status_ots VARCHAR,
    data_date DATE NOT NULL,
    updated_at TIMESTAMP,
    PRIMARY KEY (toorak_loan_id, data_date)
);

CREATE TABLE gold.loan_summary (
    toorak_loan_id VARCHAR NOT NULL,
    unpaid_principal_balance NUMERIC,
    upb_actual_ending NUMERIC,
    running_draw_amount NUMERIC,
    running_payoff_amount NUMERIC,
    running_loss_amount NUMERIC,
    data_date DATE NOT NULL,
    PRIMARY KEY (toorak_loan_id, data_date)
);

CREATE TABLE gold.payoff (
    toorak_loan_id VARCHAR NOT NULL,
    payoff_id VARCHAR NOT NULL,
    principal_collected NUMERIC,
    total_principal_collected NUMERIC,
    interest_collected NUMERIC,
    gross_cash_to_toorak NUMERIC,
    net_cash_to_toorak NUMERIC,
    loss NUMERIC,
    toorak_payoff_received_date DATE,
    borrower_paid_off_date DATE,
    loan_payoff_date DATE,
    current_status VARCHAR,
    data_date DATE,
    updated_at TIMESTAMP,
    PRIMARY KEY (toorak_loan_id, payoff_id)
);

-- ---------- "latest" views, as in the warehouse ----------
CREATE VIEW gold.purchased_loan_status_latest AS
SELECT * FROM (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY toorak_loan_id ORDER BY data_date DESC, updated_at DESC) AS row_num
    FROM gold.purchased_loan_status s
) t WHERE row_num = 1;

CREATE VIEW gold.delinquency_status_latest AS
SELECT * FROM (
    SELECT d.*, ROW_NUMBER() OVER (PARTITION BY toorak_loan_id ORDER BY data_date DESC, updated_at DESC) AS row_num
    FROM gold.delinquency_status d
) t WHERE row_num = 1;
