CREATE TABLE IF NOT EXISTS models (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    path TEXT NOT NULL,
    backend TEXT NOT NULL,
    size_disk INTEGER DEFAULT 0,
    estimated_vram INTEGER DEFAULT 0,
    quantization TEXT DEFAULT '',
    parameters TEXT DEFAULT '',
    status TEXT DEFAULT 'available',
    endpoint TEXT DEFAULT '',
    priority INTEGER DEFAULT 5,
    capabilities TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS generation_history (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    preset_id TEXT,
    ref_text TEXT DEFAULT '',
    params TEXT DEFAULT '{}',
    audio_path TEXT,
    created_at TEXT NOT NULL,
    starred INTEGER DEFAULT 0,
    duration_seconds REAL DEFAULT 0,
    tags TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS pronunciation_dict (
    id TEXT PRIMARY KEY,
    word TEXT NOT NULL UNIQUE,
    replacement TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ambient_tracks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT DEFAULT '',
    file_path TEXT NOT NULL,
    duration_seconds REAL DEFAULT 0,
    volume REAL DEFAULT 0.3,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS music_presets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    title TEXT DEFAULT '',
    lyrics TEXT DEFAULT '',
    genre TEXT DEFAULT '',
    sub_style TEXT DEFAULT '',
    tempo TEXT DEFAULT '120',
    mood TEXT DEFAULT '',
    instrumentation TEXT DEFAULT '',
    duration INTEGER DEFAULT 180,
    language TEXT DEFAULT 'English',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    caption TEXT DEFAULT '',
    vocal_description TEXT DEFAULT '',
    key TEXT DEFAULT '',
    time_signature TEXT DEFAULT '4/4',
    instrumental INTEGER DEFAULT 0,
    inference_steps INTEGER DEFAULT 20,
    guidance_scale REAL DEFAULT 15.0,
    negative_prompt TEXT DEFAULT '',
    solver TEXT DEFAULT 'heun',
    bitrate TEXT DEFAULT '320k',
    lora_name TEXT DEFAULT '',
    lora_strength REAL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS music_history (
    id TEXT PRIMARY KEY,
    title TEXT DEFAULT '',
    lyrics TEXT DEFAULT '',
    genre TEXT DEFAULT '',
    sub_style TEXT DEFAULT '',
    tempo TEXT DEFAULT '120',
    mood TEXT DEFAULT '',
    instrumentation TEXT DEFAULT '',
    duration INTEGER DEFAULT 180,
    language TEXT DEFAULT 'English',
    audio_path TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT NOT NULL,
    starred INTEGER DEFAULT 0,
    tags TEXT DEFAULT '[]',
    caption TEXT DEFAULT '',
    vocal_description TEXT DEFAULT '',
    key TEXT DEFAULT '',
    time_signature TEXT DEFAULT '4/4',
    instrumental INTEGER DEFAULT 0,
    inference_steps INTEGER DEFAULT 20,
    guidance_scale REAL DEFAULT 15.0,
    negative_prompt TEXT DEFAULT '',
    solver TEXT DEFAULT 'heun',
    bitrate TEXT DEFAULT '320k',
    lora_name TEXT DEFAULT '',
    lora_strength REAL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS activity_log (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    service_id TEXT,
    status TEXT DEFAULT 'info',
    metadata TEXT
);

CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT,
    config TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    usage_count INTEGER DEFAULT 0,
    pinned INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'chat',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    reasoning TEXT,
    audio_url TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
