CREATE TABLE IF NOT EXISTS image_history (
    id TEXT PRIMARY KEY,
    prompt TEXT NOT NULL,
    negative_prompt TEXT DEFAULT '',
    width INTEGER DEFAULT 1024,
    height INTEGER DEFAULT 1024,
    num_inference_steps INTEGER DEFAULT 28,
    guidance_scale REAL DEFAULT 3.5,
    seed INTEGER,
    num_images INTEGER DEFAULT 1,
    lora_name TEXT DEFAULT '',
    lora_strength REAL DEFAULT 1.0,
    output_format TEXT DEFAULT 'png',
    scheduler TEXT DEFAULT '',
    image_paths TEXT DEFAULT '[]',
    status TEXT DEFAULT 'pending',
    created_at TEXT NOT NULL,
    starred INTEGER DEFAULT 0,
    tags TEXT DEFAULT '[]',
    generation_time_seconds REAL DEFAULT 0,
    scheduled_for TEXT
);

CREATE TABLE IF NOT EXISTS image_presets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    config TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
