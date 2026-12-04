-- A1 review draft for the existing Supabase PostgreSQL database.
BEGIN;

CREATE SCHEMA billing;
REVOKE ALL ON SCHEMA billing FROM PUBLIC, anon, authenticated, service_role;

CREATE TABLE billing.customers (
    customer_id text PRIMARY KEY,
    customer_type text NOT NULL CHECK (customer_type IN ('INDIVIDUAL', 'BUSINESS')),
    legal_name text NOT NULL,
    kyc_status text NOT NULL DEFAULT 'PENDING_KYC'
        CHECK (kyc_status IN ('PENDING_KYC', 'VERIFIED', 'SUSPENDED'))
);

CREATE TABLE billing.contacts (
    contact_id text PRIMARY KEY,
    customer_id text NOT NULL REFERENCES billing.customers,
    full_name text NOT NULL,
    relationship text NOT NULL,
    email text,
    phone text,
    verified_at timestamptz,
    is_primary boolean NOT NULL DEFAULT false,
    CHECK (email IS NOT NULL OR phone IS NOT NULL),
    CHECK (NOT is_primary OR verified_at IS NOT NULL)
);
CREATE INDEX contacts_customer_idx ON billing.contacts (customer_id);
CREATE UNIQUE INDEX contacts_one_primary_idx ON billing.contacts (customer_id) WHERE is_primary;

CREATE TABLE billing.accounts (
    account_id text PRIMARY KEY,
    customer_id text NOT NULL REFERENCES billing.customers,
    request_reference text NOT NULL UNIQUE,
    account_type text NOT NULL CHECK (account_type IN ('PREPAID', 'POSTPAID', 'BROADBAND')),
    status text NOT NULL DEFAULT 'PENDING_KYC'
        CHECK (status IN ('PENDING_KYC', 'PENDING_REVIEW', 'ACTIVE', 'SUSPENDED', 'CLOSED')),
    billing_address text NOT NULL,
    currency text NOT NULL DEFAULT 'INR' CHECK (currency = 'INR'),
    billing_cycle_day smallint,
    UNIQUE (account_id, account_type),
    CHECK (
        (account_type = 'PREPAID' AND billing_cycle_day IS NULL) OR
        (account_type <> 'PREPAID' AND billing_cycle_day IS NOT NULL AND billing_cycle_day BETWEEN 1 AND 31)
    )
);
CREATE INDEX accounts_customer_idx ON billing.accounts (customer_id);

-- Supabase Auth owns credentials. This table maps verified subjects to billing principals.
CREATE TABLE billing.identities (
    auth_user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('customer', 'support_agent', 'supervisor', 'finance_approver', 'admin')),
    customer_id text REFERENCES billing.customers,
    employee_reference text UNIQUE,
    active boolean NOT NULL DEFAULT true,
    UNIQUE (auth_user_id, role),
    CHECK (
        (role = 'customer' AND customer_id IS NOT NULL AND employee_reference IS NULL) OR
        (role <> 'customer' AND customer_id IS NULL AND employee_reference IS NOT NULL)
    )
);
CREATE INDEX identities_customer_idx ON billing.identities (customer_id) WHERE customer_id IS NOT NULL;

CREATE TABLE billing.employee_account_access (
    auth_user_id uuid NOT NULL,
    employee_role text NOT NULL CHECK (employee_role IN ('support_agent', 'supervisor', 'finance_approver', 'admin')),
    account_id text NOT NULL REFERENCES billing.accounts,
    granted_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz,
    revoked_at timestamptz,
    PRIMARY KEY (auth_user_id, account_id),
    FOREIGN KEY (auth_user_id, employee_role)
        REFERENCES billing.identities (auth_user_id, role) ON DELETE CASCADE,
    CHECK (expires_at IS NULL OR expires_at > granted_at),
    CHECK (revoked_at IS NULL OR revoked_at >= granted_at)
);
CREATE INDEX employee_access_account_idx ON billing.employee_account_access (account_id);

CREATE TABLE billing.plans (
    plan_code text PRIMARY KEY,
    plan_type text NOT NULL CHECK (
        plan_type IN ('PREPAID', 'POSTPAID', 'BROADBAND', 'BOOSTER', 'ROAMING')
    ),
    price_inr numeric(12,2) NOT NULL CHECK (price_inr >= 0),
    benefits text NOT NULL,
    UNIQUE (plan_code, plan_type)
);

CREATE TABLE billing.services (
    service_id text PRIMARY KEY,
    account_id text NOT NULL,
    account_type text NOT NULL,
    plan_code text NOT NULL,
    status text NOT NULL CHECK (status IN ('PENDING_ACTIVATION', 'ACTIVE', 'SUSPENDED', 'CLOSED')),
    FOREIGN KEY (account_id, account_type) REFERENCES billing.accounts (account_id, account_type),
    FOREIGN KEY (plan_code, account_type) REFERENCES billing.plans (plan_code, plan_type),
    UNIQUE (service_id, account_id)
);
CREATE INDEX services_account_idx ON billing.services (account_id, account_type);
CREATE INDEX services_plan_idx ON billing.services (plan_code, account_type);

CREATE TABLE billing.invoices (
    invoice_id text PRIMARY KEY,
    account_id text NOT NULL,
    account_type text NOT NULL CHECK (account_type IN ('POSTPAID', 'BROADBAND')),
    issued_on date NOT NULL,
    due_on date GENERATED ALWAYS AS (issued_on + 15) STORED,
    charges_inr numeric(12,2) NOT NULL CHECK (charges_inr >= 0 AND charges_inr <> 'NaN'),
    -- Positive adjustments add charges. Negative adjustments credit the invoice.
    posted_adjustment_inr numeric(12,2) NOT NULL DEFAULT 0 CHECK (posted_adjustment_inr <> 'NaN'),
    FOREIGN KEY (account_id, account_type) REFERENCES billing.accounts (account_id, account_type),
    UNIQUE (invoice_id, account_id)
);
CREATE INDEX invoices_account_date_idx ON billing.invoices (account_id, issued_on DESC);

CREATE TABLE billing.payments (
    payment_reference text PRIMARY KEY,
    account_id text NOT NULL,
    account_type text NOT NULL,
    invoice_id text,
    kind text NOT NULL CHECK (kind IN ('INVOICE', 'RECHARGE')),
    method text NOT NULL CHECK (method IN ('UPI', 'CARD', 'NET_BANKING', 'RETAIL')),
    debit_status text NOT NULL CHECK (debit_status IN ('PENDING', 'CAPTURED', 'FAILED')),
    recharge_status text CHECK (recharge_status IN ('PENDING', 'SUCCESS', 'FAILED')),
    amount_inr numeric(12,2) NOT NULL CHECK (amount_inr > 0 AND amount_inr <> 'NaN'),
    applied_amount_inr numeric(12,2) NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (payment_reference, account_id, amount_inr),
    UNIQUE (payment_reference, account_id, debit_status),
    FOREIGN KEY (account_id, account_type) REFERENCES billing.accounts (account_id, account_type),
    FOREIGN KEY (invoice_id, account_id) REFERENCES billing.invoices (invoice_id, account_id),
    CHECK (
        (kind = 'INVOICE' AND invoice_id IS NOT NULL AND recharge_status IS NULL) OR
        (kind = 'RECHARGE' AND account_type = 'PREPAID'
            AND invoice_id IS NULL AND recharge_status IS NOT NULL)
    ),
    CHECK (recharge_status IS DISTINCT FROM 'SUCCESS' OR debit_status = 'CAPTURED'),
    CHECK (
        applied_amount_inr >= 0 AND applied_amount_inr <= amount_inr AND
        (applied_amount_inr = 0 OR (kind = 'INVOICE' AND debit_status = 'CAPTURED'))
    )
);
CREATE INDEX payments_account_date_idx ON billing.payments (account_id, created_at DESC);
CREATE INDEX payments_invoice_idx ON billing.payments (invoice_id, account_id) WHERE invoice_id IS NOT NULL;

CREATE VIEW billing.invoice_balances WITH (security_invoker = true) AS
WITH invoice_totals AS (
    SELECT i.invoice_id, i.account_id, i.issued_on, i.due_on,
           i.charges_inr, i.posted_adjustment_inr,
           COALESCE(SUM(p.applied_amount_inr), 0) AS applied_amount_inr
    FROM billing.invoices AS i
    LEFT JOIN billing.payments AS p
        ON p.invoice_id = i.invoice_id AND p.account_id = i.account_id
        AND p.debit_status = 'CAPTURED'
    GROUP BY i.invoice_id
)
SELECT invoice_totals.*,
       GREATEST(charges_inr + posted_adjustment_inr - applied_amount_inr, 0) AS outstanding_inr,
       GREATEST(applied_amount_inr - charges_inr - posted_adjustment_inr, 0) AS credit_inr
FROM invoice_totals;

CREATE TABLE billing.cases (
    case_id text PRIMARY KEY,
    account_id text NOT NULL REFERENCES billing.accounts,
    invoice_id text,
    service_id text,
    category text NOT NULL CHECK (category IN ('BILL_ERR', 'DUP_PAY', 'RECH_FAIL', 'NET_DOWN', 'KYC_FAIL', 'REF')),
    priority text NOT NULL CHECK (priority IN ('P1', 'P2', 'P3')),
    status text NOT NULL CHECK (status IN ('OPEN', 'IN_PROGRESS', 'WAITING_CUSTOMER', 'RESOLVED', 'CLOSED')),
    summary text NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (case_id, account_id, category),
    FOREIGN KEY (invoice_id, account_id) REFERENCES billing.invoices (invoice_id, account_id),
    FOREIGN KEY (service_id, account_id) REFERENCES billing.services (service_id, account_id)
);
CREATE INDEX cases_account_status_idx ON billing.cases (account_id, status);
CREATE INDEX cases_invoice_idx ON billing.cases (invoice_id, account_id) WHERE invoice_id IS NOT NULL;
CREATE INDEX cases_service_idx ON billing.cases (service_id, account_id) WHERE service_id IS NOT NULL;

CREATE TABLE billing.refunds (
    refund_id text PRIMARY KEY,
    account_id text NOT NULL,
    payment_reference text NOT NULL UNIQUE,
    case_id text NOT NULL UNIQUE,
    case_category text NOT NULL DEFAULT 'REF' CHECK (case_category = 'REF'),
    reason_code text NOT NULL CHECK (reason_code IN ('DUP_PAY', 'BILL_ERR', 'RECH_FAIL')),
    amount_inr numeric(12,2) NOT NULL CHECK (amount_inr > 0),
    -- The foreign key fixes the cap to the actual payment amount, including during concurrent writes.
    original_payment_amount_inr numeric(12,2) NOT NULL,
    original_method_unavailable boolean NOT NULL DEFAULT false,
    approval_route text GENERATED ALWAYS AS (
        CASE WHEN amount_inr > 500 OR original_method_unavailable THEN 'FINANCE' ELSE 'SUPERVISOR' END
    ) STORED,
    status text NOT NULL CHECK (status IN ('REQUESTED', 'APPROVED', 'REJECTED', 'PAID')),
    required_debit_status text GENERATED ALWAYS AS (
        CASE WHEN status IN ('REQUESTED', 'APPROVED', 'PAID') THEN 'CAPTURED' END
    ) STORED,
    approval_reference text,
    rejection_reason text,
    approved_at timestamptz,
    paid_at timestamptz,
    FOREIGN KEY (payment_reference, account_id, original_payment_amount_inr)
        REFERENCES billing.payments (payment_reference, account_id, amount_inr),
    FOREIGN KEY (payment_reference, account_id, required_debit_status)
        REFERENCES billing.payments (payment_reference, account_id, debit_status),
    FOREIGN KEY (case_id, account_id, case_category) REFERENCES billing.cases (case_id, account_id, category),
    CHECK (amount_inr <= original_payment_amount_inr),
    CHECK ((status = 'REJECTED') = (rejection_reason IS NOT NULL)),
    CHECK (
        (status IN ('APPROVED', 'PAID') AND approval_reference IS NOT NULL AND approved_at IS NOT NULL) OR
        (status IN ('REQUESTED', 'REJECTED') AND approval_reference IS NULL AND approved_at IS NULL)
    ),
    CHECK (
        (status = 'PAID' AND paid_at IS NOT NULL AND paid_at >= approved_at) OR
        (status <> 'PAID' AND paid_at IS NULL)
    )
);
CREATE INDEX refunds_account_status_idx ON billing.refunds (account_id, status);

-- Actor subject and target reference are historical snapshots, including failed lookups.
CREATE TABLE billing.audit_logs (
    event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    request_reference text NOT NULL,
    actor_subject uuid,
    action text NOT NULL,
    target_reference text,
    outcome text NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'FAILED')),
    reason_code text,
    CHECK (outcome = 'SUCCESS' OR reason_code IS NOT NULL)
);
CREATE INDEX audit_request_idx ON billing.audit_logs (request_reference);
CREATE INDEX audit_actor_date_idx ON billing.audit_logs (actor_subject, occurred_at DESC);

CREATE FUNCTION billing.reject_audit_log_mutation() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
BEGIN
    RAISE EXCEPTION 'billing.audit_logs is append-only' USING ERRCODE = '42501';
END;
$$;
REVOKE ALL ON FUNCTION billing.reject_audit_log_mutation() FROM PUBLIC, anon, authenticated, service_role;

CREATE TRIGGER audit_logs_append_only
    BEFORE UPDATE OR DELETE OR TRUNCATE ON billing.audit_logs
    FOR EACH STATEMENT EXECUTE FUNCTION billing.reject_audit_log_mutation();

-- Canonical source key matches indexed document metadata. Missing entries deny access.
CREATE TABLE billing.knowledge_documents (
    source_key text PRIMARY KEY,
    audience text NOT NULL DEFAULT 'INTERNAL_SOP' CHECK (audience IN ('PUBLIC_FAQ', 'INTERNAL_SOP'))
);

-- Keep this schema out of the Supabase Data API exposed schema list.
-- RLS starts deny-by-default. Add narrowly scoped runtime grants and policies in a later phase.
REVOKE ALL ON ALL TABLES IN SCHEMA billing FROM PUBLIC, anon, authenticated, service_role;
DO $$
DECLARE
    table_name text;
BEGIN
    FOR table_name IN SELECT tablename FROM pg_tables WHERE schemaname = 'billing' LOOP
        EXECUTE format('ALTER TABLE billing.%I ENABLE ROW LEVEL SECURITY', table_name);
    END LOOP;
END;
$$;

COMMIT;
