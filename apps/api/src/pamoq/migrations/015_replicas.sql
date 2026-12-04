-- Replicas: a database connection in "replica" mode keeps a copy of the chosen tables in the
-- workspace's warehouse schema, in sync with the source. One row per replicated table says how it
-- is kept in sync and where it got to. Nothing here is secret (no rows, no credentials).
CREATE TABLE replica_tables (
    connection_id   uuid NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    source          text NOT NULL,                 -- table / collection in their database
    target          text NOT NULL,                 -- table in the workspace's warehouse schema
    method          text NOT NULL,                 -- change_log | changes | full
    keys            jsonb NOT NULL DEFAULT '[]',   -- primary key columns (remote names)
    cursor_column   text,                          -- "changed at" column, or 'xmin' (PostgreSQL)
    state           jsonb NOT NULL DEFAULT '{}',   -- cursor value / resume token
    columns         jsonb NOT NULL DEFAULT '[]',   -- the columns the copy was built with
    row_count       bigint,
    bytes           bigint,
    copied_at       timestamptz,                   -- last full copy
    keys_checked_at timestamptz,                   -- last check for deleted rows
    synced_at       timestamptz,
    PRIMARY KEY (connection_id, source)
);
