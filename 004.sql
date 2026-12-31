CREATE TABLE IF NOT EXISTS audit_signatures(event_id TEXT PRIMARY KEY REFERENCES audit(id),signature TEXT NOT NULL);
