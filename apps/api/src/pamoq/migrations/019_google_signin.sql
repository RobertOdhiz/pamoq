-- Sign in with Google: the Google account (its stable subject id) a user is linked to.
ALTER TABLE users ADD COLUMN google_sub text UNIQUE;
