import type {
  GraphDetail,
  GraphJSON,
  GraphSummary,
  NodeSpec,
  RunPayload,
  UploadResult,
} from './types';

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) {
    throw new ApiError(
      data?.code ?? 'REQUEST_FAILED',
      data?.message ?? `请求失败（${response.status}）`,
      response.status,
    );
  }
  return data as T;
}

const jsonInit = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

export const listNodeTypes = () => request<{ items: NodeSpec[] }>('/api/node-types');

/** 中文提示词 → 英文（生成前同步，后端执行时还会兜底翻译） */
export const translatePromptEn = (text: string) =>
  request<{ text: string }>('/api/prompts/translate-en', jsonInit('POST', { text }));

export const listGraphs = (limit = 20) =>
  request<{ items: GraphSummary[]; has_next: boolean; next_before_id: number | null }>(
    `/api/graphs?limit=${limit}`,
  );

export const createGraph = (title = '未命名画布') =>
  request<GraphDetail>('/api/graphs', jsonInit('POST', { title }));

export const getGraph = (id: number) => request<GraphDetail>(`/api/graphs/${id}`);

export const renameGraph = (id: number, title: string) =>
  request<{ id: number; title: string }>(`/api/graphs/${id}`, jsonInit('PATCH', { title }));

export const deleteGraph = (id: number) =>
  request<{ ok: boolean }>(`/api/graphs/${id}`, { method: 'DELETE' });

export const saveGraph = (id: number, revision: number, graph: GraphJSON) =>
  request<{ revision: number; updated_at: string; prompts?: Record<string, Record<string, string>> }>(
    `/api/graphs/${id}/graph`,
    jsonInit('PUT', { revision, graph }),
  );

export const runNode = (graphId: number, nodeId: string, force = false) =>
  request<{ run_id: number; status: string; skipped: boolean }>(
    `/api/graphs/${graphId}/nodes/${nodeId}/run`,
    jsonInit('POST', { force }),
  );

export const cancelRun = (graphId: number, nodeId: string) =>
  request<{ canceled_run_id: number | null }>(
    `/api/graphs/${graphId}/nodes/${nodeId}/cancel`,
    { method: 'POST' },
  );

export const runGraph = (graphId: number) =>
  request<{ group_id: string; runs: { node_id: string; run_id: number }[] }>(
    `/api/graphs/${graphId}/run`,
    { method: 'POST' },
  );

export const latestRuns = (graphId: number) =>
  request<{ items: RunPayload[]; server_time: string }>(
    `/api/graphs/${graphId}/runs/latest`,
  );

export const nodeHistory = (graphId: number, nodeId: string) =>
  request<{ items: RunPayload[] }>(
    `/api/graphs/${graphId}/nodes/${nodeId}/history`,
  );

export const deleteRunVersion = (
  graphId: number,
  nodeId: string,
  runId: number,
  deleteFiles = false,
) =>
  request<{ remaining: number; file_deleted: boolean | null }>(
    `/api/graphs/${graphId}/nodes/${nodeId}/history/${runId}${
      deleteFiles ? '?delete_files=1' : ''
    }`,
    { method: 'DELETE' },
  );

export const purgeNodeFiles = (graphId: number, nodeId: string, assetUrls: string[] = []) =>
  request<{ requested: number; deleted: number }>(
    `/api/graphs/${graphId}/nodes/${nodeId}/purge-files`,
    jsonInit('POST', { asset_urls: assetUrls }),
  );

export const uploadAsset = async (file: File): Promise<UploadResult> => {
  const form = new FormData();
  form.append('file', file);
  return request<UploadResult>('/api/assets/upload', { method: 'POST', body: form });
};

export interface AiChatNode {
  id: string;
  kind: string;
  name: string;
  prompt: string;
}

export interface AiChatResult {
  reply: string;
  prompt: string;
  refs: string[];
}

export const canvasChat = (body: {
  message: string;
  history: { role: string; content: string }[];
  nodes: AiChatNode[];
  target: AiChatNode | null;
}) => request<AiChatResult>('/api/ai/chat', jsonInit('POST', body));
