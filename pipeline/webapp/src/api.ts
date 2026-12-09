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

/** 提示词三层：元提示词 → 中/英提示词 → 图片；三层都可改 */
export type PromptData = { meta?: string; zh?: string; en?: string };
export type PromptKind = 'character' | 'scene' | 'shot';
export type PromptMode = 'single' | 'fusion';

/** 镜头参考图（人工列表或默认角色+场景） */
export type RefItem = {
  asset_id: number;
  kind: 'character' | 'scene' | 'shot';
  label: string;
  version?: number;
  url?: string | null;
  media_url?: string | null;
};

export type RefCandidateCell = RefItem & {
  caption: string;
  source_shot_id?: string;
  sequence?: number;
  is_main?: boolean;
  width?: number | null;
  height?: number | null;
};

export type RefCandidates = {
  shot_id: string;
  customized: boolean;
  selected: number[];
  characters: RefCandidateCell[];
  scenes: RefCandidateCell[];
  shots: RefCandidateCell[];
};

export type MainCandidates = {
  shot_id: string;
  current: number | null;
  own: { asset_id: number; version: number; caption: string; is_current: boolean; url?: string | null; media_url?: string | null; width?: number | null; height?: number | null }[];
  others: {
    asset_id: number; version: number; source_shot_id: string; sequence: number;
    caption: string; shared: boolean; is_current: boolean; url?: string | null; media_url?: string | null;
    width?: number | null; height?: number | null;
  }[];
};

export type VoiceInfo = {
  voice_type: string;
  name: string;
  gender: string;
  language?: string;
  voice_id?: string;
  resource_id?: string;
  description?: string;
  age_group?: string;
  model?: string;
  scene?: string;
};

/** 音色多条件检索（透传 video-cutter 音色库） */
export type VoiceSearch = {
  keyword?: string;
  gender?: string;
  language?: string;
  age_group?: string;
  model?: string;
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
  portrait_prompt: PromptData;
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
  background_prompt: PromptData;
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

/** 镜头的一条历史成片（CLIP 版本） */
export type TalkVideo = {
  id: number;
  version: number;
  url: string | null;
  media_url: string | null;
  duration_sec: number | null;
  spec: string;
  task_no: string;
  source_asset_id: number | null;
  source_label: string;
  is_current: boolean;
  created_at: string | null;
};

export type TalkVideos = { shot_id: string; current: number | null; items: TalkVideo[] };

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
  abandoned: boolean;
  prompt_mode: PromptMode | string;
  needs_talking: boolean;
  /** 融合图提示词三层 */
  image_prompt: PromptData;
  /** 人工选的生成尺寸（WxH）；空串=全局默认 */
  gen_size: string;
  /** 当前生效的参考图（默认角色+场景或人工列表） */
  refs_effective: RefItem[];
  /** 主图共享自其他分镜时的来源 */
  main_shared: { from_shot_id: string; from_sequence: number } | null;
  /** 当前主图（复用 current_asset_id）与全部版本 */
  fusion_asset: Asset | null;
  fusion_versions: Asset[];
  /** 参考图：角色定妆图 + 场景空镜图 */
  refs: { character?: Asset | null; scene?: Asset | null };
  audio_url: string | null;
  audio_duration_sec: number | null;
  duration_sec: number | null;
  estimated_duration: number | null;
  clip_asset: Asset | null;
  talk_task: TalkTask | null;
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
  regenShot: (id: number, note?: string, size?: string) => post(`/shots/${id}/regenerate`, { note, size }),
  regenAudio: (id: number) => post(`/shots/${id}/audio/regenerate`),
  renderClips: (storyId: number) => post(`/stories/${storyId}/render`),

  /* ---- 提示词三层（元提示词 → 中/英 → 图片） ---- */
  savePrompt: (kind: PromptKind, id: number, patch: PromptData & { size?: string }) =>
    put<PromptData>(`/${kind}s/${id}/prompt`, patch),
  genPrompt: (kind: PromptKind, id: number, meta?: string) =>
    post<PromptData>(`/${kind}s/${id}/prompt/generate`, { meta }),
  translatePrompt: (kind: PromptKind, id: number, payload: { meta?: string; zh: string }) =>
    post<PromptData>(`/${kind}s/${id}/prompt/translate`, payload),
  optimizePrompt: (kind: PromptKind, id: number, payload: { meta?: string; zh?: string; en?: string; basis?: 'zh' | 'en' }) =>
    post<PromptData>(`/${kind}s/${id}/prompt/optimize`, payload),

  /* ---- 分镜生成（v5.7：单镜头 / 参考图 / 主图 / 放弃制作） ---- */
  saveShotRefs: (id: number, payload: { asset_ids?: number[]; reset?: boolean }) =>
    put<Shot>(`/shots/${id}/refs`, payload),
  refCandidates: (id: number) => call<RefCandidates>(`/shots/${id}/ref-candidates`),
  mainCandidates: (id: number) => call<MainCandidates>(`/shots/${id}/main-candidates`),
  setShotMain: (id: number, assetId: number) => post<Shot>(`/shots/${id}/main`, { asset_id: assetId }),
  deleteShotVersions: (id: number, assetIds: number[]) =>
    post<{ shot_id: string; deleted: number[] }>(`/shots/${id}/versions/delete`, { asset_ids: assetIds }),
  upscaleShotVersion: (id: number, assetId: number, scale = 4) =>
    post<{ shot_id: string; asset_id: number; version: number; from_version: number; size: string; model: string }>(
      `/shots/${id}/versions/upscale`, { asset_id: assetId, scale },
    ),
  upscaleAsset: (assetId: number, scale = 4) =>
    post<{ asset_id: number; kind: 'CHARACTER' | 'SCENE' | 'BOARD'; version: number; from_version: number; size: string; model: string }>(
      `/assets/${assetId}/upscale`, { scale },
    ),
  cropShotVersion: (id: number, assetId: number, box: Box) =>
    post<{ shot_id: string; asset_id: number; version: number; from_version: number; size: string }>(
      `/shots/${id}/versions/crop`, { asset_id: assetId, box },
    ),
  cropAsset: (assetId: number, box: Box) =>
    post<{ asset_id: number; kind: 'CHARACTER' | 'SCENE' | 'BOARD'; version: number; from_version: number; size: string }>(
      `/assets/${assetId}/crop`, { box },
    ),
  abandonShot: (id: number, abandoned: boolean) => post<Shot>(`/shots/${id}/abandon`, { abandoned }),
  talkVideos: (shotId: number) => call<TalkVideos>(`/shots/${shotId}/talk-videos`),
  adoptTalkVideo: (shotId: number, assetId: number) =>
    post<{ shot_id: string; asset_id: number; version: number }>(`/shots/${shotId}/talk-videos/adopt`, { asset_id: assetId }),
  deleteTalkVideos: (shotId: number, assetIds: number[]) =>
    post<{ shot_id: string; deleted: number[] }>(`/shots/${shotId}/talk-videos/delete`, { asset_ids: assetIds }),
  promptDraft: (id: number, payload: { zh?: string }) =>
    post<PromptData>(`/shots/${id}/prompt/draft`, payload),
  compose: (storyId: number) => post<{ queued: Job[] }>(`/stories/${storyId}/compose`),
  cancelJob: (jobId: number) => post<Job>(`/jobs/${jobId}/cancel`),

  /* ---- 融合图 / 口型（v5.6：不依赖画布） ---- */
  generateBoards: (storyId: number) =>
    post<{ queued: Job[] }>(`/stories/${storyId}/boards/generate`),
  submitShotTalk: (shotId: number) => post<TalkTask>(`/shots/${shotId}/talk`),

  listVoices: (q?: VoiceSearch) => {
    const qs = q
      ? Object.entries(q).filter(([, v]) => v && String(v).trim()).map(([k, v]) => `${k}=${encodeURIComponent(String(v).trim())}`).join('&')
      : '';
    return call<{ volcano: VoiceInfo[]; custom: VoiceInfo[]; total?: number; error?: string }>(`/voices${qs ? `?${qs}` : ''}`);
  },
  previewVoice: (voiceType: string, text?: string) =>
    post<{ url: string; media_url: string; duration_sec: number; voice_type: string; voice_name: string }>(
      '/voices/preview', { voice_type: voiceType, text }),
  cloneVoice: (formData: FormData) =>
    call<{ voice_id: string; voice_name: string }>('/voices/clone', {
      method: 'POST', body: formData, headers: {} }),

  reviewAsset: (assetId: number, passed: boolean, note?: string) =>
    post<{ review_status: string }>(`/assets/${assetId}/review`, { passed, note }),
  useAsset: (assetId: number) => post<{ version: number }>(`/assets/${assetId}/use`),

  /* ---- 画布（已下线，仅保留口型任务查询） ---- */
  talkTasks: (storyId?: number) => call<{ tasks: TalkTask[] }>(`/talk-tasks${storyId ? `?story_id=${storyId}` : ''}`),
  skipTask: (taskNo: string, error?: string) => post<TalkTask>(`/talk-tasks/${taskNo}/skip`, { error }),

  exportStory: (id: number) => post<Record<string, unknown>>(`/stories/${id}/export`),
  materials: (id: number) => call<Materials>(`/stories/${id}/materials`),
};

/** 素材地址优先用 asset-store，回退 pipeline 本地 /media 直出。 */
export function srcOf(a: { url?: string | null; media_url?: string | null } | null): string {
  if (!a) return '';
  return a.url || a.media_url || '';
}
