-- Separate sync workers (SYNC_RUNNER=worker) report in here, so the api's health check can tell
-- whether any worker is alive.
CREATE TABLE sync_workers (
    name    text PRIMARY KEY,           -- host:pid
    seen_at timestamptz NOT NULL,
    stats   jsonb NOT NULL DEFAULT '{}'
);
