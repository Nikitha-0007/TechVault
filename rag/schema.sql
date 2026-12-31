-- Apply once as database owner after storage.migrate and api_role.sql.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE techvault_rag_api NOLOGIN NOBYPASSRLS;
CREATE ROLE techvault_rag_worker NOLOGIN NOBYPASSRLS;
CREATE SCHEMA rag;
REVOKE ALL ON SCHEMA rag FROM PUBLIC;
GRANT USAGE ON SCHEMA rag TO techvault_rag_api,techvault_rag_worker;
CREATE UNIQUE INDEX rag_candidate_org ON public.candidates(org,id);
CREATE UNIQUE INDEX rag_user_org ON public.users(org,id);
CREATE TABLE rag.candidate_access (
 org text, user_id text,candidate_id text,PRIMARY KEY(org,user_id,candidate_id),
 FOREIGN KEY(org,user_id) REFERENCES public.users(org,id) ON DELETE CASCADE,
 FOREIGN KEY(org,candidate_id) REFERENCES public.candidates(org,id) ON DELETE CASCADE
);
CREATE TABLE rag.documents (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),org text NOT NULL,candidate_id text NOT NULL,
 filename text NOT NULL,file_type text NOT NULL CHECK(file_type IN ('pdf','docx')),
 file_size int NOT NULL CHECK(file_size BETWEEN 1 AND 4194304),file_hash bytea NOT NULL CHECK(octet_length(file_hash)=32),
 embedding_model text NOT NULL,embedding_dimensions int DEFAULT 384 CHECK(embedding_dimensions=384),
 pipeline_version int NOT NULL, skills text[] NOT NULL, total_experience_years numeric(5,2),
 location text,designation text,current_company text,processing_status text NOT NULL,
 is_active boolean NOT NULL DEFAULT false,attempt_count int DEFAULT 0,error_message text,
 processed_at timestamptz,lease_until timestamptz,created_at timestamptz DEFAULT now(),
 UNIQUE(org,candidate_id,file_hash,embedding_model,pipeline_version),
 UNIQUE(org,candidate_id,id),FOREIGN KEY(org,candidate_id) REFERENCES public.candidates(org,id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX rag_active ON rag.documents(org,candidate_id) WHERE is_active;
CREATE TABLE rag.chunks(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,org text NOT NULL,document_id uuid NOT NULL,
 candidate_id text NOT NULL,section text NOT NULL,chunk_index int NOT NULL,content text NOT NULL,
 content_hash bytea NOT NULL,token_count int NOT NULL,page_start int,page_end int,char_start int,char_end int,
 embedding vector(384) NOT NULL,
 search_vector tsvector GENERATED ALWAYS AS
 (setweight(to_tsvector('simple',section),'A') || setweight(to_tsvector('simple',content),'B')) STORED,
 UNIQUE(document_id,chunk_index),
 FOREIGN KEY(org,candidate_id,document_id) REFERENCES rag.documents(org,candidate_id,id) ON DELETE CASCADE
);
CREATE INDEX rag_fts ON rag.chunks USING gin(search_vector);
CREATE INDEX rag_cosine ON rag.chunks USING hnsw(embedding vector_cosine_ops);
CREATE TABLE rag.query_embeddings(
 org text,query_hash bytea CHECK(octet_length(query_hash)=32),embedding_model text,
 embedding vector(384) NOT NULL,created_at timestamptz DEFAULT now(),expires_at timestamptz NOT NULL,
 PRIMARY KEY(org,query_hash,embedding_model)
);
GRANT SELECT ON rag.candidate_access,rag.documents,rag.chunks TO techvault_rag_api;
GRANT SELECT,INSERT,UPDATE ON rag.query_embeddings TO techvault_rag_api;
GRANT SELECT,INSERT,UPDATE,DELETE ON rag.documents,rag.chunks,rag.candidate_access TO techvault_rag_worker;
ALTER TABLE rag.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE rag.chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE rag.candidate_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE rag.query_embeddings ENABLE ROW LEVEL SECURITY;
CREATE POLICY worker_docs ON rag.documents TO techvault_rag_worker USING(org=current_setting('techvault.org',true));
CREATE POLICY worker_chunks ON rag.chunks TO techvault_rag_worker USING(org=current_setting('techvault.org',true));
CREATE POLICY worker_access ON rag.candidate_access TO techvault_rag_worker USING(org=current_setting('techvault.org',true));
CREATE POLICY self_access ON rag.candidate_access FOR SELECT TO techvault_rag_api USING(
 org=current_setting('techvault.org',true) AND user_id=current_setting('techvault.user_id',true)
 AND current_setting('techvault.role',true) IN ('Admin','Recruiter'));
CREATE POLICY read_docs ON rag.documents FOR SELECT TO techvault_rag_api USING(
 is_active AND processing_status='ready' AND EXISTS (SELECT FROM rag.candidate_access a
 WHERE a.org=documents.org AND a.candidate_id=documents.candidate_id));
CREATE POLICY read_chunks ON rag.chunks FOR SELECT TO techvault_rag_api USING(
 EXISTS (SELECT FROM rag.documents d WHERE d.id=chunks.document_id AND d.org=chunks.org));
CREATE POLICY cache_scope ON rag.query_embeddings TO techvault_rag_api USING(
 org=current_setting('techvault.org',true) AND current_setting('techvault.role',true) IN ('Admin','Recruiter'));
