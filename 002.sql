CREATE TABLE IF NOT EXISTS factors(uid TEXT PRIMARY KEY REFERENCES users(id), seed BLOB, last_tick INTEGER DEFAULT -1, challenge TEXT);
CREATE TABLE IF NOT EXISTS uploads(id TEXT PRIMARY KEY, org TEXT NOT NULL, actor TEXT REFERENCES users(id), filename TEXT NOT NULL, fingerprint TEXT, status TEXT NOT NULL, payload BLOB, result BLOB, created INTEGER, UNIQUE(org,fingerprint));
CREATE INDEX IF NOT EXISTS upload_history ON uploads(org,created);
CREATE INDEX IF NOT EXISTS candidate_history ON candidates(org,created);
CREATE INDEX IF NOT EXISTS user_sessions ON sessions(uid);
