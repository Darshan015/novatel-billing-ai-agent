-- A2 review only. Run as a provisioning administrator in the target database.
-- This intentionally fails if the role already exists. Review existing roles separately.
BEGIN;

CREATE ROLE billing_runtime LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS
    NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD NULL;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO billing_runtime', current_database());
END;
$$;

-- SELECT 1 needs no schema or relation privileges. Preserve all existing RLS and ACLs.
-- Review effective PUBLIC privileges on application schemas before provisioning a password.
-- Provision the secret out of band. Add business grants and policies only in a later phase.
COMMIT;
