-- The AI's reading of a dataset: what it's about, each column's role, and the charts it planned.
ALTER TABLE datasets ADD COLUMN analysis jsonb;

-- What pamoq cleaned when the data came in (uploads and synced sheets): steps per column,
-- changed-cell counts, and a sample of changed rows with their original values.
ALTER TABLE datasets ADD COLUMN cleaning jsonb;
