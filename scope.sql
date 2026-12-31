ALTER TABLE candidates ENABLE ROW LEVEL SECURITY;
ALTER TABLE uploads ENABLE ROW LEVEL SECURITY;
CREATE POLICY candidate_scope ON candidates USING (org = current_setting('techvault.org',true)) WITH CHECK (org = current_setting('techvault.org',true));
CREATE POLICY upload_scope ON uploads USING (org = current_setting('techvault.org',true)) WITH CHECK (org = current_setting('techvault.org',true));
