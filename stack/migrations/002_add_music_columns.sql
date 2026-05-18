-- Add music columns for existing databases created before these were in the schema.
-- For fresh databases, these columns already exist via 001_initial_schema.sql.
-- ALTER TABLE ADD COLUMN silently fails if column already exists (caught by migration runner).

ALTER TABLE music_history ADD COLUMN caption TEXT DEFAULT '';
ALTER TABLE music_history ADD COLUMN vocal_description TEXT DEFAULT '';
ALTER TABLE music_history ADD COLUMN key TEXT DEFAULT '';
ALTER TABLE music_history ADD COLUMN time_signature TEXT DEFAULT '4/4';
ALTER TABLE music_history ADD COLUMN instrumental INTEGER DEFAULT 0;
ALTER TABLE music_history ADD COLUMN inference_steps INTEGER DEFAULT 20;
ALTER TABLE music_history ADD COLUMN guidance_scale REAL DEFAULT 15.0;
ALTER TABLE music_history ADD COLUMN negative_prompt TEXT DEFAULT '';
ALTER TABLE music_history ADD COLUMN solver TEXT DEFAULT 'heun';
ALTER TABLE music_history ADD COLUMN bitrate TEXT DEFAULT '320k';
ALTER TABLE music_history ADD COLUMN lora_name TEXT DEFAULT '';
ALTER TABLE music_history ADD COLUMN lora_strength REAL DEFAULT 1.0;

ALTER TABLE music_presets ADD COLUMN caption TEXT DEFAULT '';
ALTER TABLE music_presets ADD COLUMN vocal_description TEXT DEFAULT '';
ALTER TABLE music_presets ADD COLUMN key TEXT DEFAULT '';
ALTER TABLE music_presets ADD COLUMN time_signature TEXT DEFAULT '4/4';
ALTER TABLE music_presets ADD COLUMN instrumental INTEGER DEFAULT 0;
ALTER TABLE music_presets ADD COLUMN inference_steps INTEGER DEFAULT 20;
ALTER TABLE music_presets ADD COLUMN guidance_scale REAL DEFAULT 15.0;
ALTER TABLE music_presets ADD COLUMN negative_prompt TEXT DEFAULT '';
ALTER TABLE music_presets ADD COLUMN solver TEXT DEFAULT 'heun';
ALTER TABLE music_presets ADD COLUMN bitrate TEXT DEFAULT '320k';
ALTER TABLE music_presets ADD COLUMN lora_name TEXT DEFAULT '';
ALTER TABLE music_presets ADD COLUMN lora_strength REAL DEFAULT 1.0;
