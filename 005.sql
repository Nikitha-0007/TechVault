CREATE TABLE IF NOT EXISTS profiles(candidate TEXT PRIMARY KEY REFERENCES candidates(id),org TEXT NOT NULL,state TEXT NOT NULL,revision INTEGER NOT NULL,details BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS resume_links(upload TEXT PRIMARY KEY REFERENCES uploads(id),candidate TEXT NOT NULL REFERENCES candidates(id),org TEXT NOT NULL,reviewer TEXT REFERENCES users(id),linked INTEGER NOT NULL,version INTEGER NOT NULL,UNIQUE(candidate,version));
CREATE TABLE IF NOT EXISTS profile_events(id TEXT PRIMARY KEY,candidate TEXT REFERENCES candidates(id),org TEXT NOT NULL,actor TEXT REFERENCES users(id),event TEXT NOT NULL,body BLOB,created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS profile_timeline ON profile_events(org,candidate,created);
CREATE TABLE IF NOT EXISTS scoring(org TEXT PRIMARY KEY,weights TEXT NOT NULL);
