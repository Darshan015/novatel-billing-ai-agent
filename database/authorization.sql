-- A3.3/A3.4 review draft. Apply once, as the billing schema owner, after schema.sql and runtime_role.sql.
BEGIN;

-- Fail before granting access if the deployed view or RLS baseline has drifted.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_class
        WHERE oid = 'billing.invoice_balances'::regclass
          AND 'security_invoker=true' = ANY(reloptions)
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_class
        WHERE relnamespace = 'billing'::regnamespace AND relkind = 'r' AND NOT relrowsecurity
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_policies WHERE schemaname = 'billing'
    ) THEN
        RAISE EXCEPTION 'Review the deployed billing view, RLS and existing policies before applying this migration';
    END IF;
END;
$$;

GRANT USAGE ON SCHEMA billing TO billing_runtime;
GRANT SELECT (auth_user_id, role, customer_id, active) ON billing.identities TO billing_runtime;
GRANT SELECT (auth_user_id, employee_role, account_id, granted_at, expires_at, revoked_at)
    ON billing.employee_account_access TO billing_runtime;
GRANT SELECT (account_id) ON billing.accounts TO billing_runtime;
GRANT SELECT (invoice_id, account_id, issued_on, due_on, charges_inr, posted_adjustment_inr)
    ON billing.invoices TO billing_runtime;
GRANT SELECT (invoice_id, account_id, debit_status, applied_amount_inr)
    ON billing.payments TO billing_runtime;
GRANT SELECT ON billing.invoice_balances TO billing_runtime;
GRANT SELECT (case_id, account_id, category, priority, status, opened_at)
    ON billing.cases TO billing_runtime;
GRANT SELECT (refund_id, account_id, case_id, amount_inr, status, approved_at, paid_at)
    ON billing.refunds TO billing_runtime;
GRANT SELECT (source_key, audience) ON billing.knowledge_documents TO billing_runtime;
GRANT INSERT (request_reference, actor_subject, action, outcome, reason_code)
    ON billing.audit_logs TO billing_runtime;

CREATE FUNCTION billing.request_subject() RETURNS uuid
LANGUAGE sql STABLE SECURITY INVOKER
SET search_path = pg_catalog
AS $$
    SELECT NULLIF(current_setting('billing.verified_subject', true), '')::uuid
$$;
REVOKE ALL ON FUNCTION billing.request_subject() FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION billing.request_subject() TO billing_runtime;

CREATE POLICY read_active_own_identity ON billing.identities
    FOR SELECT TO billing_runtime
    USING (active AND auth_user_id = (SELECT billing.request_subject()));

CREATE POLICY read_active_own_assignments ON billing.employee_account_access
    FOR SELECT TO billing_runtime
    USING (
        auth_user_id = (SELECT billing.request_subject())
        AND employee_role = 'support_agent'
        AND revoked_at IS NULL
        AND granted_at <= statement_timestamp()
        AND (expires_at IS NULL OR expires_at > statement_timestamp())
        AND EXISTS (SELECT 1 FROM billing.identities AS i WHERE i.role = 'support_agent')
    );

CREATE POLICY read_authorized_accounts ON billing.accounts
    FOR SELECT TO billing_runtime
    USING (
        EXISTS (
            SELECT 1 FROM billing.identities AS i
            WHERE i.role IN ('supervisor', 'admin')
               OR (i.role = 'customer' AND i.customer_id = accounts.customer_id)
               OR (i.role = 'support_agent' AND EXISTS (
                    SELECT 1 FROM billing.employee_account_access AS a
                    WHERE a.account_id = accounts.account_id
               ))
        )
    );

-- Child policies use the visible account as their authorization check. The
-- account policy depends only on identities and assignments, so there is no cycle.
CREATE POLICY read_authorized_invoices ON billing.invoices
    FOR SELECT TO billing_runtime
    USING (EXISTS (SELECT 1 FROM billing.accounts AS a WHERE a.account_id = invoices.account_id));
CREATE POLICY read_authorized_payments ON billing.payments
    FOR SELECT TO billing_runtime
    USING (EXISTS (SELECT 1 FROM billing.accounts AS a WHERE a.account_id = payments.account_id));
CREATE POLICY read_authorized_cases ON billing.cases
    FOR SELECT TO billing_runtime
    USING (EXISTS (SELECT 1 FROM billing.accounts AS a WHERE a.account_id = cases.account_id));
CREATE POLICY read_authorized_refunds ON billing.refunds
    FOR SELECT TO billing_runtime
    USING (EXISTS (SELECT 1 FROM billing.accounts AS a WHERE a.account_id = refunds.account_id));

CREATE POLICY read_internal_sop_registry ON billing.knowledge_documents
    FOR SELECT TO billing_runtime
    USING (
        audience = 'INTERNAL_SOP' AND EXISTS (
            SELECT 1 FROM billing.identities AS i
            WHERE i.role IN ('support_agent', 'supervisor', 'admin', 'finance_approver')
        )
    );

CREATE POLICY append_authorization_outcome ON billing.audit_logs
    FOR INSERT TO billing_runtime
    WITH CHECK (
        actor_subject = (SELECT billing.request_subject())
        AND request_reference ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
        AND action IN (
            'balance:read', 'invoice:read', 'case:read', 'refund:read',
            'internal_sop:read', 'authorization:unknown'
        )
        AND target_reference IS NULL
        AND (
            (outcome = 'SUCCESS' AND reason_code IS NULL)
            OR (outcome = 'DENIED' AND reason_code IS NOT DISTINCT FROM 'ACCESS_DENIED')
        )
    );

COMMIT;
