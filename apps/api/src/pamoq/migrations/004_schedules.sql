-- Workspace time zone (sync times are wall-clock times in it) and per-connection schedules.
ALTER TABLE tenants ADD COLUMN timezone text NOT NULL DEFAULT 'UTC';

ALTER TABLE connections ADD COLUMN schedule jsonb NOT NULL DEFAULT '{"type": "interval", "hours": 6}';
ALTER TABLE connections ADD COLUMN next_sync_at timestamptz;

UPDATE connections SET schedule = CASE
    WHEN sync_every_hours = 0 THEN '{"type": "manual"}'::jsonb
    WHEN sync_every_hours IN (1, 2, 3, 4, 6, 8, 12, 24)
        THEN jsonb_build_object('type', 'interval', 'hours', sync_every_hours)
    ELSE '{"type": "interval", "hours": 24}'::jsonb
END;
UPDATE connections SET next_sync_at = COALESCE(last_sync_at, now())
    + make_interval(hours => (schedule->>'hours')::int)
    WHERE schedule->>'type' = 'interval';

ALTER TABLE connections DROP COLUMN sync_every_hours;
CREATE INDEX connections_due_idx ON connections(next_sync_at) WHERE next_sync_at IS NOT NULL;
