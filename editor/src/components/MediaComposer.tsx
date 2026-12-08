import { useInternalNode, useViewport } from '@xyflow/react';
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type ClipboardEvent as ReactClipboardEvent,
  type DragEvent as ReactDragEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';

import { IMAGE_DEFAULT_SIZE, IMAGE_SIZES, formatImageSize } from '../lib/imageSizes';
import * as api from '../lib/api';
import type { MentionRef } from '../lib/types';
import { useEditorStore } from '../store/editorStore';
import {
  IconArrowUp,
  IconAt,
  IconChevronDown,
  IconCursor,
  IconFolder,
  IconImage,
  IconPlus,
  IconStop,
  IconText,
  IconUpload,
  IconVideoBox,
  IconX,
} from './icons';
import { SafeImage } from './SafeImage';

const STATUS_LABEL: Record<string, string> = {
  idle: '待生成',
  pending: '排队中',
  running: '生成中',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
};

/** 生成参数里部分取值是英文标识，下拉里显示成中文 */
const OPTION_LABELS: Record<string, string> = {
  zoom_in: '推近',
  zoom_out: '拉远',
  pan_left: '左移',
  pan_right: '右移',
  pan_up: '上移',
  pan_down: '下移',
  flux: 'Flux 本地',
  volcano: '火山方舟',
  minimax_h3: 'MiniMax H3',
  ffmpeg: 'ffmpeg',
  'qwen-image2.1': 'Qwen Image 2.1',
};

function optionLabel(option: string | number) {
  return OPTION_LABELS[String(option)] ?? String(option);
}

// 图片模型名称比视频引擎更具体，单独列一份
const IMAGE_MODEL_LABELS: Record<string, string> = {
  flux: 'Flux 本地',
  'qwen-image2.1': 'Qwen Image 2.1 本地',
  minimax_h3: 'MiniMax H3 Image',
  volcano: '火山 Seedream',
};

// 各模型参考图上限：视频按引擎，图片按模型
const VIDEO_REF_LIMIT: Record<string, number> = {
  minimax_h3: 2,
  volcano: 1,
  ffmpeg: 1,
};
const IMAGE_REF_LIMIT: Record<string, number> = {
  'qwen-image2.1': 1,
  minimax_h3: 16,
  volcano: 10,
};

/** 面板半宽 + 留白，用于把面板限制在窗口内 */
const COMPOSER_HALF = 364;

interface MentionOption {
  key: string;
  kind: 'text' | 'image';
  nodeId: string;
  title: string;
  sub?: string;
  url?: string;
  expandable?: boolean;
}

export function MediaComposer() {
  const composerFor = useEditorStore((state) => state.composerFor);
  const nodes = useEditorStore((state) => state.nodes);
  const edges = useEditorStore((state) => state.edges);
  const specs = useEditorStore((state) => state.specs);
  const runs = useEditorStore((state) => state.runs);
  const histories = useEditorStore((state) => state.histories);
  const updateNodeData = useEditorStore((state) => state.updateNodeData);
  const requestRunNode = useEditorStore((state) => state.requestRunNode);
  const cancelRun = useEditorStore((state) => state.cancelRun);
  const closeComposer = useEditorStore((state) => state.closeComposer);
  const attachReference = useEditorStore((state) => state.attachReference);
  const removeEdge = useEditorStore((state) => state.removeEdge);
  const onNodesChange = useEditorStore((state) => state.onNodesChange);
  const openAssetPicker = useEditorStore((state) => state.openAssetPicker);
  const startPickSource = useEditorStore((state) => state.startPickSource);
  const loadHistory = useEditorStore((state) => state.loadHistory);
  const setToast = useEditorStore((state) => state.setToast);

  const fileRef = useRef<HTMLInputElement>(null);
  const promptRef = useRef<HTMLTextAreaElement>(null);
  const dragRef = useRef<{ startX: number; startY: number; baseX: number; baseY: number } | null>(
    null,
  );
  const [dragging, setDragging] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const settingsRef = useRef<HTMLDivElement>(null);
  const [refMenuOpen, setRefMenuOpen] = useState(false);
  const [refTip, setRefTip] = useState(false);
  const refTipTimer = useRef<number | undefined>(undefined);
  const refMenuRef = useRef<HTMLDivElement>(null);
  const refAddRef = useRef<HTMLButtonElement>(null);
  const [refsDragOver, setRefsDragOver] = useState(false);
  // @ 主体选择面板：at = 触发它的 @ 在输入框中的位置
  const [mentionAt, setMentionAt] = useState<number | null>(null);
  const [mentionQuery, setMentionQuery] = useState('');
  const [mentionIndex, setMentionIndex] = useState(0);
  const [mentionLevel, setMentionLevel] = useState<{ nodeId: string; title: string } | null>(
    null,
  );
  const internalNode = useInternalNode(composerFor ?? '');
  const viewport = useViewport();

  // 双语提示词：中文(promptZh)是编辑源，英文(prompt)由保存时自动翻译生成
  const [langPref, setLangPref] = useState<'zh' | 'en' | null>(null);

  useEffect(() => {
    setSettingsOpen(false);
    setRefMenuOpen(false);
    setRefTip(false);
    setRefsDragOver(false);
    setMentionAt(null);
    setMentionLevel(null);
    setLangPref(null);
  }, [composerFor]);

  useEffect(() => () => window.clearTimeout(refTipTimer.current), []);

  // 查询词或层级的切换都要把高亮重置到第一项
  useEffect(() => {
    setMentionIndex(0);
  }, [mentionQuery, mentionLevel?.nodeId]);

  const showRefTip = () => {
    setRefTip(true);
    window.clearTimeout(refTipTimer.current);
    refTipTimer.current = window.setTimeout(() => setRefTip(false), 2600);
  };

  useEffect(() => {
    if (!refMenuOpen) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement;
      if (refMenuRef.current?.contains(target)) return;
      if (refAddRef.current?.contains(target)) return;
      setRefMenuOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [refMenuOpen]);

  useEffect(() => {
    if (!settingsOpen) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement;
      if (settingsRef.current?.contains(target)) return;
      if (target.closest('.model-chip, .param-chip')) return;
      setSettingsOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [settingsOpen]);

  const node = nodes.find((item) => item.id === composerFor);
  if (!node || (node.data.kind !== 'image_gen' && node.data.kind !== 'video_gen')) {
    return null;
  }

  const spec = specs.find((item) => item.type === node.data.kind);
  if (!spec) return null;

  const id = node.id;
  const run = runs[id];
  const status = run?.status ?? 'idle';
  const busy = status === 'pending' || status === 'running';
  const isVideo = node.data.kind === 'video_gen';

  const promptText = node.data.prompt ?? '';
  const promptZhText = node.data.promptZh ?? '';
  const hasZh = /[\u4e00-\u9fff\u3400-\u4dbf]/.test(promptZhText);
  const hasPrompt = Boolean(promptText.trim() || promptZhText.trim());
  // 历史节点的中文可能落在英文层（prompt 含中文、promptZh 为空）：默认进中文视图并载入原文，
  // 打开不写库，首次编辑才写 promptZh（读取回退，见 agreed A-01）
  const legacyZhInPrompt =
    !promptZhText.trim() && /[\u4e00-\u9fff\u3400-\u4dbf]/.test(promptText);
  // 只在中文视图编辑，英文视图只读展示；切换视图不调翻译（省钱）。
  // 默认：有中文编辑稿（含读取回退）进中文；只有英文或空节点时，有英文先看英文、空节点直接进中文编辑
  const zhView =
    (langPref ?? (promptZhText.trim() || legacyZhInPrompt ? 'zh' : promptText.trim() ? 'en' : 'zh')) ===
    'zh';
  const activePrompt = zhView ? promptZhText || (legacyZhInPrompt ? promptText : '') : promptText;
  // flux 出图只认英文；其他支持中文的模型直接用中文
  const needsEnglish = isVideo
    ? String(node.data.params?.engine ?? '') === 'flux'
    : String(node.data.params?.model ?? 'flux') === 'flux';

  const togglePromptLang = () => setLangPref(zhView ? 'en' : 'zh');

  const sameKindIndex =
    nodes
      .filter((item) => item.data.kind === node.data.kind)
      .findIndex((item) => item.id === id) + 1;
  const title = (node.data.title ?? '').trim() || `${spec.label} ${sameKindIndex}`;

  // 面板紧贴在节点卡片下方，随画布平移/缩放
  const position = internalNode?.position ?? node.position;
  const nodeWidth = internalNode?.measured?.width ?? 285;
  const nodeHeight = internalNode?.measured?.height ?? 520;
  const anchorX = viewport.x + (position.x + nodeWidth / 2) * viewport.zoom;
  const anchorY = viewport.y + (position.y + nodeHeight) * viewport.zoom + 10;
  const left = Math.min(
    Math.max(anchorX, COMPOSER_HALF),
    Math.max(COMPOSER_HALF, window.innerWidth - COMPOSER_HALF),
  );

  const inEdges = edges.filter((edge) => edge.target === id);
  const sourceKindOf = (edge: { source: string }) =>
    nodes.find((item) => item.id === edge.source)?.data.kind;
  const textEdge = inEdges.find((edge) => sourceKindOf(edge) === 'text');
  const textSrc = textEdge ? nodes.find((item) => item.id === textEdge.source) : undefined;
  const imageEdges = inEdges.filter((edge) =>
    ['image_asset', 'image_gen'].includes(sourceKindOf(edge) ?? ''),
  );
  const dataRefs = node.data.refUrls ?? [];
  const refChips = [
    ...imageEdges.map((edge) => {
      const src = nodes.find((item) => item.id === edge.source);
      const url = src ? runs[src.id]?.output?.url ?? src.data.assetUrl : undefined;
      return { key: edge.id, url, edgeId: edge.id as string | null, refIndex: -1 };
    }),
    ...dataRefs.map((url, index) => ({ key: `${index}-${url}`, url, edgeId: null, refIndex: index })),
  ];
  const refTotal = imageEdges.length + dataRefs.length;

  const removeRefUrl = (index: number) => {
    updateNodeData(id, { refUrls: dataRefs.filter((_, i) => i !== index) });
  };

  const setParam = (key: string, value: string | number) => {
    updateNodeData(id, { params: { ...node.data.params, [key]: value } });
  };

  const engine = String(node.data.params?.engine ?? 'ffmpeg');

  // 图片节点的参数面板：模型 / 画面比例 / 尺寸
  const ratioParam = spec.params.find((param) => param.key === 'ratio');
  const modelParam = spec.params.find((param) => param.key === 'model');
  const engineParam = spec.params.find((param) => param.key === 'engine');
  const ratio = String(node.data.params?.ratio ?? ratioParam?.default ?? '16:9');
  const imageSizeOptions = IMAGE_SIZES[ratio] ?? [];
  const savedImageSize = String(node.data.params?.size ?? '');
  const imageSize = imageSizeOptions.includes(savedImageSize)
    ? savedImageSize
    : IMAGE_DEFAULT_SIZE[ratio] ?? '854x480';
  const model = String(node.data.params?.model ?? modelParam?.default ?? 'flux');

  // 视频节点：大模型引擎（火山/Flux）走豆包式面板，ffmpeg 保持下拉
  const isModelEngine = isVideo && engine !== 'ffmpeg';
  const videoRatioParam = spec.params.find((param) => param.key === 'ratio');
  const videoResolutionParam = spec.params.find((param) => param.key === 'resolution');
  // 旧版节点只存了 size（3 档像素尺寸），换算成对应比例
  const legacyRatio: Record<string, string> = {
    '768x1344': '9:16',
    '1344x768': '16:9',
    '1024x1024': '1:1',
  };
  const videoRatio = String(
    node.data.params?.ratio ??
      legacyRatio[String(node.data.params?.size ?? '')] ??
      videoRatioParam?.default ??
      '9:16',
  );
  const videoResolution = String(
    node.data.params?.resolution ?? videoResolutionParam?.default ?? '480P',
  );
  // 分辨率档对应的 9:16 像素尺寸，用于面板里标注
  const VIDEO_9_16_SIZES: Record<string, string> = {
    '480P': '480×854',
    '720P': '720×1280',
    '1080P': '1080×1920',
  };
  const videoDuration = Number(node.data.params?.duration ?? 5);

  // ---- 各模型/引擎的真实能力边界：参考图数量、时长、分辨率 ----
  const refLimit = isVideo
    ? VIDEO_REF_LIMIT[engine] ?? 1
    : IMAGE_REF_LIMIT[model] ?? Number.POSITIVE_INFINITY;
  const refAtLimit = refTotal >= refLimit;
  let refLimitReason = '';
  if (isVideo) {
    if (engine === 'minimax_h3') refLimitReason = 'MiniMax H3 最多 2 张参考图（首帧 / 尾帧）';
    else if (engine === 'volcano') refLimitReason = '火山引擎仅使用 1 张参考图（首帧）';
    else if (engine === 'ffmpeg') refLimitReason = 'ffmpeg 引擎仅使用 1 张参考图';
  } else if (model === 'qwen-image2.1') {
    refLimitReason = 'Qwen Image 2.1 仅支持 1 张参考图，切换 Flux 可上传多张';
  } else if (model === 'minimax_h3') {
    refLimitReason = 'MiniMax H3 Image 最多支持 16 张参考图';
  } else if (model === 'volcano') {
    refLimitReason = '火山 Seedream 最多支持 10 张参考图';
  }

  const refRoleOf = (index: number): string => {
    if (isVideo) {
      if (engine === 'minimax_h3') return ['首帧', '尾帧'][index] ?? '超出';
      return index === 0 ? (engine === 'ffmpeg' ? '源图' : '首帧') : '不使用';
    }
    if (model === 'qwen-image2.1') return index === 0 ? '' : '不使用';
    return refTotal > 1 ? `image ${index + 1}` : '';
  };

  const MINIMAX_RESOLUTIONS = ['768P', '2K'];
  const VOLCANO_RESOLUTIONS = ['480P', '720P', '1080P'];
  const minimax = isVideo && engine === 'minimax_h3';
  // 画布里旧参数（480P/720P/1080P）对 H3 不是有效档位，展示为实际提交的 768P
  const shownResolution = minimax && !MINIMAX_RESOLUTIONS.includes(videoResolution)
    ? '768P'
    : isVideo && engine === 'volcano' && !VOLCANO_RESOLUTIONS.includes(videoResolution)
      ? videoResolution === '2K'
        ? '1080P'
        : '720P'
      : videoResolution;
  const resolutionOptions = (videoResolutionParam?.options ?? []).filter((value) => {
    const key = String(value);
    if (!isVideo) return true;
    if (minimax) return MINIMAX_RESOLUTIONS.includes(key);
    if (engine === 'volcano') return VOLCANO_RESOLUTIONS.includes(key);
    return true;
  });
  const shownDuration = minimax ? Math.min(15, Math.max(4, Math.round(videoDuration))) : videoDuration;
  const durationRange = minimax ? { min: 4, max: 15 } : { min: 3, max: 10 };
  // Seedance 参考图场景不支持 1080p
  const volcano1080Blocked = isVideo && engine === 'volcano' && refTotal > 0 && shownResolution === '1080P';
  const blockReason = !isVideo
    ? model === 'minimax_h3' && refTotal > 16
      ? 'MiniMax H3 Image 最多 16 张参考图，请先移除多余的图片'
      : model === 'volcano' && refTotal > 10
        ? '火山 Seedream 最多 10 张参考图，请先移除多余的图片'
        : ''
    : engine === 'ffmpeg' && refTotal === 0
      ? 'ffmpeg 引擎需要 1 张图片输入'
      : minimax && refTotal > 2
        ? 'MiniMax H3 最多 2 张参考图，请先移除多余的图片'
        : volcano1080Blocked
          ? '火山参考图场景不支持 1080P，请改选 720P 或 480P'
          : '';

  // ---- @ 主体引用 ----
  const mentions = node.data.mentions ?? [];
  const nameOf = (target: { id: string; data: { kind: string; title?: string } }) => {
    const targetSpec = specs.find((item) => item.type === target.data.kind);
    const index =
      nodes.filter((item) => item.data.kind === target.data.kind).findIndex((item) => item.id === target.id) +
      1;
    return (target.data.title ?? '').trim() || `${targetSpec?.label ?? target.data.kind} ${index}`;
  };

  const mentionActive = mentionAt !== null;
  const queryText = mentionQuery.trim().toLowerCase();
  const textOptions: MentionOption[] = nodes
    .filter((item) => item.data.kind === 'text' || item.data.kind === 'note')
    .map((item) => ({
      key: `t:${item.id}`,
      kind: 'text' as const,
      nodeId: item.id,
      title: nameOf(item),
      sub: (item.data.prompt ?? '').trim().slice(0, 42),
    }))
    .filter(
      (option) =>
        !queryText || `${option.title} ${option.sub ?? ''}`.toLowerCase().includes(queryText),
    );
  const imageOptions: MentionOption[] = nodes
    .map((item): MentionOption | null => {
      if (!['image_asset', 'image_gen'].includes(item.data.kind)) return null;
      const url = runs[item.id]?.output?.url ?? item.data.assetUrl;
      if (!url) return null;
      return {
        key: `i:${item.id}`,
        kind: 'image',
        nodeId: item.id,
        title: nameOf(item),
        url,
        expandable: item.data.kind === 'image_gen' && (runs[item.id]?.historyCount ?? 0) >= 2,
      };
    })
    .filter((option): option is MentionOption => Boolean(option))
    .filter((option) => !queryText || option.title.toLowerCase().includes(queryText));
  const versionOptions: MentionOption[] = mentionLevel
    ? (histories[mentionLevel.nodeId] ?? [])
        .map((item, index) => ({
          key: `v:${item.run_id}`,
          kind: 'image' as const,
          nodeId: mentionLevel.nodeId,
          title: `${mentionLevel.title} · 版本 ${index + 1}`,
          url: item.output?.url,
        }))
        .filter((option) => Boolean(option.url))
    : [];
  const activeOptions = mentionLevel ? versionOptions : [...textOptions, ...imageOptions];

  const spliceMentionText = (value: string) => {
    if (mentionAt === null) return value;
    const caret = promptRef.current?.selectionStart ?? value.length;
    return value.slice(0, mentionAt) + value.slice(caret);
  };

  const addMention = (option: MentionOption) => {
    if (option.kind === 'image') {
      if (!option.url) return;
      const already =
        (node.data.refUrls ?? []).includes(option.url) ||
        mentions.some((item) => item.kind === 'image' && item.url === option.url);
      if (!already && refTotal >= refLimit) {
        setRefMenuOpen(false);
        showRefTip();
        return;
      }
      const nextMentions = mentions.filter(
        (item) => !(item.kind === 'image' && item.url === option.url),
      );
      const next: MentionRef = {
        nodeId: option.nodeId,
        kind: 'image',
        title: option.title,
        url: option.url,
      };
      const nextText = spliceMentionText(activePrompt);
      updateNodeData(id, {
        ...(zhView ? { promptZh: nextText } : { prompt: nextText }),
        ...(already ? {} : { refUrls: [...(node.data.refUrls ?? []), option.url] }),
        mentions: [...nextMentions, next],
      });
    } else {
      const nextMentions = mentions.filter(
        (item) => !(item.kind === 'text' && item.nodeId === option.nodeId),
      );
      const nextText = spliceMentionText(activePrompt);
      updateNodeData(id, {
        ...(zhView ? { promptZh: nextText } : { prompt: nextText }),
        mentions: [
          ...nextMentions,
          { nodeId: option.nodeId, kind: 'text', title: option.title },
        ],
      });
    }
    setMentionAt(null);
    setMentionQuery('');
    setMentionLevel(null);
    requestAnimationFrame(() => promptRef.current?.focus());
  };

  const chooseMention = (option: MentionOption) => {
    if (!mentionLevel && option.expandable) {
      setMentionLevel({ nodeId: option.nodeId, title: option.title });
      setMentionIndex(0);
      void loadHistory(option.nodeId);
      return;
    }
    addMention(option);
  };

  const removeMention = (index: number) => {
    const target = mentions[index];
    if (!target) return;
    const nextMentions = mentions.filter((_, i) => i !== index);
    const stillUsed =
      target.kind === 'image' &&
      nextMentions.some((item) => item.kind === 'image' && item.url === target.url);
    updateNodeData(id, {
      mentions: nextMentions,
      ...(target.kind === 'image' && target.url && !stillUsed
        ? { refUrls: (node.data.refUrls ?? []).filter((url) => url !== target.url) }
        : {}),
    });
  };

  const handlePromptChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const value = event.target.value;
    updateNodeData(id, zhView ? { promptZh: value } : { prompt: value });
    const caret = event.target.selectionStart ?? value.length;
    const before = value.slice(0, caret);
    const at = before.lastIndexOf('@');
    if (at >= 0) {
      const fragment = before.slice(at + 1);
      const boundary = at === 0 || /[\s，。,.!?;:；：]/.test(before[at - 1]);
      if (boundary && !/[\s@]/.test(fragment)) {
        setMentionAt(at);
        setMentionQuery(fragment);
        if (mentionLevel) setMentionLevel(null);
        return;
      }
    }
    if (mentionAt !== null) {
      setMentionAt(null);
      setMentionQuery('');
      setMentionLevel(null);
    }
  };

  const handleMentionKey = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (!mentionActive) return false;
    const options = activeOptions;
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setMentionIndex((index) => Math.min(options.length - 1, index + 1));
      return true;
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      setMentionIndex((index) => Math.max(0, index - 1));
      return true;
    }
    if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
      event.preventDefault();
      const option = options[mentionIndex];
      if (option) chooseMention(option);
      return true;
    }
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (mentionLevel) {
        setMentionLevel(null);
        setMentionIndex(0);
      } else {
        setMentionAt(null);
        setMentionQuery('');
      }
      return true;
    }
    return false;
  };

  const attachFiles = (files: File[]) => {
    const images = files.filter((file) => file.type.startsWith('image/'));
    if (!images.length) return;
    const room = refLimit - refTotal;
    if (room <= 0) {
      showRefTip();
      return;
    }
    const accepted = Number.isFinite(room) ? images.slice(0, room) : images;
    void (async () => {
      for (const file of accepted) {
        await attachReference(id, file);
      }
    })();
  };

  // 提交前：修正越界参数、把文本主体拼进当前语言的提示词；中文有改动先同步翻译成英文
  const generate = () => {
    if (busy || blockReason) return;
    const paramPatch: Record<string, string | number> = {};
    if (minimax) {
      if (shownDuration !== videoDuration) paramPatch.duration = shownDuration;
      if (!MINIMAX_RESOLUTIONS.includes(videoResolution)) paramPatch.resolution = '768P';
    } else if (isVideo && engine === 'volcano' && shownResolution !== videoResolution) {
      paramPatch.resolution = shownResolution;
    }
    const textContents = mentions
      .filter((item) => item.kind === 'text')
      .map((item) => nodes.find((target) => target.id === item.nodeId)?.data.prompt?.trim() ?? '')
      .filter(Boolean);
    void (async () => {
      let baseEn = node.data.prompt ?? '';
      let mergedZh = promptZhText;
      const source = hasZh ? mergedZh : baseEn;
      const extra = textContents.filter((text) => !source.includes(text));
      if (extra.length) {
        if (hasZh) {
          mergedZh = [mergedZh, ...extra].join('，');
          updateNodeData(id, { promptZh: mergedZh });
        } else {
          baseEn = [baseEn, ...extra].join('，');
          updateNodeData(id, { prompt: baseEn });
        }
      }
      // flux 需要英文出图，提交前先把中文编辑稿翻译同步；其他模型直接用中文。
      // 只有「译文确实不同于输入且不含中文」才写英文层与同步标记，否则提示后继续，避免中文被误写进英文层
      if (needsEnglish && hasZh && mergedZh.trim() && mergedZh.trim() !== (node.data.promptZhSynced ?? '').trim()) {
        try {
          const result = await api.translatePromptEn(mergedZh);
          const translated = (result.text ?? '').trim();
          const stillChinese = /[\u4e00-\u9fff\u3400-\u4dbf]/.test(translated);
          if (translated && translated !== mergedZh.trim() && !stillChinese) {
            updateNodeData(id, { prompt: result.text, promptZhSynced: mergedZh.trim() });
          } else {
            setToast('翻译失败，将影响出图质量');
          }
        } catch {
          setToast('翻译失败，将影响出图质量');
        }
      }
      if (Object.keys(paramPatch).length) {
        updateNodeData(id, { params: { ...node.data.params, ...paramPatch } });
      }
      void requestRunNode(id);
    })();
  };

  // 拖动面板空白处 = 拖动节点卡片，两者保持相对位置一起移动
  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    const target = event.target as HTMLElement;
    if (
      target.closest(
        'button, input, textarea, select, a, .gen-settings, .ref-menu, .mention-menu',
      )
    )
      return;
    event.preventDefault();
    dragRef.current = {
      startX: event.clientX,
      startY: event.clientY,
      baseX: position.x,
      baseY: position.y,
    };
    setDragging(true);
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onDragMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    onNodesChange([
      {
        id,
        type: 'position',
        position: {
          x: drag.baseX + (event.clientX - drag.startX) / viewport.zoom,
          y: drag.baseY + (event.clientY - drag.startY) / viewport.zoom,
        },
        dragging: true,
      },
    ]);
  };

  const endDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!dragRef.current) return;
    dragRef.current = null;
    setDragging(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const onRefsDrop = (event: ReactDragEvent<HTMLDivElement>) => {
    if (!event.dataTransfer.files?.length) return;
    event.preventDefault();
    event.stopPropagation();
    setRefsDragOver(false);
    attachFiles(Array.from(event.dataTransfer.files));
  };

  const onPromptPaste = (event: ReactClipboardEvent<HTMLTextAreaElement>) => {
    const files = Array.from(event.clipboardData.files ?? []).filter((file) =>
      file.type.startsWith('image/'),
    );
    if (!files.length) return;
    event.preventDefault();
    event.stopPropagation();
    attachFiles(files);
  };

  const insertMentionTrigger = () => {
    const value = node.data.prompt ?? '';
    const caret = promptRef.current?.selectionStart ?? value.length;
    const next = value.slice(0, caret) + '@' + value.slice(caret);
    updateNodeData(id, { prompt: next });
    setMentionAt(caret);
    setMentionQuery('');
    setMentionLevel(null);
    setMentionIndex(0);
    requestAnimationFrame(() => {
      const input = promptRef.current;
      if (!input) return;
      input.focus();
      input.setSelectionRange(caret + 1, caret + 1);
    });
  };

  return (
    <div
      className={`composer ${dragging ? 'is-dragging' : ''}`}
      style={{ left, top: anchorY }}
      onClick={(event) => event.stopPropagation()}
      onDoubleClick={(event) => event.stopPropagation()}
      onPointerDown={startDrag}
      onPointerMove={onDragMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes('Files')) return;
        event.preventDefault();
        event.stopPropagation();
      }}
      onDrop={(event) => {
        event.preventDefault();
        event.stopPropagation();
      }}
    >
      <div className="composer-head">
        <span className="composer-title">
          {isVideo ? <IconVideoBox size={11} /> : <IconImage size={11} />}
          {title}
        </span>
        <span className="composer-status">
          {STATUS_LABEL[status] ?? status}
          {busy && <i className="spinner" />}
        </span>
        <button className="composer-collapse" title="收起面板" onClick={closeComposer}>
          <IconChevronDown size={14} />
        </button>
      </div>

      <div
        className={`composer-refs ${refsDragOver ? 'is-drop' : ''}`}
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes('Files')) return;
          event.preventDefault();
          event.stopPropagation();
          setRefsDragOver(true);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node)) {
            setRefsDragOver(false);
          }
        }}
        onDrop={onRefsDrop}
      >
        {refChips.map((chip, index) => {
          const role = refRoleOf(index);
          const ignored = index >= refLimit;
          return (
            <div className={`ref-tile ${ignored ? 'is-ignored' : ''}`} key={chip.key}>
              {chip.url ? (
                <SafeImage src={chip.url} alt="参考图" />
              ) : (
                <div className="ref-empty">
                  <IconImage size={18} />
                </div>
              )}
              {role && <span className="ref-role">{role}</span>}
              <button
                className="ref-del"
                title="移除参考图"
                onClick={() =>
                  chip.edgeId ? removeEdge(chip.edgeId) : removeRefUrl(chip.refIndex)
                }
              >
                <IconX size={10} />
              </button>
            </div>
          );
        })}
        <div className="ref-add-wrap">
          <button
            ref={refAddRef}
            className={`ref-add ${refMenuOpen ? 'is-open' : ''} ${refAtLimit ? 'is-disabled' : ''}`}
            title={refAtLimit ? refLimitReason : '添加参考内容（支持拖入图片）'}
            aria-disabled={refAtLimit}
            onClick={() => {
              if (refAtLimit) {
                setRefMenuOpen(false);
                showRefTip();
                return;
              }
              setRefTip(false);
              setRefMenuOpen((open) => !open);
            }}
          >
            <IconPlus size={18} />
          </button>
          {refTip && (
            <span className="ref-limit-tip" role="status">
              {refLimitReason || '参考图已达上限'}
            </span>
          )}
          {refMenuOpen && (
            <div className="ref-menu" ref={refMenuRef}>
              <button
                onClick={() => {
                  setRefMenuOpen(false);
                  fileRef.current?.click();
                }}
              >
                <IconUpload size={13} />
                上传参考内容
              </button>
              <button
                onClick={() => {
                  setRefMenuOpen(false);
                  openAssetPicker(id);
                }}
              >
                <IconFolder size={13} />
                从资产库添加
              </button>
              <button
                onClick={() => {
                  setRefMenuOpen(false);
                  startPickSource(id);
                }}
              >
                <IconCursor size={13} />
                从画布选择
              </button>
            </div>
          )}
        </div>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          multiple={refLimit - refTotal > 1}
          hidden
          onChange={(event) => {
            const room = refLimit - refTotal;
            const files = Array.from(event.target.files ?? []).slice(
              0,
              Number.isFinite(room) ? Math.max(0, room) : undefined,
            );
            event.target.value = '';
            void (async () => {
              for (const file of files) {
                await attachReference(id, file);
              }
            })();
          }}
        />
        {textSrc && (
          <span className="composer-chip">
            <IconText size={10} />
            提示词来自上游文本
            {textEdge && (
              <button className="chip-x" title="断开文本连线" onClick={() => removeEdge(textEdge.id)}>
                <IconX size={9} />
              </button>
            )}
          </span>
        )}
        {isVideo && refTotal === 0 &&
          (engine === 'ffmpeg' ? (
            <span className="composer-warn">ffmpeg 引擎需连接图片或上传参考图</span>
          ) : (
            <span className="composer-note">未连图片时将按文本生成</span>
          ))}
        {!isVideo && model === 'qwen-image2.1' && refTotal > 1 && (
          <span className="composer-warn">Qwen 仅使用第 1 张参考图，其余不参与生成</span>
        )}
        {!isVideo && model === 'minimax_h3' && refTotal > 16 && (
          <span className="composer-warn">MiniMax H3 Image 最多 16 张参考图，请移除多余的图片</span>
        )}
        {!isVideo && model === 'volcano' && refTotal > 10 && (
          <span className="composer-warn">火山 Seedream 最多 10 张参考图，请移除多余的图片</span>
        )}
        {!isVideo && model !== 'qwen-image2.1' && refTotal > 1 && (
          <span className="composer-note">参考图按顺序对应提示词里的 image 1、image 2…</span>
        )}
        {isVideo && minimax && refTotal > 2 && (
          <span className="composer-warn">H3 最多 2 张参考图，请移除多余的图片</span>
        )}
        {isVideo && engine === 'volcano' && refTotal > 1 && (
          <span className="composer-warn">火山引擎仅使用第 1 张参考图</span>
        )}
        {isVideo && engine === 'ffmpeg' && refTotal > 1 && (
          <span className="composer-warn">ffmpeg 仅使用第 1 张参考图</span>
        )}
        {volcano1080Blocked && (
          <span className="composer-warn">参考图场景不支持 1080P，请改选 720P 或 480P</span>
        )}
      </div>

      {mentions.length > 0 && (
        <div className="mentions-row">
          {mentions.map((item, index) => (
            <span
              className="mention-chip"
              key={`${item.kind}-${item.nodeId}-${item.url ?? ''}-${index}`}
              title={`主体：${item.title}`}
            >
              {item.kind === 'image' && item.url ? (
                <SafeImage className="mention-thumb" src={item.url} alt="" />
              ) : (
                <span className="mention-icon">
                  <IconText size={10} />
                </span>
              )}
              <span className="mention-title">{item.title}</span>
              <button
                className="mention-x"
                title="移除主体"
                onClick={() => removeMention(index)}
              >
                <IconX size={9} />
              </button>
              {item.kind === 'image' && item.url && (
                <span className="mention-hover">
                  <SafeImage src={item.url} alt={item.title} />
                </span>
              )}
            </span>
          ))}
        </div>
      )}

      <div className="composer-input-wrap">
        {mentionActive && (
          <div className="mention-menu" onMouseDown={(event) => event.preventDefault()}>
            {mentionLevel ? (
              <>
                <div className="mm-head">
                  <button
                    className="mm-back"
                    onClick={() => {
                      setMentionLevel(null);
                      setMentionIndex(0);
                    }}
                  >
                    ‹ 返回
                  </button>
                  <span>{mentionLevel.title} · 选择图片</span>
                </div>
                {activeOptions.length === 0 ? (
                  <div className="mm-empty">该节点暂无历史版本</div>
                ) : (
                  activeOptions.map((option, index) => (
                    <button
                      key={option.key}
                      className={`mm-item ${index === mentionIndex ? 'active' : ''}`}
                      onMouseEnter={() => setMentionIndex(index)}
                      onClick={() => addMention(option)}
                    >
                      {option.url && <SafeImage className="mm-thumb" src={option.url} alt="" />}
                      <span className="mm-text">
                        <span className="mm-title">{option.title}</span>
                      </span>
                    </button>
                  ))
                )}
              </>
            ) : activeOptions.length === 0 ? (
              <div className="mm-empty">没有可引用的文本或图片主体</div>
            ) : (
              <>
                {textOptions.length > 0 && <div className="mm-label">文本</div>}
                {textOptions.map((option, index) => (
                  <button
                    key={option.key}
                    className={`mm-item ${index === mentionIndex ? 'active' : ''}`}
                    onMouseEnter={() => setMentionIndex(index)}
                    onClick={() => chooseMention(option)}
                  >
                    <span className="mm-icon">
                      <IconText size={11} />
                    </span>
                    <span className="mm-text">
                      <span className="mm-title">{option.title}</span>
                      {option.sub && <span className="mm-sub">{option.sub}</span>}
                    </span>
                  </button>
                ))}
                {imageOptions.length > 0 && <div className="mm-label">图片（画布所有图片）</div>}
                {imageOptions.map((option, index) => {
                  const optionIndex = textOptions.length + index;
                  return (
                    <button
                      key={option.key}
                      className={`mm-item ${optionIndex === mentionIndex ? 'active' : ''}`}
                      onMouseEnter={() => setMentionIndex(optionIndex)}
                      onClick={() => chooseMention(option)}
                    >
                      {option.url && <SafeImage className="mm-thumb" src={option.url} alt="" />}
                      <span className="mm-text">
                        <span className="mm-title">{option.title}</span>
                        {option.expandable && <span className="mm-sub">多个历史版本，点击选择</span>}
                      </span>
                    </button>
                  );
                })}
              </>
            )}
          </div>
        )}
        <textarea
          key={id}
          ref={promptRef}
          className={`composer-input ${zhView ? '' : 'is-en-view'}`}
          rows={2}
          autoFocus
          placeholder={
            !zhView
              ? promptText.trim()
                ? ''
                : needsEnglish
                  ? '暂无英文提示词；点「中文」按钮输入中文，保存时自动翻译'
                  : '该模型直接使用中文提示词，无英文版本'
              : !promptZhText.trim() && promptText.trim()
                ? needsEnglish
                  ? '当前只有英文提示词；输入中文将作为编辑稿，保存时自动翻译更新英文'
                  : '当前只有英文提示词；输入中文后保存将改用中文提示词'
                : isVideo
                  ? '描述想要的视频效果，@ 引用主体，Enter 生成，Shift+Enter 换行'
                  : '描述你想生成的图片，@ 引用主体，Enter 生成，Shift+Enter 换行'
          }
          value={activePrompt}
          readOnly={!zhView}
          title={
            zhView
              ? needsEnglish
                ? '中文提示词：直接修改，保存时自动翻译成英文（flux 只认英文）'
                : '中文提示词：直接修改，该模型直接用中文出图'
              : promptText.trim()
                ? '英文提示词（只读，由中文自动翻译生成）；点「中文」按钮切回中文编辑'
                : '英文提示词（只读）'
          }
          onChange={handlePromptChange}
          onPaste={onPromptPaste}
          onKeyDown={(event) => {
            if (handleMentionKey(event)) return;
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              generate();
            } else if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
              event.preventDefault();
              generate();
            }
          }}
        />
      </div>

      {settingsOpen && isModelEngine && (
        <div className="gen-settings" ref={settingsRef}>
          <button className="gs-close" title="关闭" onClick={() => setSettingsOpen(false)}>
            <IconX size={14} />
          </button>
          <div className="gs-section">
            <div className="gs-label">画面比例</div>
            <div className="gs-chips gs-chips-ratio">
              {(videoRatioParam?.options ?? []).map((value) => {
                const key = String(value);
                return (
                  <button
                    key={key}
                    className={`gs-chip gs-ratio ${videoRatio === key ? 'active' : ''}`}
                    onClick={() => setParam('ratio', key)}
                  >
                    <span className={`ratio-glyph rg-${key.replace(':', '-')}`} />
                    <span className="gs-chip-text">{key}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="gs-section">
            <div className="gs-label">分辨率</div>
            <div className="gs-chips">
              {resolutionOptions.map((value) => {
                const key = String(value);
                return (
                  <button
                    key={key}
                    className={`gs-chip gs-quality ${shownResolution === key ? 'active' : ''}`}
                    title={
                      isVideo && engine === 'volcano' && refTotal > 0 && key === '1080P'
                        ? '参考图场景不支持 1080P'
                        : undefined
                    }
                    onClick={() => setParam('resolution', key)}
                  >
                    <span className="gs-chip-text">{key}</span>
                    {VIDEO_9_16_SIZES[key] && (
                      <span className="gs-chip-sub">{VIDEO_9_16_SIZES[key]}</span>
                    )}
                  </button>
                );
              })}
            </div>
            {minimax && (
              <p className="gs-hint">MiniMax H3 仅支持 768P / 2K 两档</p>
            )}
          </div>
          {isVideo && refTotal > 0 && (
            <p className="gs-hint">已连接参考图，画面比例将由首帧图片决定</p>
          )}
        </div>
      )}

      {settingsOpen && !isVideo && (
        <div className="gen-settings" ref={settingsRef}>
          <button className="gs-close" title="关闭" onClick={() => setSettingsOpen(false)}>
            <IconX size={14} />
          </button>
          <div className="gs-section">
            <div className="gs-label">画面比例</div>
            <div className="gs-chips">
              {(ratioParam?.options ?? []).map((value) => {
                const key = String(value);
                return (
                  <button
                    key={key}
                    className={`gs-chip gs-ratio ${ratio === key ? 'active' : ''}`}
                    onClick={() =>
                      updateNodeData(id, {
                        params: {
                          ...node.data.params,
                          ratio: key,
                          size: IMAGE_DEFAULT_SIZE[key],
                        },
                      })
                    }
                  >
                    <span className={`ratio-glyph rg-${key.replace(':', '-')}`} />
                    <span className="gs-chip-text">{optionLabel(key)}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="gs-section">
            <div className="gs-label">尺寸</div>
            <select
              className="gs-size-select"
              value={imageSize}
              onChange={(event) => setParam('size', event.target.value)}
            >
              {imageSizeOptions.map((size) => (
                <option key={size} value={size}>
                  {formatImageSize(size)}
                  {size === IMAGE_DEFAULT_SIZE[ratio] ? '（默认）' : ''}
                </option>
              ))}
            </select>
            {model === 'qwen-image2.1' && refTotal > 0 ? (
              <p className="gs-hint">参考图模式下按原图比例出图，尺寸设置不生效</p>
            ) : model === 'minimax_h3' ? (
              <p className="gs-hint">
                MiniMax H3 Image 要求像素总量 ≥ 655,360，过小尺寸会自动等比放大
              </p>
            ) : model === 'volcano' ? (
              <p className="gs-hint">火山 Seedream 会将尺寸等比修正到模型支持的范围</p>
            ) : (
              <p className="gs-hint">输出尺寸会自动对齐到 16 的倍数（256~2048）</p>
            )}
          </div>
        </div>
      )}

      <div className="composer-bottom">
        <button
          className="mention-add"
          title="引用画布中的文本或图片主体（@）"
          onClick={insertMentionTrigger}
        >
          <IconAt size={13} />
        </button>
        {isVideo &&
          !isModelEngine &&
          spec.params.map((param) =>
            param.type === 'number' ? (
              <label className="media-number" key={param.key} title={param.label}>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={Number(node.data.params?.[param.key] ?? param.default ?? 1)}
                  onChange={(event) => setParam(param.key, Number(event.target.value))}
                />
                <span>{param.label}</span>
              </label>
            ) : (
              <select
                key={param.key}
                className="media-select"
                title={param.label}
                value={String(node.data.params?.[param.key] ?? param.default ?? '')}
                onChange={(event) => setParam(param.key, event.target.value)}
              >
                {(param.options ?? []).map((option) => (
                  <option key={String(option)} value={String(option)}>
                    {optionLabel(option)}
                  </option>
                ))}
              </select>
            ),
          )}
        {!isVideo && (
          <>
            <select
              className="model-chip"
              title="图片模型"
              value={model}
              onChange={(event) => setParam('model', event.target.value)}
            >
              {(modelParam?.options ?? ['flux']).map((value) => {
                const key = String(value);
                return (
                  <option key={key} value={key}>
                    {IMAGE_MODEL_LABELS[key] ?? optionLabel(key)}
                  </option>
                );
              })}
            </select>
            <button
              className={`param-chip ${settingsOpen ? 'open' : ''}`}
              title="画面比例与尺寸"
              onClick={() => setSettingsOpen((open) => !open)}
            >
              {ratio} · {formatImageSize(imageSize)}
              <IconChevronDown size={12} className="chip-chev" />
            </button>
          </>
        )}
        {isModelEngine && (
          <>
            <select
              className="model-chip"
              title="视频模型"
              value={engine}
              onChange={(event) => {
                const next = event.target.value;
                const patch: Record<string, string | number> = { engine: next };
                if (next === 'minimax_h3') {
                  if (!MINIMAX_RESOLUTIONS.includes(videoResolution)) patch.resolution = '768P';
                  if (videoDuration < 4 || videoDuration > 15) {
                    patch.duration = Math.min(15, Math.max(4, Math.round(videoDuration)));
                  }
                } else if (next === 'volcano' && !VOLCANO_RESOLUTIONS.includes(videoResolution)) {
                  patch.resolution = videoResolution === '2K' ? '1080P' : '720P';
                }
                if (next === 'ffmpeg') setSettingsOpen(false);
                updateNodeData(id, { params: { ...node.data.params, ...patch } });
              }}
            >
              {(engineParam?.options ?? ['volcano', 'ffmpeg']).map((value) => {
                const key = String(value);
                if (key === 'flux') return null;
                return (
                  <option key={key} value={key}>
                    {optionLabel(key)}
                  </option>
                );
              })}
            </select>
            <button
              className={`param-chip ${settingsOpen ? 'open' : ''}`}
              title={refTotal > 0 ? '画面比例与分辨率（参考图场景比例跟随首帧）' : '画面比例与分辨率'}
              onClick={() => setSettingsOpen((open) => !open)}
            >
              {videoRatio} · {shownResolution}
              <IconChevronDown size={12} className="chip-chev" />
            </button>
            <label
              className="duration-slider"
              title={minimax ? '视频时长（MiniMax H3 支持 4~15 秒）' : '视频时长'}
            >
              <input
                type="range"
                min={durationRange.min}
                max={durationRange.max}
                step={1}
                value={shownDuration}
                onChange={(event) => setParam('duration', Number(event.target.value))}
              />
              <span>{shownDuration}s</span>
            </label>
          </>
        )}
        <span className={`composer-state ${run?.error ? 'is-error' : ''}`}>
          {run?.error ?? (run?.elapsedMs ? `${(run.elapsedMs / 1000).toFixed(1)}s` : '')}
        </span>
        {hasPrompt && (
          <button
            className={`prompt-lang ${zhView ? 'is-zh' : ''}`}
            title={
              zhView
                ? '当前编辑中文提示词；点击查看英文版本（只读）'
                : '英文提示词只读，由中文自动翻译生成；点击切回中文编辑'
            }
            onClick={togglePromptLang}
          >
            {zhView ? '中文' : 'EN'}
          </button>
        )}
        <button
          className={`composer-send ${busy ? 'is-stop' : ''}`}
          disabled={!busy && Boolean(blockReason)}
          title={
            busy
              ? '停止生成'
              : blockReason || (status === 'succeeded' ? '重新生成' : '生成（Enter）')
          }
          onClick={() => {
            if (busy) {
              void cancelRun(id);
              return;
            }
            generate();
          }}
        >
          {busy ? <IconStop size={12} /> : <IconArrowUp size={16} />}
        </button>
      </div>
    </div>
  );
}
