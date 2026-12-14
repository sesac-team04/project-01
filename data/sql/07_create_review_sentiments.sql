-- Run through the project's approved naver schema migration process.
-- This adds a derived table and does not modify the source reviews table.
SET search_path TO naver;

CREATE TABLE IF NOT EXISTS review_sentiments (
    review_key text PRIMARY KEY REFERENCES reviews (review_key),
    place_id text NOT NULL REFERENCES restaurants (place_id),
    review_text_hash text NOT NULL,
    sentiment_label text CHECK (sentiment_label IN ('Positive', 'Neutral', 'Negative')),
    negative_probability double precision,
    positive_probability double precision,
    neutral_probability double precision,
    status text NOT NULL CHECK (status IN ('completed', 'failed')),
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (
      (status = 'completed' AND sentiment_label IS NOT NULL
       AND negative_probability IS NOT NULL AND positive_probability IS NOT NULL
       AND neutral_probability IS NOT NULL)
      OR status = 'failed'
    )
);

CREATE INDEX IF NOT EXISTS review_sentiments_place_id_idx ON review_sentiments (place_id);
