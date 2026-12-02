import { useInternalNode, useViewport } from '@xyflow/react';
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';

import { useEditorStore } from '../store/editorStore';
import {
  IconArrowUp,
  IconChevronDown,
  IconCursor,
  IconFolder,
  IconImage,
  IconPlus,
  IconText,
  IconUpload,
  IconVideoBox,
  IconX,
} from './icons';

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
  ffmpeg: 'ffmpeg',
  'qwen-image2.1': 'Qwen Image 2.1',
};

function optionLabel(option: string | number) {
  return OPTION_LABELS[String(option)] ?? String(option);
}

// 图片节点尺寸：与后端白名单一致，切换比例时选中该比例的默认尺寸
const IMAGE_SIZES: Record<string, string[]> = {
  '16:9': ['256x144', '480x270', '640x360', '854x480', '960x540', '1280x720', '1920x1080'],
  '9:16': ['144x256', '270x480', '360x640', '480x854', '540x960', '720x1280', '1080x1920'],
  '1:1': ['320x320', '480x480', '512x512', '720x720', '1024x1024', '1280x1280', '1920x1920'],
  '4:3': ['640x480'],
  '3:4': ['480x640'],
};

const IMAGE_DEFAULT_SIZE: Record<string, string> = {
  '16:9': '854x480',
  '9:16': '480x854',
  '1:1': '480x480',
  '4:3': '640x480',
  '3:4': '480x640',
};

const formatSize = (size: string) => size.replace('x', ' × ');

/** 面板半宽 + 留白，用于把面板限制在窗口内 */
const COMPOSER_HALF = 364;

export function MediaComposer() {
  const composerFor = useEditorStore((state) => state.composerFor);
  const nodes = useEditorStore((state) => state.nodes);
  const edges = useEditorStore((state) => state.edges);
  const specs = useEditorStore((state) => state.specs);
  const runs = useEditorStore((state) => state.runs);
  const updateNodeData = useEditorStore((state) => state.updateNodeData);
  const runNode = useEditorStore((state) => state.runNode);
  const closeComposer = useEditorStore((state) => state.closeComposer);
  const attachReference = useEditorStore((state) => state.attachReference);
  const removeEdge = useEditorStore((state) => state.removeEdge);
  const onNodesChange = useEditorStore((state) => state.onNodesChange);
  const openAssetPicker = useEditorStore((state) => state.openAssetPicker);
  const startPickSource = useEditorStore((state) => state.startPickSource);

  const fileRef = useRef<HTMLInputElement>(null);
  const promptRef = useRef<HTMLTextAreaElement>(null);
  const dragRef = useRef<{ startX: number; startY: number; baseX: number; baseY: number } | null>(
    null,
  );
  const [dragging, setDragging] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const settingsRef = useRef<HTMLDivElement>(null);
  const [refMenuOpen, setRefMenuOpen] = useState(false);
  const refMenuRef = useRef<HTMLDivElement>(null);
  const refAddRef = useRef<HTMLButtonElement>(null);
  const internalNode = useInternalNode(composerFor ?? '');
  const viewport = useViewport();

  useEffect(() => {
    setSettingsOpen(false);
    setRefMenuOpen(false);
  }, [composerFor]);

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

  const sameKindIndex =
    nodes
      .filter((item) => item.data.kind === node.data.kind)
      .findIndex((item) => item.id === id) + 1;
  const title = (node.data.title ?? '').trim() || `${spec.label} ${sameKindIndex}`;

  // 面板紧贴在节点卡片下方，随画布平移/缩放
  const position = internalNode?.position ?? node.position;
  const nodeWidth = internalNode?.measured?.width ?? 228;
  const nodeHeight = internalNode?.measured?.height ?? 380;
  const anchorX = viewport.x + (position.x + nodeWidth / 2) * viewport.zoom;
  const anchorY = viewport.y + (position.y + nodeHeight) * viewport.zoom + 10;
  const left = Math.min(
    Math.max(anchorX, COMPOSER_HALF),
    Math.max(COMPOSER_HALF, window.innerWidth - COMPOSER_HALF),
  );

  const inEdges = edges.filter((edge) => edge.target === id);
  const sourceKindOf = (edge: { source: string }) =>
    nodes.find((node) => node.id === edge.source)?.data.kind;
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

  const generate = () => {
    if (busy) return;
    void runNode(id);
  };

  const engine = String(node.data.params?.engine ?? 'ffmpeg');

  // 图片节点的参数面板：模型 / 画面比例 / 尺寸
  const ratioParam = spec.params.find((param) => param.key === 'ratio');
  const modelParam = spec.params.find((param) => param.key === 'model');
  const engineParam = spec.params.find((param) => param.key === 'engine');
  const ratio = String(node.data.params?.ratio ?? ratioParam?.default ?? '4:3');
  const imageSizeOptions = IMAGE_SIZES[ratio] ?? [];
  const savedImageSize = String(node.data.params?.size ?? '');
  const imageSize = imageSizeOptions.includes(savedImageSize)
    ? savedImageSize
    : IMAGE_DEFAULT_SIZE[ratio] ?? '640x480';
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

  // 拖动面板空白处 = 拖动节点卡片，两者保持相对位置一起移动
  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    const target = event.target as HTMLElement;
    if (target.closest('button, input, textarea, select, a, .gen-settings, .ref-menu')) return;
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

      <div className="composer-refs">
        {refChips.map((chip) => (
          <div className="ref-tile" key={chip.key}>
            {chip.url ? (
              <img src={chip.url} alt="参考图" />
            ) : (
              <div className="ref-empty">
                <IconImage size={18} />
              </div>
            )}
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
        ))}
        <div className="ref-add-wrap">
          <button
            ref={refAddRef}
            className={`ref-add ${refMenuOpen ? 'is-open' : ''}`}
            title="添加参考内容"
            onClick={() => setRefMenuOpen((open) => !open)}
          >
            <IconPlus size={18} />
          </button>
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
          multiple
          hidden
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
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
        {!isVideo && refTotal > 1 && (
          <span className="composer-note">生成时使用第 1 张参考图</span>
        )}
      </div>

      <textarea
        key={id}
        ref={promptRef}
        className="composer-input"
        rows={2}
        autoFocus
        placeholder={
          isVideo
            ? '描述想要的视频效果（可与上游文本拼接），⌘+Enter 生成'
            : '上传参考图、输入文字，描述你想生成的图片，⌘+Enter 生成'
        }
        value={node.data.prompt ?? ''}
        onChange={(event) => updateNodeData(id, { prompt: event.target.value })}
        onKeyDown={(event) => {
          if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
            event.preventDefault();
            generate();
          }
        }}
      />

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
              {(videoResolutionParam?.options ?? []).map((value) => {
                const key = String(value);
                return (
                  <button
                    key={key}
                    className={`gs-chip gs-quality ${videoResolution === key ? 'active' : ''}`}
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
          </div>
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
                  {formatSize(size)}
                  {size === IMAGE_DEFAULT_SIZE[ratio] ? '（默认）' : ''}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      <div className="composer-bottom">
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
                    {optionLabel(key)}
                  </option>
                );
              })}
            </select>
            <button
              className={`param-chip ${settingsOpen ? 'open' : ''}`}
              title="画面比例与尺寸"
              onClick={() => setSettingsOpen((open) => !open)}
            >
              {ratio} · {formatSize(imageSize)}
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
                setParam('engine', event.target.value);
                if (event.target.value === 'ffmpeg') setSettingsOpen(false);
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
              title="画面比例与分辨率"
              onClick={() => setSettingsOpen((open) => !open)}
            >
              {videoRatio} · {videoResolution}
              <IconChevronDown size={12} className="chip-chev" />
            </button>
            <label className="duration-slider" title="视频时长">
              <input
                type="range"
                min={3}
                max={10}
                step={1}
                value={videoDuration}
                onChange={(event) => setParam('duration', Number(event.target.value))}
              />
              <span>{videoDuration}s</span>
            </label>
          </>
        )}
        <span className={`composer-state ${run?.error ? 'is-error' : ''}`}>
          {run?.error ?? (run?.elapsedMs ? `${(run.elapsedMs / 1000).toFixed(1)}s` : '')}
        </span>
        <button
          className="composer-send"
          disabled={busy}
          title={busy ? '生成中' : status === 'succeeded' ? '重新生成' : '生成'}
          onClick={generate}
        >
          {busy ? <i className="spinner" /> : <IconArrowUp size={16} />}
        </button>
      </div>
    </div>
  );
}
