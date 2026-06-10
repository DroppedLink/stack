-- Add scheduled_for column to music_history for persisting scheduled generation times.
-- This allows scheduled generations to survive server restarts.

ALTER TABLE music_history ADD COLUMN scheduled_for TEXT;
