-- pamoq draws dashboards itself (no embedded Metabase, no "Powered by Metabase").
-- dashboard: [{title, chart, sql, width}] planned at import; pinned answers join it.
ALTER TABLE datasets ADD COLUMN dashboard jsonb;
ALTER TABLE questions ADD COLUMN pinned_at timestamptz;
UPDATE questions SET pinned_at = created_at WHERE metabase_card_id IS NOT NULL;
