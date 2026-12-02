-- AI 短视频节点画布：数据库结构
-- 库：short-video（与 video-cutter 共用，统一使用 sv_ 前缀避免冲突）

CREATE TABLE IF NOT EXISTS sv_graph (
  id           BIGSERIAL PRIMARY KEY,
  title        TEXT NOT NULL DEFAULT '未命名画布',
  graph_json   JSONB NOT NULL DEFAULT '{"version":1,"viewport":{"x":0,"y":0,"zoom":1},"nodes":[],"edges":[]}'::jsonb,
  revision     INT  NOT NULL DEFAULT 1,
  cover_url    TEXT,
  deleted_at   TIMESTAMPTZ,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_sv_graph_list ON sv_graph (id DESC) WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS sv_node_run (
  id                BIGSERIAL PRIMARY KEY,
  graph_id          BIGINT NOT NULL REFERENCES sv_graph(id) ON DELETE CASCADE,
  node_id           TEXT   NOT NULL,
  node_type         TEXT   NOT NULL,
  status            TEXT   NOT NULL DEFAULT 'pending',
  group_id          TEXT,
  input_fingerprint TEXT,
  depends_on        JSONB  NOT NULL DEFAULT '{}'::jsonb,
  inputs            JSONB  NOT NULL DEFAULT '{}'::jsonb,
  params            JSONB  NOT NULL DEFAULT '{}'::jsonb,
  prompt            TEXT   NOT NULL DEFAULT '',
  output            JSONB,
  provider          TEXT,
  provider_task_id  TEXT,
  provider_status   TEXT,
  provider_detail   JSONB,
  next_poll_at      TIMESTAMPTZ,
  error             TEXT,
  elapsed_ms        INT,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at        TIMESTAMPTZ,
  finished_at       TIMESTAMPTZ,
  CONSTRAINT sv_node_run_status_chk
    CHECK (status IN ('pending', 'running', 'succeeded', 'failed', 'canceled'))
);

-- 已有数据库的增量结构升级；远端任务 ID 与最近响应用于重启后恢复轮询。
ALTER TABLE sv_node_run ADD COLUMN IF NOT EXISTS provider_task_id TEXT;
ALTER TABLE sv_node_run ADD COLUMN IF NOT EXISTS provider_status TEXT;
ALTER TABLE sv_node_run ADD COLUMN IF NOT EXISTS provider_detail JSONB;
ALTER TABLE sv_node_run ADD COLUMN IF NOT EXISTS next_poll_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_sv_node_run_latest
  ON sv_node_run (graph_id, node_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_sv_node_run_pending
  ON sv_node_run (id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_sv_node_run_running
  ON sv_node_run (started_at) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS idx_sv_node_run_updated
  ON sv_node_run (graph_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_sv_node_run_provider_poll
  ON sv_node_run (next_poll_at)
  WHERE status = 'running' AND provider = 'minimax';
