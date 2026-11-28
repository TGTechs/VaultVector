-- TimescaleDB initialization for VaultVector
-- Run as superuser (postgres) or vaultvector user with appropriate permissions

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Create schema for market data
CREATE SCHEMA IF NOT EXISTS market;
CREATE SCHEMA IF NOT EXISTS planetary;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS users;

-- Grant permissions
GRANT USAGE ON SCHEMA market TO vaultvector;
GRANT USAGE ON SCHEMA planetary TO vaultvector;
GRANT USAGE ON SCHEMA analytics TO vaultvector;
GRANT USAGE ON SCHEMA users TO vaultvector;

GRANT CREATE ON SCHEMA market TO vaultvector;
GRANT CREATE ON SCHEMA planetary TO vaultvector;
GRANT CREATE ON SCHEMA analytics TO vaultvector;
GRANT CREATE ON SCHEMA users TO vaultvector;

-- ============================================
-- MARKET DATA TABLES (TimescaleDB hypertables)
-- ============================================

-- OHLCV data - primary hypertable
CREATE TABLE IF NOT EXISTS market.ohlcv (
    time        TIMESTAMPTZ       NOT NULL,
    symbol      TEXT              NOT NULL,
    exchange    TEXT              NOT NULL,  -- 'NSE', 'BSE', 'NYSE', 'CME', 'MCX'
    interval    TEXT              NOT NULL,  -- '1s', '1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M'
    open        DOUBLE PRECISION  NOT NULL,
    high        DOUBLE PRECISION  NOT NULL,
    low         DOUBLE PRECISION  NOT NULL,
    close       DOUBLE PRECISION  NOT NULL,
    volume      BIGINT            NOT NULL DEFAULT 0,
    oi          BIGINT,                       -- Open interest for futures/options
    vwap        DOUBLE PRECISION,
    trades      BIGINT,
    bid         DOUBLE PRECISION,
    ask         DOUBLE PRECISION,
    bid_size    BIGINT,
    ask_size    BIGINT,
    source      TEXT              DEFAULT 'unknown',
    PRIMARY KEY (symbol, exchange, interval, time)
);

SELECT create_hypertable('market.ohlcv', 'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE,
    migrate_data => TRUE
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_ohlcv_symbol_time
    ON market.ohlcv (symbol, exchange, time DESC);
CREATE INDEX IF NOT EXISTS idx_ohlcv_interval
    ON market.ohlcv (interval);

-- Continuous aggregates for common timeframes
-- 1-minute -> 5-minute
CREATE MATERIALIZED VIEW IF NOT EXISTS market.ohlcv_5m
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('5 minute', time) AS bucket,
    symbol,
    exchange,
    '5m' AS interval,
    FIRST(open, time) AS open,
    MAX(high) AS high,
    MIN(low) AS low,
    LAST(close, time) AS close,
    SUM(volume) AS volume,
    LAST(oi, time) AS oi,
    AVG(vwap) AS vwap,
    SUM(trades) AS trades
FROM market.ohlcv
WHERE interval = '1m'
GROUP BY bucket, symbol, exchange
WITH NO DATA;

CREATE INDEX IF NOT EXISTS idx_ohlcv_5m_symbol_time
    ON market.ohlcv_5m (symbol, exchange, bucket DESC);

-- 1-minute -> 15-minute
CREATE MATERIALIZED VIEW IF NOT EXISTS market.ohlcv_15m
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('15 minute', time) AS bucket,
    symbol,
    exchange,
    '15m' AS interval,
    FIRST(open, time) AS open,
    MAX(high) AS high,
    MIN(low) AS low,
    LAST(close, time) AS close,
    SUM(volume) AS volume,
    LAST(oi, time) AS oi,
    AVG(vwap) AS vwap,
    SUM(trades) AS trades
FROM market.ohlcv
WHERE interval = '1m'
GROUP BY bucket, symbol, exchange
WITH NO DATA;

-- 1-hour -> 1-day
CREATE MATERIALIZED VIEW IF NOT EXISTS market.ohlcv_1d
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', time) AS bucket,
    symbol,
    exchange,
    '1d' AS interval,
    FIRST(open, time) AS open,
    MAX(high) AS high,
    MIN(low) AS low,
    LAST(close, time) AS close,
    SUM(volume) AS volume,
    LAST(oi, time) AS oi,
    AVG(vwap) AS vwap,
    SUM(trades) AS trades
FROM market.ohlcv
WHERE interval IN ('1m', '5m', '15m', '1h')
GROUP BY bucket, symbol, exchange
WITH NO DATA;

-- Add compression policy (compress chunks older than 7 days)
ALTER TABLE market.ohlcv SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol, exchange, interval'
);

SELECT add_compression_policy('market.ohlcv', INTERVAL '7 days', if_not_exists => TRUE);

-- ============================================
-- PLANETARY DATA TABLES
-- ============================================

CREATE TABLE IF NOT EXISTS planetary.positions (
    time        TIMESTAMPTZ       NOT NULL,
    body        TEXT              NOT NULL,  -- 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Rahu', 'Ketu', 'Uranus', 'Neptune', 'Pluto'
    longitude   DOUBLE PRECISION  NOT NULL,
    latitude    DOUBLE PRECISION  NOT NULL,
    distance    DOUBLE PRECISION,
    speed       DOUBLE PRECISION  NOT NULL,
    retrograde  BOOLEAN           NOT NULL,
    sign        INT               NOT NULL,  -- 0-11 (Aries=0 ... Pisces=11)
    degree      DOUBLE PRECISION  NOT NULL,  -- 0-30 within sign
    nakshatra   INT,                        -- 0-26
    pada        INT,                        -- 1-4
    ayanamsa    TEXT              NOT NULL,  -- 'Lahiri', 'Raman', 'Krishnamurti', 'Tropical'
    PRIMARY KEY (time, body, ayanamsa)
);

SELECT create_hypertable('planetary.positions', 'time',
    chunk_time_interval => INTERVAL '30 days',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_planetary_body_time
    ON planetary.positions (body, time DESC);

-- Planetary aspects
CREATE TABLE IF NOT EXISTS planetary.aspects (
    time        TIMESTAMPTZ       NOT NULL,
    body1       TEXT              NOT NULL,
    body2       TEXT              NOT NULL,
    aspect      TEXT              NOT NULL,  -- 'conjunction', 'sextile', 'square', 'trine', 'opposition', 'quincunx', 'semi_sextile', 'semi_square', 'sesquiquadrate'
    orb         DOUBLE PRECISION  NOT NULL,
    exact_deg   DOUBLE PRECISION,
    applying    BOOLEAN           NOT NULL,  -- True = approaching exact, False = separating
    ayanamsa    TEXT              NOT NULL,
    PRIMARY KEY (time, body1, body2, aspect, ayanamsa)
);

SELECT create_hypertable('planetary.aspects', 'time',
    chunk_time_interval => INTERVAL '30 days',
    if_not_exists => TRUE
);

-- Sign ingress events
CREATE TABLE IF NOT EXISTS planetary.sign_changes (
    time        TIMESTAMPTZ       NOT NULL,
    body        TEXT              NOT NULL,
    from_sign   INT               NOT NULL,
    to_sign     INT               NOT NULL,
    ayanamsa    TEXT              NOT NULL,
    PRIMARY KEY (time, body, ayanamsa)
);

SELECT create_hypertable('planetary.sign_changes', 'time',
    chunk_time_interval => INTERVAL '1 year',
    if_not_exists => TRUE
);

-- Retrograde events
CREATE TABLE IF NOT EXISTS planetary.retrograde_events (
    time        TIMESTAMPTZ       NOT NULL,
    body        TEXT              NOT NULL,
    event_type  TEXT              NOT NULL,  -- 'station_retrograde', 'station_direct'
    ayanamsa    TEXT              NOT NULL,
    PRIMARY KEY (time, body, ayanamsa)
);

SELECT create_hypertable('planetary.retrograde_events', 'time',
    chunk_time_interval => INTERVAL '1 year',
    if_not_exists => TRUE
);

-- ============================================
-- INDICATORS TABLE
-- ============================================

CREATE TABLE IF NOT EXISTS market.indicators (
    time        TIMESTAMPTZ       NOT NULL,
    symbol      TEXT              NOT NULL,
    exchange    TEXT              NOT NULL,
    interval    TEXT              NOT NULL,
    name        TEXT              NOT NULL,  -- 'RSI_14', 'MACD_12_26_9', 'BB_20_2', 'SMA_50', etc.
    value       DOUBLE PRECISION  NOT NULL,
    signal      DOUBLE PRECISION,             -- Signal line for MACD, etc.
    histogram   DOUBLE PRECISION,             -- Histogram for MACD, etc.
    params      JSONB             NOT NULL,   -- {period: 14, ...}
    PRIMARY KEY (symbol, exchange, interval, name, time)
);

SELECT create_hypertable('market.indicators', 'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_indicators_symbol_name
    ON market.indicators (symbol, exchange, name, time DESC);

-- ============================================
-- USER & APPLICATION TABLES (PostgreSQL regular tables)
-- ============================================

CREATE TABLE IF NOT EXISTS users.users (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email           TEXT UNIQUE NOT NULL,
    password_hash   TEXT NOT NULL,
    full_name       TEXT,
    tier            TEXT DEFAULT 'free',  -- 'free', 'pro', 'enterprise'
    api_key         TEXT UNIQUE,          -- For API access
    api_key_hash    TEXT,                 -- Hashed API key
    is_active       BOOLEAN DEFAULT true,
    is_verified     BOOLEAN DEFAULT false,
    last_login      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users.users (email);
CREATE INDEX IF NOT EXISTS idx_users_api_key ON users.users (api_key);

CREATE TABLE IF NOT EXISTS users.sessions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID REFERENCES users.users(id) ON DELETE CASCADE,
    token_hash      TEXT NOT NULL,
    ip_address      INET,
    user_agent      TEXT,
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON users.sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_token ON users.sessions (token_hash);

CREATE TABLE IF NOT EXISTS users.chart_layouts (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID REFERENCES users.users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    description     TEXT,
    data            JSONB NOT NULL,  -- Full layout state (panels, symbols, indicators, drawings)
    is_default      BOOLEAN DEFAULT false,
    is_public       BOOLEAN DEFAULT false,
    tags            TEXT[] DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_layouts_user_id ON users.chart_layouts (user_id);

CREATE TABLE IF NOT EXISTS users.drawings (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    layout_id       UUID REFERENCES users.chart_layouts(id) ON DELETE CASCADE,
    symbol          TEXT NOT NULL,
    exchange        TEXT NOT NULL,
    interval        TEXT NOT NULL,
    tool_type       TEXT NOT NULL,  -- 'trend_line', 'horizontal_line', 'vertical_line', 'fib_retracement', 'fib_extension', 'gann_fan', 'pitchfork', 'rectangle', 'ellipse', 'text', 'arrow', 'path'
    points          JSONB NOT NULL,  -- Array of {time, price} or {x, y} for pixel-based
    style           JSONB NOT NULL,  -- {color, width, style, fill, font, ...}
    z_index         INT DEFAULT 0,
    locked          BOOLEAN DEFAULT false,
    visible         BOOLEAN DEFAULT true,
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_drawings_layout ON users.drawings (layout_id);
CREATE INDEX IF NOT EXISTS idx_drawings_symbol ON users.drawings (symbol, exchange, interval);

CREATE TABLE IF NOT EXISTS users.alerts (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID REFERENCES users.users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    exchange        TEXT NOT NULL,
    interval        TEXT NOT NULL,
    condition       JSONB NOT NULL,  -- {type: 'price', operator: '>', value: 25000, source: 'close'} or {type: 'indicator', name: 'RSI_14', operator: '<', value: 30} or {type: 'planetary', body: 'Mercury', event: 'retrograde_start'}
    message         TEXT,
    channels        TEXT[] DEFAULT '{}',  -- 'websocket', 'email', 'telegram', 'webhook', 'push'
    webhook_url     TEXT,
    cooldown_seconds INT DEFAULT 300,
    last_triggered  TIMESTAMPTZ,
    trigger_count   INT DEFAULT 0,
    active          BOOLEAN DEFAULT true,
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_alerts_user ON users.alerts (user_id);
CREATE INDEX IF NOT EXISTS idx_alerts_symbol ON users.alerts (symbol, exchange, active);

CREATE TABLE IF NOT EXISTS users.watchlists (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id         UUID REFERENCES users.users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    symbols         JSONB NOT NULL,  -- [{"symbol": "RELIANCE", "exchange": "NSE", "color": "#FF0000"}, ...]
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);

-- ============================================
-- ANALYTICS / ML TABLES
-- ============================================

CREATE TABLE IF NOT EXISTS analytics.models (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name            TEXT NOT NULL,
    version         TEXT NOT NULL,
    model_type      TEXT NOT NULL,  -- 'lightgbm', 'xgboost', 'catboost', 'sklearn', 'pytorch', 'tensorflow'
    task_type       TEXT NOT NULL,  -- 'classification', 'regression'
    target          TEXT NOT NULL,  -- 'direction_1d', 'direction_5d', 'return_21d', 'volatility_5d'
    symbols         TEXT[] NOT NULL,
    exchanges       TEXT[] NOT NULL,
    intervals       TEXT[] NOT NULL,
    features        JSONB NOT NULL,  -- Feature list with metadata
    hyperparameters JSONB NOT NULL,
    metrics         JSONB,           -- CV metrics, backtest metrics
    artifacts_path  TEXT,            -- MinIO path to model artifacts
    status          TEXT DEFAULT 'training',  -- 'training', 'ready', 'archived', 'failed'
    trained_at      TIMESTAMPTZ,
    created_by      UUID REFERENCES users.users(id),
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now(),
    UNIQUE (name, version)
);

CREATE TABLE IF NOT EXISTS analytics.predictions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    model_id        UUID REFERENCES analytics.models(id),
    symbol          TEXT NOT NULL,
    exchange        TEXT NOT NULL,
    interval        TEXT NOT NULL,
    prediction_time TIMESTAMPTZ NOT NULL,  -- When prediction was made
    target_time     TIMESTAMPTZ NOT NULL,  -- What time prediction is for
    horizon         TEXT NOT NULL,         -- '1d', '5d', '21d', '30d'
    prediction      DOUBLE PRECISION NOT NULL,  -- Class probability or regression value
    confidence      DOUBLE PRECISION,      -- Prediction confidence/uncertainty
    features_snapshot JSONB,               -- Feature values used
    actual          DOUBLE PRECISION,      -- Actual outcome (filled later)
    created_at      TIMESTAMPTZ DEFAULT now()
);

SELECT create_hypertable('analytics.predictions', 'prediction_time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_predictions_model ON analytics.predictions (model_id);
CREATE INDEX IF NOT EXISTS idx_predictions_symbol_time ON analytics.predictions (symbol, exchange, prediction_time DESC);

-- ============================================
-- NEWS & FUNDAMENTAL DATA
-- ============================================

CREATE TABLE IF NOT EXISTS market.news (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    title           TEXT NOT NULL,
    summary         TEXT,
    content         TEXT,
    url             TEXT UNIQUE,
    source          TEXT NOT NULL,  -- 'reuters', 'bloomberg', 'nse', 'bse', 'moneycontrol', 'et', 'bs'
    symbols         TEXT[],         -- Related symbols
    sectors         TEXT[],
    sentiment       TEXT,           -- 'bullish', 'bearish', 'neutral'
    sentiment_score DOUBLE PRECISION,  -- -1 to 1
    published_at    TIMESTAMPTZ NOT NULL,
    fetched_at      TIMESTAMPTZ DEFAULT now(),
    metadata        JSONB
);

CREATE INDEX IF NOT EXISTS idx_news_published ON market.news (published_at DESC);
CREATE INDEX IF NOT EXISTS idx_news_symbols ON market.news USING GIN (symbols);

CREATE TABLE IF NOT EXISTS market.fundamentals (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    symbol          TEXT NOT NULL,
    exchange        TEXT NOT NULL,
    period          TEXT NOT NULL,  -- 'annual', 'quarterly', 'ttm'
    period_end      DATE NOT NULL,
    data            JSONB NOT NULL,  -- All fundamental ratios and values
    source          TEXT DEFAULT 'nse',
    fetched_at      TIMESTAMPTZ DEFAULT now(),
    UNIQUE (symbol, exchange, period, period_end)
);

CREATE INDEX IF NOT EXISTS idx_fundamentals_symbol ON market.fundamentals (symbol, exchange, period_end DESC);

CREATE TABLE IF NOT EXISTS market.economic_events (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_name      TEXT NOT NULL,
    country         TEXT NOT NULL,
    currency        TEXT,
    impact          TEXT,           -- 'high', 'medium', 'low'
    actual          TEXT,
    forecast        TEXT,
    previous        TEXT,
    unit            TEXT,
    event_time      TIMESTAMPTZ NOT NULL,
    source          TEXT DEFAULT 'fred',
    created_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_econ_events_time ON market.economic_events (event_time DESC);
CREATE INDEX IF NOT EXISTS idx_econ_events_country ON market.economic_events (country, impact);

-- ============================================
-- REFRESH POLICIES FOR CONTINUOUS AGGREGATES
-- ============================================

-- Refresh 5-minute aggregate every 1 minute for recent data
SELECT add_continuous_aggregate_policy('market.ohlcv_5m',
    start_offset => INTERVAL '1 hour',
    end_offset => INTERVAL '1 minute',
    schedule_interval => INTERVAL '1 minute',
    if_not_exists => TRUE
);

SELECT add_continuous_aggregate_policy('market.ohlcv_15m',
    start_offset => INTERVAL '2 hours',
    end_offset => INTERVAL '5 minute',
    schedule_interval => INTERVAL '5 minute',
    if_not_exists => TRUE
);

SELECT add_continuous_aggregate_policy('market.ohlcv_1d',
    start_offset => INTERVAL '2 days',
    end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);

-- ============================================
-- RETENTION POLICIES
-- ============================================

-- Keep raw 1-minute data for 90 days
SELECT add_retention_policy('market.ohlcv', INTERVAL '90 days', if_not_exists => TRUE);

-- Keep 1-second data (if any) for 7 days
-- SELECT add_retention_policy('market.ohlcv_1s', INTERVAL '7 days', if_not_exists => TRUE);

-- ============================================
-- FUNCTIONS FOR COMMON OPERATIONS
-- ============================================

-- Get latest price for a symbol
CREATE OR REPLACE FUNCTION market.get_latest_price(
    p_symbol TEXT,
    p_exchange TEXT DEFAULT 'NSE',
    p_interval TEXT DEFAULT '1d'
)
RETURNS TABLE (
    time TIMESTAMPTZ,
    open DOUBLE PRECISION,
    high DOUBLE PRECISION,
    low DOUBLE PRECISION,
    close DOUBLE PRECISION,
    volume BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT o.time, o.open, o.high, o.low, o.close, o.volume
    FROM market.ohlcv o
    WHERE o.symbol = p_symbol
      AND o.exchange = p_exchange
      AND o.interval = p_interval
    ORDER BY o.time DESC
    LIMIT 1;
END;
$$ LANGUAGE plpgsql;

-- Get OHLCV for a date range
CREATE OR REPLACE FUNCTION market.get_ohlcv_range(
    p_symbol TEXT,
    p_exchange TEXT DEFAULT 'NSE',
    p_interval TEXT DEFAULT '1d',
    p_start TIMESTAMPTZ,
    p_end TIMESTAMPTZ
)
RETURNS TABLE (
    time TIMESTAMPTZ,
    open DOUBLE PRECISION,
    high DOUBLE PRECISION,
    low DOUBLE PRECISION,
    close DOUBLE PRECISION,
    volume BIGINT,
    oi BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT o.time, o.open, o.high, o.low, o.close, o.volume, o.oi
    FROM market.ohlcv o
    WHERE o.symbol = p_symbol
      AND o.exchange = p_exchange
      AND o.interval = p_interval
      AND o.time >= p_start
      AND o.time <= p_end
    ORDER BY o.time ASC;
END;
$$ LANGUAGE plpgsql;

-- Get planetary positions for a date range
CREATE OR REPLACE FUNCTION planetary.get_positions_range(
    p_start TIMESTAMPTZ,
    p_end TIMESTAMPTZ,
    p_bodies TEXT[] DEFAULT NULL,
    p_ayanamsa TEXT DEFAULT 'Lahiri'
)
RETURNS TABLE (
    time TIMESTAMPTZ,
    body TEXT,
    longitude DOUBLE PRECISION,
    speed DOUBLE PRECISION,
    retrograde BOOLEAN,
    sign INT,
    degree DOUBLE PRECISION
) AS $$
BEGIN
    RETURN QUERY
    SELECT p.time, p.body, p.longitude, p.speed, p.retrograde, p.sign, p.degree
    FROM planetary.positions p
    WHERE p.time >= p_start
      AND p.time <= p_end
      AND p.ayanamsa = p_ayanamsa
      AND (p_bodies IS NULL OR p.body = ANY(p_bodies))
    ORDER BY p.time, p.body;
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- GRANT PERMISSIONS
-- ============================================

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA market TO vaultvector;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA planetary TO vaultvector;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA analytics TO vaultvector;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA users TO vaultvector;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA market TO vaultvector;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA planetary TO vaultvector;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA analytics TO vaultvector;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA users TO vaultvector;

-- Default privileges for future tables
ALTER DEFAULT PRIVILEGES IN SCHEMA market GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO vaultvector;
ALTER DEFAULT PRIVILEGES IN SCHEMA planetary GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO vaultvector;
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO vaultvector;
ALTER DEFAULT PRIVILEGES IN SCHEMA users GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO vaultvector;