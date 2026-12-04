-- Metabase is gone: pamoq draws its own dashboards (010) and nothing reads these any more.
ALTER TABLE tenants DROP COLUMN IF EXISTS metabase_database_id, DROP COLUMN IF EXISTS metabase_collection_id;
ALTER TABLE datasets DROP COLUMN IF EXISTS metabase_table_id, DROP COLUMN IF EXISTS metabase_dashboard_id;
ALTER TABLE questions DROP COLUMN IF EXISTS metabase_card_id;
