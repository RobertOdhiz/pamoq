-- Questions asked in plain language, with the SQL and result shape that answered them.
CREATE TABLE questions (
    id                uuid PRIMARY KEY,
    tenant_id         uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id           uuid REFERENCES users(id) ON DELETE SET NULL,
    dataset_id        uuid REFERENCES datasets(id) ON DELETE CASCADE,
    question          text NOT NULL,
    title             text NOT NULL,
    summary           text NOT NULL,
    explanation       text NOT NULL,
    sql               text NOT NULL,
    chart             text NOT NULL,
    columns           jsonb NOT NULL,          -- [{name, kind}]
    attempts          integer NOT NULL,
    seconds           real NOT NULL,
    model             text NOT NULL,
    metabase_card_id  integer,                 -- set once pinned to a dashboard
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX questions_dataset_idx ON questions(dataset_id, created_at DESC);
