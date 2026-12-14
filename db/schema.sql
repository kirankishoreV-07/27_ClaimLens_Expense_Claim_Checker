-- ClaimLens schema (PostgreSQL 17). Lean by design: every table and column below is read by a
-- query in src/claimlens. Index choices live in db/indexes.sql and are justified with query plans
-- in docs/query_plans.md.

CREATE TABLE IF NOT EXISTS employees (
    employee_id text PRIMARY KEY CHECK (employee_id ~ '^EMP-[0-9]+$'),
    name        text NOT NULL,
    grade       text NOT NULL CHECK (grade IN ('E1', 'E2', 'E3', 'M1', 'M2')),
    home_city   text NOT NULL
);

-- The policy itself is data: every decision references (policy_version, rule_id), so a decision
-- can always be traced to the exact rule text in force when it was made.
CREATE TABLE IF NOT EXISTS policy_rules (
    policy_version text NOT NULL,
    rule_id        text NOT NULL CHECK (rule_id ~ '^R[0-9]+\.[0-9]+$'),
    check_order    int  NOT NULL CHECK (check_order > 0),
    title          text NOT NULL,
    body           text NOT NULL,
    on_fail        text NOT NULL CHECK (on_fail IN ('reject', 'needs_more_info')),
    next_action    text NOT NULL,
    -- full-text search vector for rule retrieval (RAG step / /policy/search)
    search         tsvector GENERATED ALWAYS AS (
                       to_tsvector('english', rule_id || ' ' || title || ' ' || body)) STORED,
    PRIMARY KEY (policy_version, rule_id),
    UNIQUE (policy_version, check_order)
);

-- One row per submitted claim (claim form + the document as received + the raw extraction).
CREATE TABLE IF NOT EXISTS claims (
    claim_id           text PRIMARY KEY,
    employee_id        text NOT NULL REFERENCES employees,
    trip_purpose       text NOT NULL,
    trip_start         date NOT NULL,
    trip_end           date NOT NULL,
    submitted_on       date NOT NULL,
    category_declared  text CHECK (category_declared IN ('meal', 'cab', 'hotel', 'train')),
    amount_claimed     numeric(12, 2) NOT NULL CHECK (amount_claimed > 0),
    prior_approval_ref text,
    bill_file          text NOT NULL,
    bill_text          text,                 -- text layer of the bill (PDFs are converted)
    extraction         jsonb,                -- extracted fields + evidence quotes + verification flags
    status             text NOT NULL DEFAULT 'received'
                           CHECK (status IN ('received', 'decided', 'in_review')),
    created_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (trip_end >= trip_start),
    CHECK (submitted_on >= trip_start)
);

-- Every bill ever claimed: ~50k imported history rows + live bills. Range-partitioned by month on
-- expense_date (see docs/data_model.md for the 50M-row rationale). Duplicate bills are blocked by a
-- UNIQUE index (db/indexes.sql) on (vendor_norm, bill_no, expense_date, amount); the partition key
-- is part of that key, which PostgreSQL requires for unique indexes on partitioned tables.
CREATE TABLE IF NOT EXISTS bills (
    bill_id      bigint GENERATED ALWAYS AS IDENTITY,
    claim_id     text REFERENCES claims ON DELETE CASCADE,  -- NULL for imported history
    employee_id  text NOT NULL REFERENCES employees,
    expense_date date NOT NULL,
    vendor       text NOT NULL,
    vendor_norm  text NOT NULL CHECK (vendor_norm ~ '^[a-z0-9]+$'),
    bill_no      text NOT NULL CHECK (length(bill_no) BETWEEN 1 AND 40),
    amount       numeric(12, 2) NOT NULL CHECK (amount > 0),
    category     text NOT NULL CHECK (category IN ('meal', 'cab', 'hotel', 'train')),
    status       text NOT NULL CHECK (status IN ('reimbursed', 'approved', 'pending', 'rejected')),
    source       text NOT NULL CHECK (source IN ('history', 'live')),
    extraction   jsonb NOT NULL DEFAULT '{}'::jsonb,       -- e.g. {"gstin": "..."} as read from the bill
    PRIMARY KEY (bill_id, expense_date),
    CHECK ((source = 'history') = (claim_id IS NULL))
) PARTITION BY RANGE (expense_date);

-- Monthly partitions Jan 2025 .. Dec 2027, plus a DEFAULT partition so an out-of-range date is
-- stored (and visible) instead of failing the insert.
DO $$
DECLARE m date := date '2025-01-01';
BEGIN
    WHILE m < date '2028-01-01' LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS %I PARTITION OF bills FOR VALUES FROM (%L) TO (%L)',
            'bills_' || to_char(m, 'YYYY_MM'), m, (m + interval '1 month')::date);
        m := (m + interval '1 month')::date;
    END LOOP;
END $$;
CREATE TABLE IF NOT EXISTS bills_default PARTITION OF bills DEFAULT;

CREATE TABLE IF NOT EXISTS decisions (
    decision_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_id       text NOT NULL REFERENCES claims ON DELETE CASCADE,
    decision       text NOT NULL CHECK (decision IN ('approve', 'reject', 'needs_more_info')),
    rule_id        text NOT NULL,
    policy_version text NOT NULL,
    reason         text NOT NULL CHECK (length(reason) BETWEEN 5 AND 400),
    next_action    text NOT NULL,
    route          text NOT NULL CHECK (route IN ('auto', 'human_review')),
    review_reasons text[] NOT NULL DEFAULT '{}',
    decided_by     text NOT NULL CHECK (decided_by IN ('engine', 'reviewer')),
    engine_version text NOT NULL,
    model          text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (policy_version, rule_id) REFERENCES policy_rules (policy_version, rule_id),
    CHECK (route = 'auto' OR cardinality(review_reasons) > 0)
);

-- Append-only audit trail. Written in the SAME transaction as the decision it describes.
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_id    text NOT NULL REFERENCES claims ON DELETE CASCADE,
    decision_id bigint REFERENCES decisions ON DELETE CASCADE,
    event       text NOT NULL CHECK (event IN ('received', 'decided', 'reviewed')),
    actor       text NOT NULL,
    detail      jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
