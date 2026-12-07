ALTER TABLE creators ADD COLUMN detail TEXT NOT NULL DEFAULT '{}';
ALTER TABLE accounts ADD COLUMN profile TEXT NOT NULL DEFAULT '{}';
ALTER TABLE accounts ADD COLUMN profile_job TEXT;
ALTER TABLE measurements ADD COLUMN profile_visits BIGINT;
CREATE INDEX IF NOT EXISTS profiles_by_workspace ON creators(ws,platform,handle);
CREATE INDEX IF NOT EXISTS tasks_by_stage ON tasks(job_id,stage,handle);

ALTER TABLE tasks ADD COLUMN profile_detail TEXT;
ALTER TABLE tasks ADD COLUMN media_store TEXT;
ALTER TABLE followers ADD COLUMN source TEXT NOT NULL DEFAULT 'manual';
