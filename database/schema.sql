-- ============================================================================
-- BIRUKTAWIT FIKRE (@GEBDAW) WORKOUT BOT - LEAN SCHEMA (8 CORE SKUS)
-- ============================================================================

-- 1. Members / Profiles
CREATE TABLE IF NOT EXISTS athletes (
    telegram_id BIGINT PRIMARY KEY,
    full_name TEXT NOT NULL,
    username TEXT,
    gender VARCHAR(10),              -- 'FEMALE', 'MALE'
    age INT,
    age_range VARCHAR(20),           -- '18 - 24', '25 - 34', etc. or exact typed age
    weight_kg NUMERIC(5, 2),
    primary_goal VARCHAR(30),        -- 'BOOTY_CURVES', 'FAT_LOSS', 'MUSCLE_GAIN'
    days_per_week INT,               -- 3, 4
    experience_level VARCHAR(20),    -- 'BEGINNER', 'INTERMEDIATE'
    onboarding_state VARCHAR(50) DEFAULT 'START',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    last_interaction TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. Workout Catalog
CREATE TABLE IF NOT EXISTS workout_catalog (
    sku VARCHAR(30) PRIMARY KEY,
    title TEXT NOT NULL,
    title_am TEXT NOT NULL DEFAULT '',
    subtitle_am TEXT DEFAULT '',
    description_am TEXT DEFAULT '',
    gender VARCHAR(10) NOT NULL,
    goal VARCHAR(30) NOT NULL,
    supported_goals JSONB NOT NULL DEFAULT '[]'::jsonb,
    days_per_week INT NOT NULL,
    price_etb INT NOT NULL DEFAULT 950,
    page_count INT NOT NULL DEFAULT 20,
    level TEXT NOT NULL DEFAULT 'ጀማሪ/መካከለኛ',
    chapters JSONB NOT NULL DEFAULT '[]'::jsonb,
    weekly_split JSONB NOT NULL DEFAULT '[]'::jsonb,
    exercises JSONB NOT NULL DEFAULT '{}'::jsonb,
    nutrition_formula JSONB NOT NULL DEFAULT '{}'::jsonb,
    pdf_path TEXT NOT NULL,
    telegram_file_id TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

-- 3. Orders & Deliveries
CREATE TABLE IF NOT EXISTS orders (
    order_id VARCHAR(30) PRIMARY KEY,
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    sku VARCHAR(30) NOT NULL REFERENCES workout_catalog(sku),
    amount_etb INT NOT NULL,
    payment_method VARCHAR(20),       -- 'CBE', 'BOA'
    txn_ref VARCHAR(100) UNIQUE,      -- Prevents replay attacks
    receipt_file_id TEXT,
    recovery_sent BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING', -- 'PENDING', 'VERIFIED', 'REJECTED', 'DELIVERED'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMP WITH TIME ZONE,
    delivered_at TIMESTAMP WITH TIME ZONE
);

-- 4. Payout Ledger (60/40 for first 150 sales -> 70/30 permanently)
CREATE TABLE IF NOT EXISTS payout_ledger (
    payout_id VARCHAR(30) PRIMARY KEY,
    order_id VARCHAR(30) UNIQUE NOT NULL REFERENCES orders(order_id),
    sale_number INT NOT NULL,
    gross_amount INT NOT NULL,
    creator_share NUMERIC(10, 2) NOT NULL,
    platform_share NUMERIC(10, 2) NOT NULL,
    split_tier VARCHAR(20) NOT NULL,  -- 'TIER_1_60_40' or 'TIER_2_70_30'
    settlement_status VARCHAR(20) DEFAULT 'UNSETTLED',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 5. Member Transformation Check-ins (Post-purchase 8-week progress tracking)
CREATE TABLE IF NOT EXISTS athlete_checkins (
    checkin_id SERIAL PRIMARY KEY,
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_number INT NOT NULL,           -- Week 1 to 8
    weight_kg NUMERIC(5, 2) NOT NULL,
    workouts_completed INT NOT NULL,    -- 0 to 7
    notes TEXT,
    logged_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS athlete_checkin_weeks (
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_start DATE NOT NULL,
    PRIMARY KEY (athlete_id, week_start)
);

CREATE TABLE IF NOT EXISTS weekly_checkin_reminders (
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_start DATE NOT NULL,
    claim_token UUID NOT NULL,
    claimed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (athlete_id, week_start)
);

-- Indexes for fast queries
CREATE INDEX IF NOT EXISTS idx_athletes_state ON athletes(onboarding_state);
CREATE INDEX IF NOT EXISTS idx_orders_athlete ON orders(athlete_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_one_verified_per_athlete_sku ON orders(athlete_id, sku) WHERE status IN ('VERIFIED', 'DELIVERED');
CREATE INDEX IF NOT EXISTS idx_payout_settlement ON payout_ledger(settlement_status);
CREATE INDEX IF NOT EXISTS idx_checkins_athlete ON athlete_checkins(athlete_id);

-- Seed 9 core workout catalog programs matching static/pdfs/ if not exists
INSERT INTO workout_catalog (sku, title, title_am, gender, goal, supported_goals, days_per_week, price_etb, page_count, pdf_path)
VALUES
    ('BF-F-BC-3X', '8-Week Women Booty & Curves Plan (3x/Week)', 'የ8 ሳምንት የሴቶች Booty & Curves እቅድ (3 ቀን)', 'FEMALE', 'BOOTY_CURVES', '["BOOTY_CURVES"]'::jsonb, 3, 950, 19, 'static/pdfs/የ 8 ሳምንት የሴቶች Booty & Curves እቅድ (3 ቀን በሳምንት).pdf'),
    ('BF-F-MG-3X', '8-Week Women Muscle & Shape (3x/Week)', 'የ8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (3 ቀን)', 'FEMALE', 'MUSCLE_GAIN', '["MUSCLE_GAIN"]'::jsonb, 3, 950, 19, 'static/pdfs/የ 8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (3 ቀን በሳምንት).pdf'),
    ('BF-F-MG-4X', '8-Week Women Muscle & Shape (4x/Week)', 'የ8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (4 ቀን)', 'FEMALE', 'MUSCLE_GAIN', '["MUSCLE_GAIN"]'::jsonb, 4, 950, 20, 'static/pdfs/የ 8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (4 ቀን በሳምንት).pdf'),
    ('BF-F-FL-3X', '8-Week Women Fat Loss & Recomp (3x/Week)', 'የ8 ሳምንት የሴቶች ስብ ማቅለጫ እቅድ (3 ቀን)', 'FEMALE', 'FAT_LOSS', '["FAT_LOSS"]'::jsonb, 3, 950, 19, 'static/pdfs/የ 8 ሳምንት የሴቶች ስብ ማቅለጫ እቅድ (3 ቀን በሳምንት).pdf'),
    ('BF-F-FL-4X', '8-Week Women Fat Loss & Recomp (4x/Week)', 'የ8 ሳምንት የሴቶች ስብ ማቅለጫ እቅድ (4 ቀን)', 'FEMALE', 'FAT_LOSS', '["FAT_LOSS"]'::jsonb, 4, 950, 20, 'static/pdfs/የ 8 ሳምንት የሴቶች ስብ ማቅለጫ እቅድ (4 ቀን በሳምንት).pdf'),
    ('BF-M-MG-3X', '8-Week Men Lean Muscle Gain (3x/Week)', 'የ8 ሳምንት የወንዶች ጡንቻ መገንቢያ እቅድ (3 ቀን)', 'MALE', 'MUSCLE_GAIN', '["MUSCLE_GAIN"]'::jsonb, 3, 950, 19, 'static/pdfs/የ 8 ሳምንት የወንዶች ጡንቻ ማሳደጊያ እቅድ (3 ቀን በሳምንት).pdf'),
    ('BF-M-MG-4X', '8-Week Men Lean Muscle Gain (4x/Week)', 'የ8 ሳምንት የወንዶች ጡንቻ መገንቢያ እቅድ (4 ቀን)', 'MALE', 'MUSCLE_GAIN', '["MUSCLE_GAIN"]'::jsonb, 4, 950, 20, 'static/pdfs/የ 8 ሳምንት የወንዶች ጡንቻ ማሳደጊያ እቅድ (4 ቀን በሳምንት).pdf'),
    ('BF-M-FL-3X', '8-Week Men Fat Loss & Recomp (3x/Week)', 'የ8 ሳምንት የወንዶች ስብ ማቅለጫ እቅድ (3 ቀን)', 'MALE', 'FAT_LOSS', '["FAT_LOSS"]'::jsonb, 3, 950, 20, 'static/pdfs/የ 8 ሳምንት የወንዶች ስብ ማቅለጫ እቅድ (3 ቀን በሳምንት).pdf'),
    ('BF-M-FL-4X', '8-Week Men Fat Loss & Shred (4x/Week)', 'የ8 ሳምንት የወንዶች ስብ ማቅለጫ እቅድ (4 ቀን)', 'MALE', 'FAT_LOSS', '["FAT_LOSS"]'::jsonb, 4, 950, 20, 'static/pdfs/የ 8 ሳምንት የወንዶች ስብ ማቅለጫ እቅድ (4 ቀን በሳምንት).pdf')
ON CONFLICT (sku) DO NOTHING;
