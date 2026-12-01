import { useReactFlow } from '@xyflow/react';
import { useEffect, useMemo, useRef, useState } from 'react';

import { useEditorStore, type CanvasNode } from '../store/editorStore';
import { TypeIcon } from './typeIcons';
import { IconCopy, IconFilter, IconGrid, IconMore, IconSearch, IconSort, IconTrash } from './icons';

interface AssetItem {
  node: CanvasNode;
  label: string;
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
  const { fitView } = useReactFlow();

  const [tab, setTab] = useState<'canvas' | 'all'>('canvas');
  const [query, setQuery] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const selectedIds = nodes.filter((node) => node.selected).map((node) => node.id);

  useEffect(() => {
    const focus = () => inputRef.current?.focus();
    window.addEventListener('sv-focus-search', focus);
    return () => window.removeEventListener('sv-focus-search', focus);
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [menuOpen]);

  const items = useMemo<AssetItem[]>(() => {
    const list = nodes.map((node) => {
      const spec = specs.find((item) => item.type === node.data.kind);
      const run = runs[node.id];
      const preview = run?.output?.url ?? node.data.assetUrl;
      const prompt = (node.data.prompt ?? '').trim();
      return {
        node,
        label: spec?.label ?? node.data.kind,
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
        item.label.includes(keyword) ||
        item.title.includes(keyword) ||
        (item.node.data.prompt ?? '').includes(keyword),
    );
  }, [nodes, runs, specs, tab, query]);

  const locate = (item: AssetItem) => {
    selectNodes([item.node.id]);
    void fitView({ nodes: [item.node], padding: 1.6, duration: 300 });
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

        <div className="asset-menu-wrap" ref={menuRef}>
          <button className="mini" title="资产操作" onClick={() => setMenuOpen((open) => !open)}>
            <IconMore size={14} />
          </button>
          {menuOpen && (
            <div className="asset-menu">
              <button
                disabled={!selectedIds.length}
                onClick={() => {
                  duplicateNodes(selectedIds);
                  setMenuOpen(false);
                }}
              >
                <IconCopy size={13} />
                复制{selectedIds.length ? `（${selectedIds.length}）` : ''}
              </button>
              <button
                className="danger"
                disabled={!selectedIds.length}
                onClick={() => {
                  requestDeleteNodes(selectedIds);
                  setMenuOpen(false);
                }}
              >
                <IconTrash size={13} />
                删除{selectedIds.length ? `（${selectedIds.length}）` : ''}
              </button>
              {!selectedIds.length && <div className="asset-menu-hint">先选中一个或多个节点</div>}
            </div>
          )}
        </div>
      </div>

      <div className="asset-search">
        <IconSearch size={13} />
        <input
          ref={inputRef}
          placeholder="搜索节点..."
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button className="mini" title="筛选">
          <IconFilter size={13} />
        </button>
        <button className="mini" title="排序">
          <IconSort size={13} />
        </button>
        <button className="mini" title="列表">
          <IconGrid size={13} />
        </button>
      </div>

      {items.length === 0 ? (
        <div className="asset-empty">{query ? '没有匹配的节点' : '暂无节点'}</div>
      ) : (
        <div className="asset-grid">
          {items.map((item) => (
            <button
              key={item.node.id}
              className={`asset-tile ${item.node.selected ? 'is-selected' : ''}`}
              onClick={() => locate(item)}
            >
              <div className="tile-thumb">
                {item.preview ? (
                  item.isVideo ? (
                    <video src={`${item.preview}#t=0.1`} muted playsInline preload="metadata" />
                  ) : (
                    <img src={item.preview} alt={item.title} />
                  )
                ) : (
                  <span className="tile-empty">{item.label}</span>
                )}
                <span className={`dot status-${item.status} tile-dot`} />
              </div>
              <span className="tile-title">
                {item.title}
                {(item.node.data.prompt ?? '').trim().length > 0 && (
                  <span className="tile-tooltip">{item.node.data.prompt}</span>
                )}
              </span>
              <span className="tile-tags">
                <TypeIcon kind={item.node.data.kind} size={12} />
                {item.label} · {STATUS_SHORT[item.status] ?? item.status}
              </span>
            </button>
          ))}
        </div>
      )}
    </aside>
  );
}
