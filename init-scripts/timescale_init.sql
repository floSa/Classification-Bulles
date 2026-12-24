-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Create table for raw audio data
-- Added 'label' to store the ground truth clogging level (0, 20, 40, 60, 80)
CREATE TABLE audio_data (
    time        TIMESTAMPTZ       NOT NULL,
    amplitude   REAL              NOT NULL,
    label       INTEGER           NOT NULL,
    recording   BIGINT            -- enregistrement d'origine (une installation, un bouchage)
);

-- Origine de chaque enregistrement
CREATE TABLE recordings (
    recording   BIGINT PRIMARY KEY,
    simulateur  TEXT    NOT NULL,
    conduite    BIGINT,                          -- vide avec l'ancien simulateur
    reference   BOOLEAN NOT NULL DEFAULT FALSE   -- conduite écoutée propre
);

-- Turn it into a hypertable
-- Tranches d'1 h : la rétention ne supprime que des tranches entières (7 jours par défaut)
SELECT create_hypertable('audio_data', 'time', chunk_time_interval => INTERVAL '1 hour');

-- Create retention policy (e.g., 24 hours as requested)
SELECT add_retention_policy('audio_data', INTERVAL '24 hours');
