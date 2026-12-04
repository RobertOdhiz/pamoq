CREATE TABLE email_signin_links (
    token_hash text PRIMARY KEY,
    email text NOT NULL,
    return_path text NOT NULL,
    terms_version text NOT NULL,
    expires_at timestamptz NOT NULL
);

CREATE INDEX email_signin_links_expiry_idx ON email_signin_links (expires_at);
