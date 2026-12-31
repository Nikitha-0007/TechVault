CREATE TABLE staff_teams(org TEXT NOT NULL,member TEXT PRIMARY KEY REFERENCES users(id),team TEXT NOT NULL);
CREATE TABLE vendor_profiles(org TEXT NOT NULL,member TEXT PRIMARY KEY REFERENCES users(id),company TEXT NOT NULL,agreement TEXT NOT NULL);
CREATE TABLE vendor_assignments(org TEXT NOT NULL,member TEXT REFERENCES users(id),job TEXT REFERENCES jobs(id),PRIMARY KEY(member,job));
CREATE TABLE bench_links(org TEXT NOT NULL,candidate TEXT REFERENCES candidates(id),job TEXT REFERENCES jobs(id),actor TEXT REFERENCES users(id),stage TEXT NOT NULL,PRIMARY KEY(candidate,job));
CREATE INDEX team_scope ON staff_teams(org,team);
