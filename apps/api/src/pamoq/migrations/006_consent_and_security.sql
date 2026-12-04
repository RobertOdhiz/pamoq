-- Consent records, country (decides which data-protection law applies), and sign-in lockout.
ALTER TABLE users ADD COLUMN country text;                        -- ISO 3166-1 alpha-2
ALTER TABLE users ADD COLUMN terms_version text;                  -- version accepted at sign-up
ALTER TABLE users ADD COLUMN terms_accepted_at timestamptz;
ALTER TABLE users ADD COLUMN privacy_version text;
ALTER TABLE users ADD COLUMN failed_logins integer NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN locked_until timestamptz;

-- Accounts created before consent tracking existed are recorded as such, not as having accepted
UPDATE users SET terms_version = 'pre-2026-11-14' WHERE terms_version IS NULL;
