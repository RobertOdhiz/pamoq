-- How datasets in a workspace relate. pamoq suggests links from matching values; people confirm them.
-- kind: key    = the same records (order_no ↔ order_id), safe to join row to row
--       shared = the same groupings (branch ↔ branch), for side-by-side comparison only
CREATE TABLE dataset_links (
    id             uuid PRIMARY KEY,
    tenant_id      uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    left_dataset   uuid NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    left_column    text NOT NULL,
    right_dataset  uuid NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    right_column   text NOT NULL,
    kind           text NOT NULL CHECK (kind IN ('key', 'shared')),
    normalise      text NOT NULL DEFAULT 'text' CHECK (normalise IN ('text', 'digits')),
    match_pct      real NOT NULL,          -- share of the smaller side's values found on the other side
    matched        integer NOT NULL,       -- distinct values in common
    description    text NOT NULL,
    plausible      boolean NOT NULL DEFAULT true,   -- the AI's view; shown, never decides
    status         text NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested', 'confirmed', 'rejected')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    decided_at     timestamptz,
    UNIQUE (left_dataset, left_column, right_dataset, right_column)
);
CREATE INDEX dataset_links_tenant_idx ON dataset_links(tenant_id);
