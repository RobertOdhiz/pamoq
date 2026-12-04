-- People decide how their data is shown.
-- questions.view: chart type and which columns go on X/Y for one answer {chart, x, y}
-- datasets.layout / tenants.combined_layout: dashboard order, sizes, hidden cards and per-card views
--   {"order": [card ids], "cards": {"<id>": {"hidden": bool, "width": "...", "chart": "...", "x": "...", "y": [...]}}}
ALTER TABLE questions ADD COLUMN view jsonb;
ALTER TABLE datasets ADD COLUMN layout jsonb;
ALTER TABLE tenants ADD COLUMN combined_layout jsonb;
