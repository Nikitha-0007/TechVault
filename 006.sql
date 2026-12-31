ALTER TABLE resume_links ADD COLUMN score INTEGER;
ALTER TABLE resume_links ADD COLUMN stack TEXT;
ALTER TABLE resume_links ADD COLUMN skills TEXT;
CREATE INDEX IF NOT EXISTS candidate_version ON resume_links(org,candidate,version);
