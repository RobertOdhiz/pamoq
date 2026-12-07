-- Pinned cross-dataset results need to re-run against the same source tables.
ALTER TABLE questions ADD COLUMN source_dataset_ids jsonb;
