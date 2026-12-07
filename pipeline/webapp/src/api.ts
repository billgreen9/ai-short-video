// pipeline v5 接口封装：所有生成动作只入队，HTTP 不等待模型。
const BASE = '/api/pipeline';

export type Review = {
  passed: boolean;
  score: number | null;
  issues: { type: string; description: string }[];
  repair_suggestion: string[];
  reviewer_model: string | null;
} | null;

export type Asset = {
  id: number;
  asset_type: string;
  ref_type: string;
  ref_id: string;
  version: number;
  url: string | null;
  media_url: string | null;
  review_status: string;
  prompt: string | null;
  repair_prompt: string | null;
  model_name: string | null;
  model_params: Record<string, unknown>;
  created_at: string | null;
  review: Review;
};

export type Gate = { stage: string; ok: boolean; blockers: string[]; detail: Record<string, number> };

export type Story = {
  id: number;
  title: string;
  raw_text?: string;
  status: string;
  stage: string;
  stage_label: string;
  next_stage: string | null;
  video_target: string;
  final_video_url: string | null;
  error: string | null;
  config: Record<string, unknown>;
  gate: Gate;
  counts: Record<string, number>;
};

export type Job = {
  id: number;
  story_id: number;
  group: string;
  kind: string;
  ref_type: string | null;
  ref_id: string | null;
  status: string;
  priority: number;
  attempts: number;
  max_attempts: number;
  error: string | null;
  result: Record<string, unknown>;
};

export type Box = { x: number; y: number; w: number; h: number };

export type VoiceInfo = {
  voice_type: string;
  name: string;
  gender: string;
  language?: string;
  voice_id?: string;
  resource_id?: string;
};

export type Character = {
  id: number;
  char_id: string;
  name: string;
  age: string;
  status: string;
  appearance: string;
  face: string;
  hairstyle: string;
  outfit: string;
  body: string;
  traits: string;
  personality: string;
  speaking_style: string;
  voice: Record<string, string>;
  portrait_prompt: Record<string, unknown>;
  current_asset: Asset | null;
  versions: Asset[];
};

export type Scene = {
  id: number;
  scene_id: string;
  name: string;
  status: string;
  structure: string;
  objects: string;
  lighting: string;
  color: string;
  activity_area: string;
  background_prompt: Record<string, unknown>;
  current_asset: Asset | null;
  versions: Asset[];
};

export type TalkTask = {
  task_no: string;
  status: string;
  story_id: number;
  shot_id: string;
  shot_pk: number;
  sequence: number;
  speaker: string;
  dialogue: string;
  image: { asset_id: number | null; path: string | null; url: string | null; media_url: string | null; spec: string };
  audio: { path: string | null; url: string | null; media_url: string | null; duration_sec: number | null };
  crop_box: Partial<Box>;
  video: { path: string | null; url: string | null; duration_sec: number | null };
  viseme_key: string;
  dh_task_id: string;
  callback_url: string;
  token: string;
  workbench_url: string;
  error: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type Shot = {
  id: number;
  shot_id: string;
  sequence: number;
  shot_type: string;
  scene_id: string | null;
  characters: string[];
  speaker_id: string | null;
  dialogue: string;
  action: string;
  expression: string;
  emotion: string;
  visual_description: string;
  background_description: string;
  composition: string;
  camera_motion: string;
  group_tag: string;
  status: string;
  needs_talking: boolean;
  audio_url: string | null;
  audio_duration_sec: number | null;
  duration_sec: number | null;
  estimated_duration: number | null;
  clip_asset: Asset | null;
  talk_task: TalkTask | null;
};

/* ---------- 画布（v5.4：图片节点 + 口型视频节点 + 视觉依赖边） ---------- */
export type CanvasRef = { asset_id: number; label: string; url: string | null };

export type CanvasShotBrief = {
  id: number;
  sequence: number;
  speaker_id: string | null;
  dialogue: string;
  needs_talking: boolean;
};

export type CanvasNode = {
  id: number;
  node_key: string;
  kind: 'IMAGE' | 'VIDEO';
  group_tag: string;
  shot_id: number | null;
  prompt: string;
  /** 中文提示词（原画布编辑源）；prompt 为自动翻译出的英文 */
  prompt_zh: string | null;
  status: string;
  error: string | null;
  x: number;
  y: number;
  current_asset: Asset | null;
  versions: Asset[];
  refs: CanvasRef[];
  missing_upstream: string[];
  shots: CanvasShotBrief[];
  talk: TalkTask | null;
  clip_asset: Asset | null;
};

export type CanvasEdge = { id: number; source_id: number; target_id: number };

export type CanvasView = {
  story_id: number;
  stage: string;
  video_target: string;
  size: string;
  /** 原画布（editor）入口：graph_id + 独立窗口 URL */
  editor: { graph_id: number | null; url: string | null };
  nodes: CanvasNode[];
  edges: CanvasEdge[];
  stats: { image_nodes: number; image_adopted: number; video_nodes: number; video_done: number };
  gate: Gate;
};

export type ScriptInfo = {
  content: string;
  outline: { title?: string; genre?: string; global_style?: string; degraded?: boolean };
  model: string | null;
  params: Record<string, unknown>;
  updated_at: string | null;
};

export type StageView = {
  story: Story;
  script?: ScriptInfo;
  jobs: Job[];
  characters: Character[];
  scenes: Scene[];
  shots: Shot[];
  talk_tasks: TalkTask[];
};

export type Skeleton = {
  order: string[];
  labels: Record<string, string>;
  groups: string[];
  job_kinds: string[];
  sizes: Record<string, string>;
  video_target: string;
  review_enabled: boolean;
};

export type QueueView = {
  by_group: Record<string, Record<string, number>>;
  running: Job[];
  queued: Job[];
};

export type Materials = {
  story_id: number;
  video_target: string;
  sizes: Record<string, string>;
  ready: number;
  total: number;
  clips: {
    index: number;
    shot_id: string;
    sequence: number;
    dialogue: string;
    duration_sec: number | null;
    clip: Asset | null;
  }[];
  export: Record<string, string>;
  gate: Gate;
};

export class ApiError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { ...(init?.headers as Record<string, string> || {}) };
  if (!(init?.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  const r = await fetch(BASE + path, {
    headers,
    ...init,
  });
  const text = await r.text();
  let body: unknown = {};
  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = { message: text.slice(0, 300) };
  }
  if (!r.ok) {
    const msg = (body as { message?: string }).message || `HTTP ${r.status}`;
    throw new ApiError(msg);
  }
  return body as T;
}

const post = <T,>(path: string, body?: unknown) =>
  call<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });
const put = <T,>(path: string, body: unknown) => call<T>(path, { method: 'PUT', body: JSON.stringify(body) });

export const api = {
  skeleton: () => call<Skeleton>('/stages'),
  stories: () => call<{ stories: Story[]; queue: QueueView['by_group'] }>('/stories'),
  createStory: (raw_text: string, title: string, video_target?: string) =>
    post<{ id: number; title: string; stage: string; status: string }>('/stories', { raw_text, title, video_target }),
  stage: (id: number) => call<StageView>(`/stories/${id}/stage`),
  editRaw: (id: number, patch: { raw_text?: string; title?: string }) =>
    put<Story>(`/stories/${id}/raw`, patch),
  resplit: (id: number) => post<{ queued: Job[] }>(`/stories/${id}/split`),
  mergeShots: (shot_ids: number[]) =>
    post<{ group_tag: string; shot_ids: number[] }>('/shots/merge', { shot_ids }),
  unmergeShots: (shot_ids: number[]) =>
    post<{ changed: number }>('/shots/unmerge', { shot_ids }),
  start: (id: number) => post<{ jobs: number[] }>(`/stories/${id}/start`),
  advance: (id: number, force = false) => post<{ stage: string; jobs: number[] }>(`/stories/${id}/advance`, { force }),
  regress: (id: number) => post<{ stage: string }>(`/stories/${id}/regress`),
  cancel: (id: number) => post<{ canceled: number }>(`/stories/${id}/cancel`),
  queue: () => call<QueueView>('/queue'),

  editCharacter: (id: number, patch: Record<string, unknown>) => put<Character>(`/characters/${id}`, patch),
  editScene: (id: number, patch: Record<string, unknown>) => put<Scene>(`/scenes/${id}`, patch),
  editShot: (id: number, patch: Record<string, unknown>) => put<Shot>(`/shots/${id}/edit`, patch),
  regenCharacter: (id: number, note?: string) => post(`/characters/${id}/regenerate`, { note }),
  regenScene: (id: number, note?: string) => post(`/scenes/${id}/regenerate`, { note }),
  regenShot: (id: number, note?: string) => post(`/shots/${id}/regenerate`, { note }),
  regenAudio: (id: number) => post(`/shots/${id}/audio/regenerate`),
  renderClips: (storyId: number) => post(`/stories/${storyId}/render`),

  listVoices: () => call<{ volcano: VoiceInfo[]; custom: VoiceInfo[] }>('/voices'),
  previewVoice: (voiceType: string, text?: string) =>
    post<{ url: string; media_url: string; duration_sec: number; voice_type: string; voice_name: string }>(
      '/voices/preview', { voice_type: voiceType, text }),
  cloneVoice: (formData: FormData) =>
    call<{ voice_id: string; voice_name: string }>('/voices/clone', {
      method: 'POST', body: formData, headers: {} }),

  reviewAsset: (assetId: number, passed: boolean, note?: string) =>
    post<{ review_status: string }>(`/assets/${assetId}/review`, { passed, note }),
  useAsset: (assetId: number) => post<{ version: number }>(`/assets/${assetId}/use`),

  /* ---- 画布（生成/选版在原画布独立窗口，这里只同步摘要与口型节点） ---- */
  canvas: (storyId: number) => call<CanvasView>(`/stories/${storyId}/canvas`),
  syncCanvas: (storyId: number) =>
    post<{ sync: Record<string, unknown>; pulled: Record<string, number>; editor: CanvasView['editor'] }>(
      `/stories/${storyId}/canvas/sync`),
  createTalkNode: (nodeId: number, shotId: number) =>
    post<{ node_id: number; node_key: string; status: string }>(`/canvas/nodes/${nodeId}/talk`, { shot_id: shotId }),
  retryNode: (nodeId: number) => post<{ node_id: number }>(`/canvas/nodes/${nodeId}/retry`),
  deleteNode: (nodeId: number) => call<{ deleted: number }>(`/canvas/nodes/${nodeId}`, { method: 'DELETE' }),

  talkTasks: (storyId?: number) => call<{ tasks: TalkTask[] }>(`/talk-tasks${storyId ? `?story_id=${storyId}` : ''}`),
  skipTask: (taskNo: string, error?: string) => post<TalkTask>(`/talk-tasks/${taskNo}/skip`, { error }),

  exportStory: (id: number) => post<Record<string, unknown>>(`/stories/${id}/export`),
  materials: (id: number) => call<Materials>(`/stories/${id}/materials`),
};

/** 素材地址优先用 asset-store，回退 pipeline 本地 /media 直出。 */
export function srcOf(a: { url: string | null; media_url: string | null } | null): string {
  if (!a) return '';
  return a.url || a.media_url || '';
}
