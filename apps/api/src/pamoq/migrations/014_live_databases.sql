-- Databases connected "live": pamoq doesn't copy their rows. A live dataset's table_name is only a
-- handle; `remote` says which table it reads ({"table": ..., "schema": ...}) and each column in
-- `columns` carries its real name ("remote") and, for MongoDB, its document path ("path").
ALTER TABLE datasets ADD COLUMN remote jsonb;

-- Short-lived results from live databases, so dashboards don't query someone's database on every
-- page load. Encrypted with the vault key; removed when they expire or the connection is removed.
CREATE TABLE live_cache (
    key           text PRIMARY KEY,                 -- sha256(connection id + query)
    connection_id uuid NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    payload_enc   text NOT NULL,
    expires_at    timestamptz NOT NULL
);
CREATE INDEX live_cache_expiry ON live_cache (expires_at);
