CREATE TABLE IF NOT EXISTS athlete_checkin_weeks (
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_start DATE NOT NULL,
    PRIMARY KEY (athlete_id, week_start)
);

INSERT INTO athlete_checkin_weeks (athlete_id, week_start)
SELECT DISTINCT
    athlete_id,
    (local_logged_at::date - EXTRACT(DOW FROM local_logged_at)::integer)
FROM (
    SELECT athlete_id, logged_at AT TIME ZONE 'Africa/Addis_Ababa' AS local_logged_at
    FROM athlete_checkins
) existing_checkins
ON CONFLICT (athlete_id, week_start) DO NOTHING;

CREATE TABLE IF NOT EXISTS weekly_checkin_reminders (
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_start DATE NOT NULL,
    claim_token UUID NOT NULL,
    claimed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (athlete_id, week_start)
);