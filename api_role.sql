-- Apply once after migration as the owner of a dedicated database.
-- Assign membership to the non-owner API login through deployment tooling.
CREATE ROLE techvault_api NOLOGIN NOSUPERUSER NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO techvault_api;
GRANT SELECT,INSERT,UPDATE ON users,factors,candidates,uploads,grants_local TO techvault_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON sessions,renewals,tickets,throttle TO techvault_api;
GRANT INSERT ON audit,audit_signatures TO techvault_api;
GRANT SELECT,INSERT,UPDATE ON profiles,resume_links,scoring TO techvault_api;
GRANT SELECT,INSERT ON profile_events TO techvault_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON personal,merges,books,jobs TO techvault_api;
GRANT SELECT,INSERT,UPDATE ON search_epochs TO techvault_api;

-- Organization-scoped admin feed. Use a protected view instead of granting raw audit access.
CREATE VIEW org_activity AS SELECT a.actor,a.role,a.action,a.resource,a.at FROM audit a JOIN users u ON u.id=a.actor WHERE u.org=current_setting('techvault.org',true);
GRANT SELECT ON org_activity TO techvault_api;
GRANT SELECT,INSERT,UPDATE ON taxonomy,archives,preferences TO techvault_api;
GRANT SELECT,INSERT,UPDATE ON candidate_controls TO techvault_api;
GRANT SELECT,INSERT,UPDATE ON application_stages TO techvault_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON staff_teams,vendor_profiles,vendor_assignments,bench_links TO techvault_api;
GRANT DELETE ON candidates,profiles,profile_events,resume_links,uploads,candidate_controls,application_stages TO techvault_api;

-- ATS modules (migrations 013 and 014)
GRANT SELECT,INSERT,UPDATE,DELETE ON index_state,cand_index,cand_skill,cand_edu,cand_job,cand_project,cand_cert,skill_vocab TO techvault_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON job_specs,job_versions,match_weights,match_runs,match_results,pipeline_config,job_pipeline TO techvault_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON pipeline_events,cand_notes,xl_master,xl_versions,xl_sync,ext_sources,ext_candidates,integration_events TO techvault_api;
