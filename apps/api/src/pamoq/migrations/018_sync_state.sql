-- What a connector remembers between syncs: content fingerprints of files (unchanged files aren't
-- reloaded) and, for incremental APIs, the newest cursor value per table and the last full reload.
ALTER TABLE connections ADD COLUMN sync_state jsonb NOT NULL DEFAULT '{}';
