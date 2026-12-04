-- Which agents checked each answer, and what they found (shown with the answer).
ALTER TABLE questions ADD COLUMN checks jsonb NOT NULL DEFAULT '[]';
