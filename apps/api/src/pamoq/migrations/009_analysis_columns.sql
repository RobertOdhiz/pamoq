-- Which columns the user chose to analyse (dashboards and questions). NULL = all columns.
ALTER TABLE datasets ADD COLUMN analysis_columns text[];
