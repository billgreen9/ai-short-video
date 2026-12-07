export interface PortSpec {
  port: string;
  type: string;
  label?: string;
  required?: boolean;
  maxEdges?: number;
}

export interface ParamSpec {
  key: string;
  label: string;
  type: 'select' | 'number' | 'text' | 'boolean';
  options?: (string | number)[];
  default?: unknown;
}

export interface NodeSpec {
  type: string;
  label: string;
  category: string;
  inputs: PortSpec[];
  outputs: PortSpec[];
  params: ParamSpec[];
  concurrency: string;
}

export interface MentionRef {
  nodeId: string;
  kind: 'text' | 'image';
  title: string;
  url?: string;
}

export interface GraphNodeJSON {
  id: string;
  type: string;
  position: { x: number; y: number };
  size?: { width: number; height: number } | null;
  data: {
    prompt?: string;
    /** 中文提示词（编辑源）；prompt 为保存时自动翻译出的英文 */
    promptZh?: string;
    /** promptZh 中已翻译进 prompt 的版本标记 */
    promptZhSynced?: string;
    params?: Record<string, unknown>;
    assetUrl?: string;
    title?: string;
    refUrls?: string[];
    selectedRunId?: number;
    mentions?: MentionRef[];
  };
}

export interface GraphEdgeJSON {
  id: string;
  source: string;
  sourcePort: string;
  target: string;
  targetPort: string;
}

export interface GraphJSON {
  version: number;
  viewport: { x: number; y: number; zoom: number };
  nodes: GraphNodeJSON[];
  edges: GraphEdgeJSON[];
}

export interface GraphSummary {
  id: number;
  title: string;
  cover_url: string | null;
  revision: number;
  created_at: string;
  updated_at: string;
}

export interface GraphDetail {
  id: number;
  title: string;
  revision: number;
  cover_url: string | null;
  graph: GraphJSON;
  created_at: string;
  updated_at: string;
}

export type RunStatus = 'idle' | 'pending' | 'running' | 'succeeded' | 'failed' | 'canceled';

export interface RunOutput {
  url: string;
  kind?: string;
  width?: number;
  height?: number;
  duration?: number;
}

export interface NodeRunState {
  nodeId: string;
  runId: number;
  status: RunStatus;
  output?: RunOutput | null;
  error?: string | null;
  elapsedMs?: number | null;
  historyCount?: number;
}

export interface RunPayload {
  run_id: number;
  node_id: string;
  node_type: string;
  status: RunStatus;
  output?: RunOutput | null;
  error?: string | null;
  elapsed_ms?: number | null;
  updated_at?: string;
  history_count?: number;
}

export interface UploadResult {
  url: string;
  kind: 'image' | 'video' | 'audio';
  width: number;
  height: number;
  duration: number | null;
  filename?: string;
}
