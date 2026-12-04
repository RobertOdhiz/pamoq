-- A dashboard is shown as soon as pamoq's rules have built it; the AI then refines it in the
-- background. `improving` is true while that refinement is running.
ALTER TABLE datasets ADD COLUMN improving boolean NOT NULL DEFAULT false;
