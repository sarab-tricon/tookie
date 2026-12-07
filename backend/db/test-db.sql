-- Tookie test database: core tables from the purchased-loans schema + made-up data.
-- Test use only. Run as a superuser on an empty database:  psql -d tookie_test -f db/test-db.sql
-- Index definitions are left out (trigram/GIN indexes are not needed for a demo).
-- Table definitions are copied from the hand-derived schema file, which is unverified.

DROP TABLE IF EXISTS public.loan_user, public.loan_property, public.loan CASCADE;

CREATE TABLE public.loan (
    loan_id SERIAL PRIMARY KEY,
    primary_loan_id VARCHAR NOT NULL,
    toorak_loan_id VARCHAR NOT NULL,
    document_tag_status VARCHAR,
    document_split_status VARCHAR,
    document_review_status VARCHAR,
    document_review_date TIMESTAMP,
    loan_type VARCHAR,
    loan_status VARCHAR,
    updated_by VARCHAR,
    updated_by_name VARCHAR,
    purchased_date TIMESTAMP,
    current_upb NUMERIC,
    loan_details JSONB,
    originator_name VARCHAR,
    originator_party_id VARCHAR,
    seller_name VARCHAR,
    loan_structure VARCHAR,
    loan_purpose VARCHAR,
    toorak_product VARCHAR,
    funding_channel VARCHAR,
    servicer VARCHAR,
    servicer_loan_number VARCHAR,
    delinquency_status VARCHAR,
    boarded_at_servicer VARCHAR,
    source VARCHAR,                       -- 'TC' or 'DW'
    box_search_status VARCHAR,
    document_import_status VARCHAR,
    on_demand_tagging_status VARCHAR DEFAULT 'ReadyToTag',
    tag_workflow_execution_ids VARCHAR[],
    document_tag_date TIMESTAMP,
    document_split_date TIMESTAMP,
    investor_account_ids VARCHAR[] NOT NULL DEFAULT '{}',
    investor_sort_name VARCHAR,
    created_on TIMESTAMP,
    updated_on TIMESTAMP,
    deleted_on TIMESTAMP                  -- soft delete: NULL = active
);
CREATE UNIQUE INDEX loan_toorak_loan_id_active_uidx ON public.loan (toorak_loan_id) WHERE deleted_on IS NULL;

CREATE TABLE public.loan_property (
    loan_property_id SERIAL PRIMARY KEY,
    loan_id INT NOT NULL REFERENCES public.loan(loan_id),
    property_address VARCHAR,
    property_address_display VARCHAR,
    city VARCHAR,
    state VARCHAR,
    postal_code VARCHAR,
    property_type VARCHAR,
    property_details JSONB,
    loan_property_order INT,
    created_on TIMESTAMP,
    updated_on TIMESTAMP,
    deleted_on TIMESTAMP
);
CREATE INDEX loan_id ON public.loan_property (loan_id);

CREATE TABLE public.loan_user (
    loan_user_id SERIAL PRIMARY KEY,
    loan_id INT NOT NULL REFERENCES public.loan(loan_id),
    party_id VARCHAR,
    name VARCHAR,
    first_name VARCHAR,
    last_name VARCHAR,
    entity_name VARCHAR,
    loan_user_type VARCHAR,               -- PB, CB, SB (borrowers), CG (guarantor)
    is_primary BOOLEAN,                   -- true when loan_user_type = 'PB'
    borrowing_type VARCHAR,
    billing_address VARCHAR,
    billing_contact VARCHAR,
    billing_email VARCHAR,
    foreign_national_flag BOOLEAN,
    foreign_national_string VARCHAR,
    original_credit_score_median NUMERIC,
    original_credit_report_date VARCHAR,
    experience NUMERIC,
    created_on TIMESTAMP,
    updated_on TIMESTAMP,
    deleted_on TIMESTAMP,
    CONSTRAINT loan_user_loan_id_type_party_unique UNIQUE (loan_id, loan_user_type, party_id)
);
CREATE INDEX loan_user_type_index ON public.loan_user (loan_user_type);
CREATE INDEX loan_id_user_index ON public.loan_user (loan_id);

-- ---------------------------------------------------------------- made-up data
-- 10 loans. L-1010 is soft-deleted and must never appear in answers.
INSERT INTO public.loan
  (primary_loan_id, toorak_loan_id, loan_type, loan_status, purchased_date, current_upb,
   originator_name, servicer, servicer_loan_number, delinquency_status, source, created_on, updated_on, deleted_on)
VALUES
 ('P-1001','L-1001','DSCR','Funded','2026-03-14',725000,'Originator One','Servicer A','SA-55001','Current','TC','2026-03-01','2026-03-14',NULL),
 ('P-1002','L-1002','DSCR','Funded','2025-06-20',310000,'Originator One','Servicer A','SA-55002','30 days','TC','2025-06-01','2025-06-20',NULL),
 ('P-1003','L-1003','Bridge','Funded','2025-08-11',280000,'Originator Two','Servicer B','SB-77003','Current','DW','2025-08-01','2025-08-11',NULL),
 ('P-1004','L-1004','DSCR','Funded','2026-09-02',610500,'Originator Two','Servicer B','SB-77004','Current','TC','2026-08-20','2026-09-02',NULL),
 ('P-1005','L-1005','Bridge','Funded','2025-02-05',150000,'Originator One','Servicer B','SB-77005','60 days','DW','2025-01-20','2025-02-05',NULL),
 ('P-1006','L-1006','DSCR','Pending','2025-10-09',420000,'Originator Three','Servicer C','SC-31006','Current','TC','2025-09-25','2025-10-09',NULL),
 ('P-1007','L-1007','Bridge','Funded','2025-04-17',188000,'Originator Three','Servicer A','SA-55007','60 days','TC','2025-04-01','2025-04-17',NULL),
 ('P-1008','L-1008','DSCR','Funded','2025-12-01',395000,'Originator One','Servicer C','SC-31008','Current','DW','2025-11-20','2025-12-01',NULL),
 ('P-1009','L-1009','DSCR','Pending','2026-11-18',530000,'Originator Two','Servicer A','SA-55009','Current','TC','2026-11-05','2026-11-18',NULL),
 ('P-1010','L-1010','Bridge','Funded','2025-05-05',99000,'Originator One','Servicer A','SA-55010','Current','TC','2025-05-01','2025-05-05','2025-12-01');

INSERT INTO public.loan_property (loan_id, property_address, city, state, postal_code, property_type, loan_property_order)
SELECT loan_id, v.addr, v.city, v.state, v.zip, v.ptype, 1
FROM public.loan l
JOIN (VALUES
  ('L-1001','12 Oak St','Denver','CO','80202','SFR'),
  ('L-1002','48 Pine Ave','Phoenix','AZ','85001','2-4 Unit'),
  ('L-1003','7 River Rd','Austin','TX','73301','SFR'),
  ('L-1004','90 Lake Dr','Tampa','FL','33602','Condo'),
  ('L-1005','5 Elm Ct','Atlanta','GA','30301','SFR'),
  ('L-1006','301 Main St','Dallas','TX','75201','2-4 Unit'),
  ('L-1007','66 Hill Ln','Columbus','OH','43004','SFR'),
  ('L-1008','2 Bay Blvd','Miami','FL','33101','Condo'),
  ('L-1009','150 Park Ave','Seattle','WA','98101','Multifamily'),
  ('L-1010','9 Cedar Way','Reno','NV','89501','SFR')
) AS v(id, addr, city, state, zip, ptype) ON v.id = l.toorak_loan_id;

-- Borrowers: PB = primary, CB = co-borrower, CG = guarantor. Contact fields are fake and blocked for the tool.
INSERT INTO public.loan_user
  (loan_id, party_id, name, first_name, last_name, loan_user_type, is_primary, billing_email, billing_contact, original_credit_score_median)
SELECT l.loan_id, v.party, v.name, v.fn, v.ln, v.t, (v.t = 'PB'), v.email, '555-0100', v.score
FROM public.loan l
JOIN (VALUES
  ('L-1001','B001','Jordan Example','Jordan','Example','PB','jordan@example.test',731),
  ('L-1001','B002','Casey Sample','Casey','Sample','CG','casey@example.test',705),
  ('L-1002','B003','Riley Demo','Riley','Demo','PB','riley@example.test',688),
  ('L-1003','B004','Morgan Test','Morgan','Test','PB','morgan@example.test',742),
  ('L-1003','B005','Avery Placeholder','Avery','Placeholder','CB','avery@example.test',715),
  ('L-1004','B006','Taylor Mock','Taylor','Mock','PB','taylor@example.test',760),
  ('L-1005','B007','Quinn Fake','Quinn','Fake','PB','quinn@example.test',660),
  ('L-1006','B008','Jamie Sandbox','Jamie','Sandbox','PB','jamie@example.test',699),
  ('L-1007','B009','Drew Dummy','Drew','Dummy','PB','drew@example.test',672),
  ('L-1008','B010','Parker Demo','Parker','Demo','PB','parker@example.test',725),
  ('L-1009','B011','Sam Example','Sam','Example','PB','sam@example.test',748),
  ('L-1010','B012','Alex Retired','Alex','Retired','PB','alex@example.test',700)
) AS v(id, party, name, fn, ln, t, email, score) ON v.id = l.toorak_loan_id;

-- ---------------------------------------------------------------- read-only user
-- Column-level grants: blocked columns are refused by the database itself, not just by the tool.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tookie_ro') THEN
    CREATE ROLE tookie_ro LOGIN PASSWORD 'change-me-locally';
  END IF;
END $$;

ALTER ROLE tookie_ro SET default_transaction_read_only = on;
ALTER ROLE tookie_ro SET statement_timeout = '5s';

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM tookie_ro;
GRANT USAGE ON SCHEMA public TO tookie_ro;

GRANT SELECT (loan_id, primary_loan_id, toorak_loan_id, loan_type, loan_status, purchased_date, current_upb,
              originator_name, seller_name, loan_structure, loan_purpose, toorak_product, funding_channel,
              servicer, servicer_loan_number, delinquency_status, boarded_at_servicer, source,
              created_on, updated_on, deleted_on)
  ON public.loan TO tookie_ro;

GRANT SELECT (loan_property_id, loan_id, property_address, property_address_display, city, state,
              postal_code, property_type, loan_property_order, created_on, updated_on, deleted_on)
  ON public.loan_property TO tookie_ro;

GRANT SELECT (loan_user_id, loan_id, party_id, name, first_name, last_name, entity_name, loan_user_type,
              is_primary, borrowing_type, created_on, updated_on, deleted_on)
  ON public.loan_user TO tookie_ro;