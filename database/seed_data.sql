-- Synthetic demo fixtures. Run only after schema.sql, in an approved demo database.
-- Stable fixture keys make reruns insert-only and preserve any later edits.
BEGIN;

INSERT INTO billing.customers (customer_id, customer_type, legal_name, kyc_status) VALUES
    ('CUS90001', 'INDIVIDUAL', 'Asha Demo', 'VERIFIED'),
    ('CUS90002', 'BUSINESS', 'Cedar Demo Studio', 'VERIFIED'),
    ('CUS90003', 'INDIVIDUAL', 'Neel Demo', 'PENDING_KYC')
ON CONFLICT (customer_id) DO NOTHING;

INSERT INTO billing.contacts (contact_id, customer_id, full_name, relationship, email, verified_at, is_primary) VALUES
    ('CON90001', 'CUS90001', 'Asha Demo', 'SELF', 'asha@example.invalid', '2026-10-01 09:00+05:30', true),
    ('CON90002', 'CUS90002', 'Ira Demo', 'AUTHORIZED_SIGNATORY', 'ira@example.invalid', '2026-10-01 10:00+05:30', true),
    ('CON90003', 'CUS90003', 'Neel Demo', 'SELF', 'neel@example.invalid', NULL, false),
    ('CON90004', 'CUS90001', 'Dev Demo', 'SECONDARY', 'dev@example.invalid', '2026-10-02 09:00+05:30', false)
ON CONFLICT (contact_id) DO NOTHING;

INSERT INTO billing.accounts (account_id, customer_id, request_reference, account_type, status, billing_address, billing_cycle_day) VALUES
    ('ACC90001', 'CUS90001', 'A1-DEMO-ACC-01', 'POSTPAID', 'ACTIVE', '1 Example Lane, Demo City', 10),
    ('ACC90002', 'CUS90001', 'A1-DEMO-ACC-02', 'PREPAID', 'ACTIVE', '1 Example Lane, Demo City', NULL),
    ('ACC90003', 'CUS90002', 'A1-DEMO-ACC-03', 'BROADBAND', 'ACTIVE', '2 Example Lane, Demo City', 15),
    ('ACC90004', 'CUS90003', 'A1-DEMO-ACC-04', 'POSTPAID', 'PENDING_KYC', '3 Example Lane, Demo City', 10),
    ('ACC90005', 'CUS90002', 'A1-DEMO-ACC-05', 'POSTPAID', 'PENDING_REVIEW', '2 Example Lane, Demo City', 10)
ON CONFLICT (account_id) DO NOTHING;

INSERT INTO billing.plans (plan_code, plan_type, price_inr, benefits) VALUES
    ('PRE199', 'PREPAID', 199.00, '1 GB/day, unlimited domestic calls, 100 SMS/day for 28 days'),
    ('PRE299', 'PREPAID', 299.00, '2 GB/day, unlimited domestic calls, 100 SMS/day for 28 days'),
    ('POST399', 'POSTPAID', 399.00, '40 GB/month and unlimited domestic calls; price before tax'),
    ('POST599', 'POSTPAID', 599.00, '75 GB/month and unlimited domestic calls; price before tax'),
    ('FIB499', 'BROADBAND', 499.00, 'Up to 100 Mbps unlimited, subject to serviceability; price before tax'),
    ('BOOST19', 'BOOSTER', 19.00, '1 GB until local midnight; active prepaid base plan required'),
    ('BOOST49', 'BOOSTER', 49.00, '3 GB until the earlier of seven days or base-plan expiry'),
    ('IR799', 'ROAMING', 799.00, '1 GB and 50 minutes for seven days in eligible destinations')
ON CONFLICT (plan_code) DO NOTHING;

INSERT INTO billing.services (service_id, account_id, account_type, plan_code, status) VALUES
    ('SVC90001', 'ACC90001', 'POSTPAID', 'POST599', 'ACTIVE'),
    ('SVC90002', 'ACC90002', 'PREPAID', 'PRE199', 'ACTIVE'),
    ('SVC90003', 'ACC90003', 'BROADBAND', 'FIB499', 'ACTIVE'),
    ('SVC90004', 'ACC90004', 'POSTPAID', 'POST399', 'PENDING_ACTIVATION')
ON CONFLICT (service_id) DO NOTHING;

-- ACC90001: INR 906.82 outstanding = 706.82 - 50.00 - 300.00 + 550.00.
-- Its INR 356.82 pending debit does not reduce the balance. ACC90003 is paid in full.
INSERT INTO billing.invoices (invoice_id, account_id, account_type, issued_on, charges_inr, posted_adjustment_inr) VALUES
    ('INV90001', 'ACC90001', 'POSTPAID', '2026-10-10', 706.82, -50.00),
    ('INV90002', 'ACC90001', 'POSTPAID', '2026-11-10', 550.00, 0.00),
    ('INV90003', 'ACC90003', 'BROADBAND', '2026-11-15', 588.82, 0.00)
ON CONFLICT (invoice_id) DO NOTHING;

INSERT INTO billing.payments (payment_reference, account_id, account_type, invoice_id, kind, method, debit_status, recharge_status, amount_inr, applied_amount_inr, created_at) VALUES
    ('PAY90001', 'ACC90001', 'POSTPAID', 'INV90001', 'INVOICE', 'UPI', 'CAPTURED', NULL, 300.00, 300.00, '2026-10-15 09:00+05:30'),
    ('PAY90002', 'ACC90001', 'POSTPAID', 'INV90001', 'INVOICE', 'RETAIL', 'PENDING', NULL, 356.82, 0.00, '2026-12-02 09:00+05:30'),
    ('PAY90003', 'ACC90002', 'PREPAID', NULL, 'RECHARGE', 'UPI', 'CAPTURED', 'FAILED', 199.00, 0.00, '2026-11-23 09:00+05:30'),
    ('PAY90004', 'ACC90002', 'PREPAID', NULL, 'RECHARGE', 'CARD', 'FAILED', 'FAILED', 199.00, 0.00, '2026-12-02 10:00+05:30'),
    ('PAY90005', 'ACC90002', 'PREPAID', NULL, 'RECHARGE', 'UPI', 'CAPTURED', 'SUCCESS', 199.00, 0.00, '2026-12-02 10:15+05:30'),
    ('PAY90006', 'ACC90003', 'BROADBAND', 'INV90003', 'INVOICE', 'NET_BANKING', 'CAPTURED', NULL, 588.82, 588.82, '2026-11-18 09:00+05:30'),
    ('PAY90007', 'ACC90003', 'BROADBAND', 'INV90003', 'INVOICE', 'CARD', 'CAPTURED', NULL, 588.82, 0.00, '2026-11-18 09:05+05:30'),
    ('PAY90008', 'ACC90002', 'PREPAID', NULL, 'RECHARGE', 'CARD', 'CAPTURED', 'FAILED', 299.00, 0.00, '2026-11-28 09:00+05:30')
ON CONFLICT (payment_reference) DO NOTHING;

INSERT INTO billing.cases (case_id, account_id, invoice_id, service_id, category, priority, status, summary, opened_at) VALUES
    ('CASE12345', 'ACC90001', 'INV90001', 'SVC90001', 'BILL_ERR', 'P3', 'IN_PROGRESS', 'Investigating disputed invoice charges', '2026-11-22 09:00+05:30'),
    ('CASE90002', 'ACC90002', NULL, 'SVC90002', 'RECH_FAIL', 'P3', 'RESOLVED', 'Debit captured but recharge failed', '2026-11-23 12:00+05:30'),
    ('CASE90003', 'ACC90002', NULL, 'SVC90002', 'REF', 'P3', 'CLOSED', 'Captured recharge debit returned to the original UPI method', '2026-11-24 09:00+05:30'),
    ('CASE90004', 'ACC90003', 'INV90003', 'SVC90003', 'DUP_PAY', 'P3', 'RESOLVED', 'Verified second debit for a paid invoice', '2026-11-19 09:00+05:30'),
    ('CASE90005', 'ACC90003', 'INV90003', 'SVC90003', 'REF', 'P3', 'IN_PROGRESS', 'Duplicate debit awaiting finance approval', '2026-11-20 09:00+05:30'),
    ('CASE90006', 'ACC90002', NULL, 'SVC90002', 'REF', 'P3', 'CLOSED', 'Rejected because the failed attempt had no captured debit', '2026-12-02 11:00+05:30'),
    ('CASE90007', 'ACC90004', NULL, 'SVC90004', 'KYC_FAIL', 'P3', 'WAITING_CUSTOMER', 'Proof of address still required', '2026-11-21 09:00+05:30'),
    ('CASE90008', 'ACC90003', NULL, 'SVC90003', 'NET_DOWN', 'P2', 'OPEN', 'Broadband outage report', '2026-12-02 12:00+05:30'),
    ('CASE90009', 'ACC90002', NULL, 'SVC90002', 'REF', 'P3', 'IN_PROGRESS', 'Original card closed; finance review requested', '2026-12-02 12:30+05:30')
ON CONFLICT (case_id) DO NOTHING;

INSERT INTO billing.refunds (refund_id, account_id, payment_reference, case_id, reason_code, amount_inr, original_payment_amount_inr, original_method_unavailable, status, rejection_reason, approval_reference, approved_at, paid_at) VALUES
    ('REF90001', 'ACC90002', 'PAY90003', 'CASE90003', 'RECH_FAIL', 199.00, 199.00, false, 'PAID', NULL, 'DEMO-SUP-APPROVAL-01', '2026-11-24 10:00+05:30', '2026-12-01 10:00+05:30'),
    ('REF90002', 'ACC90003', 'PAY90007', 'CASE90005', 'DUP_PAY', 588.82, 588.82, false, 'REQUESTED', NULL, NULL, NULL, NULL),
    ('REF90003', 'ACC90002', 'PAY90004', 'CASE90006', 'RECH_FAIL', 199.00, 199.00, false, 'REJECTED', 'NO_CAPTURED_DEBIT', NULL, NULL, NULL),
    ('REF90004', 'ACC90002', 'PAY90008', 'CASE90009', 'RECH_FAIL', 299.00, 299.00, true, 'REQUESTED', NULL, NULL, NULL, NULL)
ON CONFLICT (refund_id) DO NOTHING;

-- Auth users and access bindings are provisioned separately through Supabase Auth.
INSERT INTO billing.audit_logs (event_id, occurred_at, request_reference, action, target_reference, outcome, reason_code) VALUES
    ('a1900000-0000-4000-8000-000000000001', '2026-12-02 13:00+05:30', 'A1-DEMO-AUDIT-01', 'BALANCE_READ', 'ACC90001', 'DENIED', 'NO_ACCOUNT_ACCESS'),
    ('a1900000-0000-4000-8000-000000000002', '2026-12-02 13:01+05:30', 'A1-DEMO-AUDIT-02', 'REFUND_PAYOUT', 'REF90002', 'FAILED', 'APPROVAL_REQUIRED')
ON CONFLICT (event_id) DO NOTHING;

-- Existing synthetic PDFs carry an internal-use label. A public FAQ needs separate review.
INSERT INTO billing.knowledge_documents (source_key, audience) VALUES
    ('09_Mobile_Plans_and_Data.pdf', 'INTERNAL_SOP'),
    ('10_Bill_Investigation.pdf', 'INTERNAL_SOP'),
    ('11_Recharge_and_Refund_Support.pdf', 'INTERNAL_SOP'),
    ('12_Network_and_Internet_Troubleshooting.pdf', 'INTERNAL_SOP'),
    ('13_SIM_eSIM_and_Number_Services.pdf', 'INTERNAL_SOP'),
    ('14_Roaming_and_International_Services.pdf', 'INTERNAL_SOP'),
    ('15_Broadband_and_Home_Services.pdf', 'INTERNAL_SOP'),
    ('16_Complaints_and_Account_Support.pdf', 'INTERNAL_SOP'),
    ('Account_Creation_and_KYC_Guide.pdf', 'INTERNAL_SOP'),
    ('Billing_and_Payment_Guide.pdf', 'INTERNAL_SOP'),
    ('Case_and_Issue_Management.pdf', 'INTERNAL_SOP'),
    ('Customer_Management_Guide.pdf', 'INTERNAL_SOP'),
    ('Customer_Support_FAQ.pdf', 'INTERNAL_SOP'),
    ('Plans_and_Offers_Catalogue.pdf', 'INTERNAL_SOP'),
    ('Refund_and_Adjustment_Policy.pdf', 'INTERNAL_SOP'),
    ('Service_and_Subscription_Guide.pdf', 'INTERNAL_SOP')
ON CONFLICT (source_key) DO NOTHING;

COMMIT;
