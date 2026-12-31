-- ATS candidate projection. Contact details stay in candidates. Free text is encrypted by the application.
CREATE TABLE IF NOT EXISTS cand_index(org TEXT NOT NULL,candidate TEXT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,sig TEXT NOT NULL,title TEXT,company TEXT,location TEXT,exp_years REAL,relevant_years REAL,degree_level INTEGER,degree TEXT,specialization TEXT,notice_days INTEGER,phone_key TEXT,availability TEXT,employment_type TEXT,skills TEXT NOT NULL,secondary TEXT NOT NULL,titles TEXT NOT NULL,certs TEXT NOT NULL,domain BLOB,title_vec BLOB,text_vec BLOB,embedder TEXT NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(org,candidate));
CREATE INDEX IF NOT EXISTS cand_index_org ON cand_index(org,updated);
CREATE INDEX IF NOT EXISTS cand_index_phone ON cand_index(org,phone_key);
CREATE TABLE IF NOT EXISTS cand_skill(org TEXT NOT NULL,candidate TEXT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,skill TEXT NOT NULL,kind TEXT NOT NULL,PRIMARY KEY(org,candidate,skill));
CREATE INDEX IF NOT EXISTS cand_skill_lookup ON cand_skill(org,skill);
CREATE TABLE IF NOT EXISTS cand_edu(org TEXT NOT NULL,candidate TEXT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,seq INTEGER NOT NULL,degree TEXT,specialization TEXT,institution TEXT,year INTEGER,score TEXT,PRIMARY KEY(org,candidate,seq));
CREATE TABLE IF NOT EXISTS cand_job(org TEXT NOT NULL,candidate TEXT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,seq INTEGER NOT NULL,title TEXT,company TEXT,start_month TEXT,end_month TEXT,months INTEGER,current INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(org,candidate,seq));
CREATE TABLE IF NOT EXISTS cand_project(org TEXT NOT NULL,candidate TEXT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,seq INTEGER NOT NULL,name TEXT,technologies TEXT,description BLOB,PRIMARY KEY(org,candidate,seq));
CREATE TABLE IF NOT EXISTS cand_cert(org TEXT NOT NULL,candidate TEXT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,name TEXT NOT NULL,PRIMARY KEY(org,candidate,name));
CREATE TABLE IF NOT EXISTS skill_vocab(embedder TEXT NOT NULL,skill TEXT NOT NULL,vec BLOB NOT NULL,PRIMARY KEY(embedder,skill));
CREATE TABLE IF NOT EXISTS index_state(org TEXT PRIMARY KEY,token TEXT NOT NULL,embedder TEXT NOT NULL,built INTEGER NOT NULL)
