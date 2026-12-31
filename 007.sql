CREATE TABLE IF NOT EXISTS personal(org TEXT NOT NULL,owner TEXT REFERENCES users(id),kind TEXT,label TEXT,value BLOB,PRIMARY KEY(owner,kind,label));
CREATE TABLE IF NOT EXISTS merges(org TEXT NOT NULL,origin TEXT PRIMARY KEY REFERENCES candidates(id),keep_id TEXT REFERENCES candidates(id),actor TEXT REFERENCES users(id),created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS books(org TEXT NOT NULL,id TEXT PRIMARY KEY,owner TEXT REFERENCES users(id),created INTEGER,source BLOB,output BLOB,plan BLOB,report BLOB);
CREATE TABLE IF NOT EXISTS jobs(org TEXT NOT NULL,id TEXT PRIMARY KEY,title TEXT NOT NULL,owner TEXT REFERENCES users(id),state TEXT,created INTEGER);
ALTER TABLE uploads ADD COLUMN lease INTEGER DEFAULT 0;
ALTER TABLE uploads ADD COLUMN attempts INTEGER DEFAULT 0;
CREATE INDEX IF NOT EXISTS upload_work ON uploads(status,lease,created);
