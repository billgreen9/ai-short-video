import { create } from 'zustand';

import { IMAGE_DEFAULT_SIZE, IMAGE_RATIOS, IMAGE_SIZES } from '../lib/imageSizes';

export type SettingsScope = 'image' | 'video' | 'llm';

export interface GlobalSettings {
  imageModel: string;
  imageRatio: string;
  imageSize: string;
  imageLlmModel: string;
  videoEngine: string;
  videoRatio: string;
  videoResolution: string;
  videoDuration: number;
  videoLlmModel: string;
}

export const IMAGE_MODEL_OPTIONS = [
  { value: 'flux', label: 'Flux 本地' },
  { value: 'qwen-image2.1', label: 'Qwen Image 2.1 本地' },
  { value: 'minimax_h3', label: 'MiniMax H3 Image' },
  { value: 'volcano', label: '火山 Seedream' },
];

export const VIDEO_ENGINE_OPTIONS = [
  { value: 'volcano', label: '火山方舟 Seedance' },
  { value: 'minimax_h3', label: 'MiniMax H3' },
  { value: 'ffmpeg', label: 'ffmpeg 本地' },
];

export const VIDEO_RATIOS = ['21:9', '16:9', '4:3', '1:1', '3:4', '9:16'];

export const VIDEO_RESOLUTIONS: Record<string, string[]> = {
  minimax_h3: ['768P', '2K'],
  volcano: ['480P', '720P', '1080P'],
  ffmpeg: ['480P', '720P', '1080P'],
};

// 与后端 ARK_PROMPT_MODEL 默认值保持一致；可改成方舟控制台的模型 ID 或 Endpoint ID
export const DEFAULT_LLM_MODEL = 'doubao-seed-2-1-pro-260915';

export const DEFAULT_SETTINGS: GlobalSettings = {
  imageModel: 'flux',
  imageRatio: '16:9',
  imageSize: '854x480',
  imageLlmModel: DEFAULT_LLM_MODEL,
  videoEngine: 'ffmpeg',
  videoRatio: '9:16',
  videoResolution: '480P',
  videoDuration: 5,
  videoLlmModel: DEFAULT_LLM_MODEL,
};

const STORAGE_KEY = 'sv.settings';

function sanitizeModel(value: unknown): string {
  const text = String(value ?? '').trim();
  if (!text || text.length > 120) return DEFAULT_LLM_MODEL;
  return text;
}

function sanitize(raw: Partial<GlobalSettings> | null | undefined): GlobalSettings {
  const next = { ...DEFAULT_SETTINGS, ...(raw ?? {}) } as GlobalSettings;
  if (!IMAGE_MODEL_OPTIONS.some((option) => option.value === next.imageModel)) {
    next.imageModel = DEFAULT_SETTINGS.imageModel;
  }
  if (!IMAGE_RATIOS.includes(next.imageRatio)) next.imageRatio = DEFAULT_SETTINGS.imageRatio;
  if (!(IMAGE_SIZES[next.imageRatio] ?? []).includes(next.imageSize)) {
    next.imageSize = IMAGE_DEFAULT_SIZE[next.imageRatio] ?? DEFAULT_SETTINGS.imageSize;
  }
  next.imageLlmModel = sanitizeModel(next.imageLlmModel);
  if (!VIDEO_ENGINE_OPTIONS.some((option) => option.value === next.videoEngine)) {
    next.videoEngine = DEFAULT_SETTINGS.videoEngine;
  }
  if (!VIDEO_RATIOS.includes(next.videoRatio)) next.videoRatio = DEFAULT_SETTINGS.videoRatio;
  const resolutions = VIDEO_RESOLUTIONS[next.videoEngine] ?? VIDEO_RESOLUTIONS.ffmpeg;
  if (!resolutions.includes(next.videoResolution)) {
    next.videoResolution = resolutions[0];
  }
  const duration = Math.round(Number(next.videoDuration));
  next.videoDuration = Number.isFinite(duration)
    ? Math.min(30, Math.max(1, duration))
    : DEFAULT_SETTINGS.videoDuration;
  next.videoLlmModel = sanitizeModel(next.videoLlmModel);
  return next;
}

function load(): GlobalSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return sanitize(raw ? (JSON.parse(raw) as Partial<GlobalSettings>) : null);
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

function persist(settings: GlobalSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // 隐私模式下 localStorage 不可用时静默忽略
  }
}

function pick(state: GlobalSettings): GlobalSettings {
  return {
    imageModel: state.imageModel,
    imageRatio: state.imageRatio,
    imageSize: state.imageSize,
    imageLlmModel: state.imageLlmModel,
    videoEngine: state.videoEngine,
    videoRatio: state.videoRatio,
    videoResolution: state.videoResolution,
    videoDuration: state.videoDuration,
    videoLlmModel: state.videoLlmModel,
  };
}

interface SettingsState extends GlobalSettings {
  setSetting: (key: keyof GlobalSettings, value: string | number) => void;
  reset: (scope: SettingsScope) => void;
}

export const useSettingsStore = create<SettingsState>()((set, get) => ({
  ...load(),
  setSetting: (key, value) => {
    const next = sanitize({ ...pick(get()), [key]: value });
    persist(next);
    set(next);
  },
  reset: (scope) => {
    const current = pick(get());
    const next = { ...current };
    if (scope === 'image') {
      next.imageModel = DEFAULT_SETTINGS.imageModel;
      next.imageRatio = DEFAULT_SETTINGS.imageRatio;
      next.imageSize = DEFAULT_SETTINGS.imageSize;
    } else if (scope === 'video') {
      next.videoEngine = DEFAULT_SETTINGS.videoEngine;
      next.videoRatio = DEFAULT_SETTINGS.videoRatio;
      next.videoResolution = DEFAULT_SETTINGS.videoResolution;
      next.videoDuration = DEFAULT_SETTINGS.videoDuration;
    } else {
      next.imageLlmModel = DEFAULT_SETTINGS.imageLlmModel;
      next.videoLlmModel = DEFAULT_SETTINGS.videoLlmModel;
    }
    persist(next);
    set(next);
  },
}));
