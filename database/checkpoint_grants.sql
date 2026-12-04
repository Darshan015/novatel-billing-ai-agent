-- Step 3. Run manually as the migration owner after the official saver setup.
-- No shared ACLs are changed by this file. Any failed check rolls back activation.
BEGIN;

DO $$
DECLARE
    runtime name := 'billing_checkpoint_runtime';
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles AS r
        WHERE r.rolname = runtime
          AND NOT (r.rolcanlogin OR r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb
                   OR r.rolreplication OR r.rolinherit)
          AND NOT EXISTS (
              SELECT 1 FROM pg_catalog.pg_roles AS parent
              WHERE parent.oid <> r.oid AND pg_has_role(r.oid, parent.oid, 'MEMBER')
          )
    ) THEN
        RAISE EXCEPTION 'Checkpoint runtime role attributes or memberships are unsafe';
    END IF;

    -- Existing PUBLIC temporary-table and large-object privileges are accepted.
    IF has_database_privilege(runtime, current_database(), 'CREATE')
       OR EXISTS (
           SELECT 1 FROM pg_catalog.pg_namespace
           WHERE nspname !~ '^pg_(temp|toast_temp)_[0-9]+$'
             AND has_schema_privilege(runtime, oid, 'CREATE')
       ) THEN
        RAISE EXCEPTION 'Checkpoint runtime has permanent database or schema creation privileges';
    END IF;

    IF has_schema_privilege(runtime, 'billing', 'USAGE')
       OR EXISTS (
           SELECT 1 FROM pg_catalog.pg_class AS c
           WHERE c.oid IN ('public.langchain_pg_embedding'::regclass,
                           'public.langchain_pg_collection'::regclass)
             AND (
                 has_any_column_privilege(runtime, c.oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                 OR has_table_privilege(runtime, c.oid, 'DELETE,TRUNCATE,TRIGGER')
             )
       ) THEN
        RAISE EXCEPTION 'Checkpoint runtime has access to protected billing or retrieval objects';
    END IF;
END;
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA billing_memory
    FROM PUBLIC, anon, authenticated, service_role, billing_runtime, billing_checkpoint_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON billing_memory.checkpoints
    TO billing_checkpoint_runtime;
GRANT SELECT, DELETE ON billing_memory.checkpoint_blobs, billing_memory.checkpoint_writes
    TO billing_checkpoint_runtime;
ALTER ROLE billing_checkpoint_runtime LOGIN;

COMMIT;
