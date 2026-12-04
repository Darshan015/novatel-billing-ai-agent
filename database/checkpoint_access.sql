-- Step 1. Run manually in the target Supabase SQL Editor as the migration owner.
BEGIN;

CREATE SCHEMA billing_memory;
REVOKE ALL ON SCHEMA billing_memory FROM PUBLIC, anon, authenticated, service_role, billing_runtime;

CREATE ROLE billing_checkpoint_runtime NOLOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS
    NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD NULL;
GRANT USAGE ON SCHEMA billing_memory TO billing_checkpoint_runtime;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO billing_checkpoint_runtime', current_database());
END;
$$;

COMMIT;

-- Next run python -m app.setup_checkpoint_store, then review checkpoint_grants.sql.
