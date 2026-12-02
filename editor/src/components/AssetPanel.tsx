import { useReactFlow } from '@xyflow/react';
import { useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react';
import { createPortal } from 'react-dom';

import { useEditorStore, type CanvasNode } from '../store/editorStore';
import { TypeIcon } from './typeIcons';
import {
  IconChecks,
  IconCopy,
  IconDownload,
  IconMinus,
  IconMore,
  IconPlus,
  IconSearch,
  IconTrash,
  IconX,
} from './icons';

const EXT_BY_TYPE: Record<string, string> = {
  'video/mp4': '.mp4',
  'video/webm': '.webm',
  'video/quicktime': '.mov',
  'image/png': '.png',
  'image/jpeg': '.jpg',
  'image/webp': '.webp',
  'image/gif': '.gif',
  'audio/mpeg': '.mp3',
  'audio/wav': '.wav',
  'audio/mp4': '.m4a',
};

/** 同源走 blob 保存，跨域（如 TOS 直链）退回新窗口打开 */
async function downloadMedia(url: string, name: string) {
  const safe = name.replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 40) || 'asset';
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error('fetch failed');
    const blob = await response.blob();
    const ext = EXT_BY_TYPE[blob.type.split(';')[0]] ?? '';
    const objectUrl = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = objectUrl;
    anchor.download = `${safe}${ext}`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 5000);
  } catch {
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = safe;
    anchor.target = '_blank';
    anchor.rel = 'noreferrer';
    anchor.click();
  }
}

interface AssetItem {
  node: CanvasNode;
  label: string;
  name: string;
  title: string;
  preview?: string;
  isVideo: boolean;
  status: string;
}

const STATUS_SHORT: Record<string, string> = {
  idle: '待生成',
  pending: '排队',
  running: '生成中',
  succeeded: '完成',
  failed: '失败',
  canceled: '已取消',
};

export function AssetPanel() {
  const nodes = useEditorStore((state) => state.nodes);
  const runs = useEditorStore((state) => state.runs);
  const specs = useEditorStore((state) => state.specs);
  const selectNodes = useEditorStore((state) => state.selectNodes);
  const duplicateNodes = useEditorStore((state) => state.duplicateNodes);
  const requestDeleteNodes = useEditorStore((state) => state.requestDeleteNodes);
  const setToast = useEditorStore((state) => state.setToast);
  const { fitView } = useReactFlow();

  const [tab, setTab] = useState<'canvas' | 'all'>('canvas');
  const [query, setQuery] = useState('');
  const [itemMenu, setItemMenu] = useState<{ id: string; x: number; y: number } | null>(null);
  const [batchMode, setBatchMode] = useState(false);
  const [batchIds, setBatchIds] = useState<string[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  // 悬停大图浮层：默认宽度为缩略图的 2.5 倍，点击右上角按钮按 20% 缩放
  interface PreviewInfo {
    url: string;
    title: string;
    thumbW: number;
    naturalW: number;
    naturalH: number;
    anchorLeft: number;
    anchorRight: number;
    anchorTop: number;
  }
  const [previewInfo, setPreviewInfo] = useState<PreviewInfo | null>(null);
  const [previewZoom, setPreviewZoom] = useState(1);
  const previewOpenTimer = useRef<number | null>(null);
  const previewCloseTimer = useRef<number | null>(null);

  const openPreview = (event: ReactMouseEvent<HTMLImageElement>, item: AssetItem) => {
    if (batchMode || item.isVideo || !item.preview) return;
    const img = event.currentTarget;
    const rect = img.getBoundingClientRect();
    if (previewCloseTimer.current) window.clearTimeout(previewCloseTimer.current);
    if (previewOpenTimer.current) window.clearTimeout(previewOpenTimer.current);
    previewOpenTimer.current = window.setTimeout(() => {
      setPreviewZoom(1);
      setPreviewInfo({
        url: item.preview as string,
        title: item.title,
        thumbW: img.clientWidth || rect.width,
        naturalW: img.naturalWidth || rect.width,
        naturalH: img.naturalHeight || rect.height,
        anchorLeft: rect.left,
        anchorRight: rect.right,
        anchorTop: rect.top,
      });
    }, 150);
  };

  const schedulePreviewClose = () => {
    if (previewOpenTimer.current) window.clearTimeout(previewOpenTimer.current);
    if (previewCloseTimer.current) window.clearTimeout(previewCloseTimer.current);
    previewCloseTimer.current = window.setTimeout(() => setPreviewInfo(null), 180);
  };

  const cancelPreviewClose = () => {
    if (previewCloseTimer.current) window.clearTimeout(previewCloseTimer.current);
  };

  useEffect(() => {
    if (!previewInfo) return;
    const hide = () => setPreviewInfo(null);
    window.addEventListener('scroll', hide, true);
    window.addEventListener('resize', hide);
    return () => {
      window.removeEventListener('scroll', hide, true);
      window.removeEventListener('resize', hide);
    };
  }, [previewInfo]);

  useEffect(
    () => () => {
      if (previewOpenTimer.current) window.clearTimeout(previewOpenTimer.current);
      if (previewCloseTimer.current) window.clearTimeout(previewCloseTimer.current);
    },
    [],
  );

  let previewOverlay = null;
  if (previewInfo) {
    const gap = 14;
    const margin = 12;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const ratio = previewInfo.naturalW ? previewInfo.naturalH / previewInfo.naturalW : 0.75;
    const baseW = Math.max(previewInfo.thumbW * 2.5, 320);
    const maxW = Math.min(vw - margin * 2, (vh - margin * 2) / ratio);
    const width = Math.min(baseW * previewZoom, maxW);
    const height = width * ratio;
    let left = previewInfo.anchorRight + gap;
    if (left + width > vw - margin) left = previewInfo.anchorLeft - width - gap;
    left = Math.max(margin, Math.min(left, vw - margin - width));
    const top = Math.max(margin, Math.min(previewInfo.anchorTop, vh - margin - height));
    previewOverlay = createPortal(
      <div
        className="asset-preview"
        style={{ left, top, width }}
        onMouseEnter={cancelPreviewClose}
        onMouseLeave={schedulePreviewClose}
      >
        <div className="asset-preview-tools">
          <button
            className="mini"
            title="放大"
            onClick={() => setPreviewZoom((zoom) => Math.min(4, Number((zoom * 1.2).toFixed(2))))}
          >
            <IconPlus size={14} />
          </button>
          <button
            className="mini"
            title="缩小"
            onClick={() => setPreviewZoom((zoom) => Math.max(0.5, Number((zoom / 1.2).toFixed(2))))}
          >
            <IconMinus size={14} />
          </button>
        </div>
        <img src={previewInfo.url} alt={previewInfo.title} />
      </div>,
      document.body,
    );
  }

  const exitBatch = () => {
    setBatchMode(false);
    setBatchIds([]);
  };

  useEffect(() => {
    if (!batchMode) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') exitBatch();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [batchMode]);

  useEffect(() => {
    const focus = () => inputRef.current?.focus();
    window.addEventListener('sv-focus-search', focus);
    return () => window.removeEventListener('sv-focus-search', focus);
  }, []);

  useEffect(() => {
    if (!itemMenu) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement;
      if (menuRef.current?.contains(target)) return;
      if (target.closest('.tile-more')) return;
      setItemMenu(null);
    };
    const onScroll = () => setItemMenu(null);
    window.addEventListener('mousedown', onDown);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onScroll);
    };
  }, [itemMenu]);

  const MENU_W = 120;

  const openItemMenu = (trigger: HTMLElement, id: string) => {
    if (itemMenu?.id === id) {
      setItemMenu(null);
      return;
    }
    const triggerRect = trigger.getBoundingClientRect();
    const panelRect = trigger.closest('.asset-panel')?.getBoundingClientRect();
    let x = triggerRect.right - MENU_W;
    if (panelRect) {
      x = Math.max(panelRect.left + 8, Math.min(x, panelRect.right - 8 - MENU_W));
    } else {
      x = Math.max(8, Math.min(x, window.innerWidth - 8 - MENU_W));
    }
    setItemMenu({ id, x, y: triggerRect.bottom + 6 });
  };

  const items = useMemo<AssetItem[]>(() => {
    const list = nodes.map((node) => {
      const spec = specs.find((item) => item.type === node.data.kind);
      const run = runs[node.id];
      const preview = run?.output?.url ?? node.data.assetUrl;
      const prompt = (node.data.prompt ?? '').trim();
      return {
        node,
        label: spec?.label ?? node.data.kind,
        name: (node.data.title ?? '').trim() || (spec?.label ?? node.data.kind),
        title: prompt ? prompt.slice(0, 10) : (spec?.label ?? node.data.kind),
        preview,
        isVideo: node.data.kind === 'video_asset' || run?.output?.kind === 'video',
        status: run?.status ?? 'idle',
      };
    });

    const scoped = tab === 'all' ? list.filter((item) => Boolean(item.preview)) : list;
    const keyword = query.trim();
    if (!keyword) return scoped;
    return scoped.filter(
      (item) =>
        item.name.includes(keyword) ||
        item.label.includes(keyword) ||
        item.title.includes(keyword) ||
        (item.node.data.prompt ?? '').includes(keyword),
    );
  }, [nodes, runs, specs, tab, query]);

  const locate = (item: AssetItem) => {
    selectNodes([item.node.id]);
    void fitView({ nodes: [item.node], padding: 1.6, duration: 300 });
  };

  const batchSelected = items.filter((item) => batchIds.includes(item.node.id));

  const toggleBatch = (id: string) => {
    setBatchIds((ids) => (ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id]));
  };

  const downloadSelected = () => {
    const targets = batchSelected.filter((item) => item.preview);
    if (!targets.length) {
      setToast('所选素材暂无可下载的内容');
      return;
    }
    for (const item of targets) {
      void downloadMedia(item.preview as string, item.title);
    }
    setToast(`开始下载 ${targets.length} 个素材`);
  };

  return (
    <aside className="asset-panel">
      <div className="asset-tabs">
        <button className={tab === 'canvas' ? 'active' : ''} onClick={() => setTab('canvas')}>
          画布资产
        </button>
        <button className={tab === 'all' ? 'active' : ''} onClick={() => setTab('all')}>
          全部资产
        </button>
      </div>

      <div className="asset-search">
        <IconSearch size={13} />
        <input
          ref={inputRef}
          placeholder="搜索节点..."
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button
          className={`mini ${batchMode ? 'is-on' : ''}`}
          title={batchMode ? '退出多选' : '多选'}
          onClick={() => (batchMode ? exitBatch() : setBatchMode(true))}
        >
          <IconChecks size={13} />
        </button>
      </div>

      {batchMode && (
        <div className="asset-batchbar">
          <span className="batch-count">已选 {batchSelected.length} 项</span>
          <div className="batch-actions">
            <button
              className="mini"
              disabled={!batchSelected.length}
              title="下载所选"
              onClick={downloadSelected}
            >
              <IconDownload size={14} />
            </button>
            <button
              className="mini is-danger"
              disabled={!batchSelected.length}
              title="删除所选"
              onClick={() => requestDeleteNodes(batchSelected.map((item) => item.node.id))}
            >
              <IconTrash size={14} />
            </button>
            <button className="mini" title="退出多选" onClick={exitBatch}>
              <IconX size={14} />
            </button>
          </div>
        </div>
      )}

      {items.length === 0 ? (
        <div className="asset-empty">{query ? '没有匹配的节点' : '暂无节点'}</div>
      ) : (
        <div className="asset-grid">
          {items.map((item) => {
            const batchOrder = batchMode ? batchIds.indexOf(item.node.id) + 1 : 0;
            const menuHere = itemMenu?.id === item.node.id;
            return (
            <div className="asset-tile-wrap" key={item.node.id}>
            <div
              role="button"
              tabIndex={0}
              className={`asset-tile ${
                batchMode
                  ? batchOrder
                    ? 'is-batch-selected'
                    : ''
                  : item.node.selected
                    ? 'is-selected'
                    : ''
              }`}
              onClick={() => (batchMode ? toggleBatch(item.node.id) : locate(item))}
              onKeyDown={(event) => {
                if (event.key !== 'Enter' && event.key !== ' ') return;
                event.preventDefault();
                if (batchMode) toggleBatch(item.node.id);
                else locate(item);
              }}
            >
              <div className="tile-thumb">
                {item.preview ? (
                  item.isVideo ? (
                    <video src={`${item.preview}#t=0.1`} muted playsInline preload="metadata" />
                  ) : (
                    <img
                      src={item.preview}
                      alt={item.title}
                      onMouseEnter={(event) => openPreview(event, item)}
                      onMouseLeave={schedulePreviewClose}
                    />
                  )
                ) : (
                  <span className="tile-empty">{item.label}</span>
                )}
                <span className={`dot status-${item.status} tile-dot`} />
                {batchMode && (
                  <span className={`tile-check ${batchOrder ? 'is-on' : ''}`}>
                    {batchOrder || ''}
                  </span>
                )}
              </div>
              <span className="tile-tags">
                <TypeIcon kind={item.node.data.kind} size={18} />
                {item.name} · {STATUS_SHORT[item.status] ?? item.status}
              </span>
            </div>
            {!batchMode && (
              <button
                className={`tile-more ${menuHere ? 'is-open' : ''}`}
                title="更多操作"
                onClick={(event) => {
                  event.stopPropagation();
                  openItemMenu(event.currentTarget, item.node.id);
                }}
              >
                <IconMore size={12} />
              </button>
            )}
            </div>
            );
          })}
        </div>
      )}

      {previewOverlay}

      {itemMenu && (
        <div
          className="asset-menu tile-menu"
          ref={menuRef}
          style={{ left: itemMenu.x, top: itemMenu.y }}
        >
          <button
            onClick={() => {
              const id = itemMenu.id;
              setItemMenu(null);
              duplicateNodes([id]);
            }}
          >
            <IconCopy size={13} />
            复制
          </button>
          <button
            className="danger"
            onClick={() => {
              const id = itemMenu.id;
              setItemMenu(null);
              requestDeleteNodes([id]);
            }}
          >
            <IconTrash size={13} />
            删除
          </button>
        </div>
      )}
    </aside>
  );
}
