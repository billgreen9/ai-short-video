import { useReactFlow } from '@xyflow/react';
import { useEffect, useRef, useState } from 'react';

import type { GraphSummary } from '../lib/types';
import { useEditorStore } from '../store/editorStore';
import {
  IconChevronDown,
  IconHistory,
  IconImage,
  IconLayers,
  IconPanel,
  IconPlus,
  IconSearch,
  IconShare,
  IconSpark,
  IconVideoBox,
  IconWrench,
  IconX,
} from './icons';
import { SafeImage } from './SafeImage';
import { ImageSettingsDialog, LlmSettingsDialog, VideoSettingsDialog } from './SettingsDialog';
import { TypeIcon } from './typeIcons';

const SAVE_LABEL: Record<string, string> = {
  idle: '',
  saving: '保存中…',
  saved: '已保存',
  conflict: '版本冲突',
};

type MenuAnchor = 'project' | null;

type HistoryTab = 'all' | 'image' | 'video' | 'audio' | 'text';

const HISTORY_TABS: { key: HistoryTab; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'image', label: '图片' },
  { key: 'video', label: '视频' },
  { key: 'audio', label: '音频' },
  { key: 'text', label: '文本' },
];

function GenerationHistory({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState<HistoryTab>('all');
  const nodes = useEditorStore((state) => state.nodes);
  const runs = useEditorStore((state) => state.runs);
  const specs = useEditorStore((state) => state.specs);
  const selectNodes = useEditorStore((state) => state.selectNodes);
  const openComposer = useEditorStore((state) => state.openComposer);
  const setToast = useEditorStore((state) => state.setToast);
  const { fitView } = useReactFlow();

  const items = nodes.flatMap((node) => {
    const run = runs[node.id];
    const url = run?.output?.url;
    if (!url) return [];
    const kind =
      run?.output?.kind ??
      (node.data.kind === 'image_gen'
        ? 'image'
        : node.data.kind === 'video_gen' || node.data.kind === 'timeline'
          ? 'video'
          : node.data.kind === 'audio_asset'
            ? 'audio'
            : 'image');
    const spec = specs.find((item) => item.type === node.data.kind);
    const sameKindIndex =
      nodes.filter((item) => item.data.kind === node.data.kind).findIndex((item) => item.id === node.id) +
      1;
    const name = (node.data.title ?? '').trim() || `${spec?.label ?? node.data.kind} ${sameKindIndex}`;
    return [{ node, run, url, kind, name }];
  });

  const filtered = tab === 'all' ? items : items.filter((item) => item.kind === tab);

  const openItem = (item: (typeof items)[number]) => {
    selectNodes([item.node.id]);
    if (item.node.data.kind === 'image_gen' || item.node.data.kind === 'video_gen') {
      openComposer(item.node.id);
    }
    void fitView({ nodes: [{ id: item.node.id }], padding: 1.5, duration: 300 });
    onClose();
  };

  return (
    <div className="history-pop">
      <div className="history-head">
        <strong>生成历史</strong>
        <button className="history-credits" onClick={() => setToast('积分明细暂未接入')}>
          积分明细 <span className="chev">›</span>
        </button>
      </div>
      <div className="history-tabs">
        {HISTORY_TABS.map((item) => (
          <button
            key={item.key}
            className={tab === item.key ? 'active' : ''}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {filtered.length === 0 ? (
        <div className="history-empty">暂无生成历史</div>
      ) : (
        <div className="history-list">
          {filtered.map((item) => (
            <button key={item.node.id} className="history-item" onClick={() => openItem(item)}>
              <span className="history-thumb">
                {item.kind === 'video' ? (
                  <video src={`${item.url}#t=0.1`} muted playsInline preload="metadata" />
                ) : (
                  <SafeImage src={item.url} alt={item.name} />
                )}
              </span>
              <span>
                <span className="history-item-name">{item.name}</span>
                <span className="history-item-meta">
                  {item.kind === 'video' ? '视频' : item.kind === 'audio' ? '音频' : '图片'} ·{' '}
                  {item.run.status === 'succeeded' ? '已完成' : item.run.status}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function categoryOf(kind: string): HistoryTab {
  if (kind === 'image_asset' || kind === 'image_gen') return 'image';
  if (kind === 'video_asset' || kind === 'video_gen' || kind === 'timeline') return 'video';
  if (kind === 'audio_asset') return 'audio';
  return 'text';
}

function NodeSearch({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useState('');
  const [tab, setTab] = useState<HistoryTab>('all');
  const nodes = useEditorStore((state) => state.nodes);
  const specs = useEditorStore((state) => state.specs);
  const selectNodes = useEditorStore((state) => state.selectNodes);
  const { fitView } = useReactFlow();

  const entries = nodes.map((node, index) => {
    const spec = specs.find((item) => item.type === node.data.kind);
    const sameKindIndex =
      nodes
        .filter((item) => item.data.kind === node.data.kind)
        .findIndex((item) => item.id === node.id) + 1;
    const label = spec?.label ?? node.data.kind;
    return {
      node,
      order: index + 1,
      category: categoryOf(node.data.kind),
      label,
      name: (node.data.title ?? '').trim() || `${label} ${sameKindIndex}`,
    };
  });

  const counts = entries.reduce<Record<string, number>>((acc, entry) => {
    acc[entry.category] = (acc[entry.category] ?? 0) + 1;
    return acc;
  }, {});

  const keyword = query.trim();
  const filtered = entries.filter((entry) => {
    if (tab !== 'all' && entry.category !== tab) return false;
    if (!keyword) return true;
    const haystack = `${entry.name} ${entry.label} ${entry.node.data.prompt ?? ''}`;
    return haystack.includes(keyword);
  });

  const openItem = (entry: (typeof entries)[number]) => {
    selectNodes([entry.node.id]);
    void fitView({ nodes: [{ id: entry.node.id }], padding: 1.5, duration: 300 });
    onClose();
  };

  return (
    <div className="node-search-pop">
      <div className="search-input-row">
        <IconSearch size={15} />
        <input
          autoFocus
          value={query}
          placeholder="搜索节点..."
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && filtered[0]) openItem(filtered[0]);
          }}
        />
      </div>
      <div className="search-tabs">
        {HISTORY_TABS.map((item) => {
          const count = item.key === 'all' ? entries.length : counts[item.key] ?? 0;
          return (
            <button
              key={item.key}
              className={tab === item.key ? 'active' : ''}
              onClick={() => setTab(item.key)}
            >
              {item.label}
              {count > 0 && <span className="tab-count">{count}</span>}
            </button>
          );
        })}
      </div>
      {filtered.length === 0 ? (
        <div className="search-empty">{keyword ? '没有匹配的节点' : '暂无节点'}</div>
      ) : (
        <div className="search-list">
          {filtered.map((entry) => (
            <button key={entry.node.id} className="search-item" onClick={() => openItem(entry)}>
              <span className="search-thumb">
                <span className="search-index">{entry.order}</span>
                <TypeIcon kind={entry.node.data.kind} size={18} />
              </span>
              <span className="search-item-text">
                <span className="search-item-name">{entry.name}</span>
                <span className="search-item-sub">{entry.label}</span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function TopBar() {
  const title = useEditorStore((state) => state.title);
  const setTitle = useEditorStore((state) => state.setTitle);
  const graphId = useEditorStore((state) => state.graphId);
  const graphs = useEditorStore((state) => state.graphs);
  const nodeCount = useEditorStore((state) => state.nodes.length);
  const openGraph = useEditorStore((state) => state.openGraph);
  const createGraph = useEditorStore((state) => state.createGraph);
  const deleteGraph = useEditorStore((state) => state.deleteGraph);
  const reload = useEditorStore((state) => state.reload);
  const saving = useEditorStore((state) => state.saving);
  const setToast = useEditorStore((state) => state.setToast);
  const leftPanelOpen = useEditorStore((state) => state.leftPanelOpen);
  const toggleLeftPanel = useEditorStore((state) => state.toggleLeftPanel);

  const [anchor, setAnchor] = useState<MenuAnchor>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [settingsMenuOpen, setSettingsMenuOpen] = useState(false);
  const [settingsDialog, setSettingsDialog] = useState<'image' | 'video' | 'llm' | null>(null);
  const [pendingDelete, setPendingDelete] = useState<GraphSummary | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const historyRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLDivElement>(null);
  const settingsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!settingsMenuOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!settingsRef.current?.contains(event.target as Node)) setSettingsMenuOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [settingsMenuOpen]);

  useEffect(() => {
    if (!anchor) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setAnchor(null);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [anchor]);

  useEffect(() => {
    if (!historyOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!historyRef.current?.contains(event.target as Node)) setHistoryOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [historyOpen]);

  useEffect(() => {
    if (!searchOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!searchRef.current?.contains(event.target as Node)) setSearchOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [searchOpen]);

  const share = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setToast('画布链接已复制');
    } catch {
      setToast('复制失败，请手动复制地址栏链接');
    }
  };

  return (
    <header className="topbar">
      <div className="tb-left">
        <div className="logo">
          <IconLayers size={16} />
        </div>

        <div className="project" ref={menuRef}>
          <input
            className="project-name"
            value={title}
            spellCheck={false}
            onChange={(event) => setTitle(event.target.value)}
            onFocus={(event) => event.target.select()}
          />
          <button
            className="caret"
            title="画布列表"
            onClick={() => setAnchor(anchor === 'project' ? null : 'project')}
          >
            <IconChevronDown size={14} />
          </button>

          {anchor && (
            <div className="project-menu">
              {graphs.length === 0 && <div className="menu-empty">暂无画布</div>}
              {graphs.map((graph) => (
                <div key={graph.id} className={`menu-row ${graph.id === graphId ? 'active' : ''}`}>
                  <button
                    className="menu-open"
                    onClick={() => {
                      setAnchor(null);
                      void openGraph(graph.id);
                    }}
                  >
                    {graph.title}
                  </button>
                  <button
                    className="menu-del"
                    title="删除画布"
                    onClick={() => setPendingDelete(graph)}
                  >
                    <IconX size={13} />
                  </button>
                </div>
              ))}
              <div className="menu-sep" />
              <button
                className="menu-new"
                onClick={() => {
                  setAnchor(null);
                  void createGraph();
                }}
              >
                <IconPlus size={13} />
                新建画布
              </button>
            </div>
          )}
        </div>

        <span className="node-stat">节点 {nodeCount}</span>
        <span className={`save-state save-${saving}`}>
          {saving === 'idle' ? (graphId ? '已保存' : '') : SAVE_LABEL[saving]}
        </span>
        {saving === 'conflict' && (
          <button className="warn small" onClick={() => void reload()}>
            重新加载
          </button>
        )}
        <button
          className={`icon-btn panel-toggle ${leftPanelOpen ? 'active' : ''}`}
          title={leftPanelOpen ? '隐藏左侧资产面板' : '展开左侧资产面板（抽屉）'}
          onClick={() => toggleLeftPanel()}
        >
          <IconPanel size={15} />
        </button>
      </div>

      <div className="tb-right">
        <div className="settings-wrap" ref={settingsRef}>
          <button
            className={`icon-btn ${settingsMenuOpen || settingsDialog ? 'active' : ''}`}
            title="生成默认设置（图片 / 视频 / 大模型）"
            onClick={() => {
              setSettingsMenuOpen((open) => !open);
              setSearchOpen(false);
              setHistoryOpen(false);
            }}
          >
            <IconWrench size={15} />
          </button>
          {settingsMenuOpen && (
            <div className="settings-menu">
              <button
                onClick={() => {
                  setSettingsMenuOpen(false);
                  setSettingsDialog('image');
                }}
              >
                <IconImage size={13} />
                图片默认设置
              </button>
              <button
                onClick={() => {
                  setSettingsMenuOpen(false);
                  setSettingsDialog('video');
                }}
              >
                <IconVideoBox size={13} />
                视频默认设置
              </button>
              <button
                onClick={() => {
                  setSettingsMenuOpen(false);
                  setSettingsDialog('llm');
                }}
              >
                <IconSpark size={13} />
                大模型设置
              </button>
            </div>
          )}
        </div>
        <div className="search-wrap" ref={searchRef}>
          <button
            className={`icon-btn ${searchOpen ? 'active' : ''}`}
            title="搜索节点"
            onClick={() => {
              setSearchOpen((open) => !open);
              setHistoryOpen(false);
            }}
          >
            <IconSearch size={15} />
          </button>
          {searchOpen && <NodeSearch onClose={() => setSearchOpen(false)} />}
        </div>
        <div className="history-wrap" ref={historyRef}>
          <button
            className={`icon-btn ${historyOpen ? 'active' : ''}`}
            title="生成历史"
            onClick={() => {
              setHistoryOpen((open) => !open);
              setSearchOpen(false);
            }}
          >
            <IconHistory size={15} />
          </button>
          {historyOpen && <GenerationHistory onClose={() => setHistoryOpen(false)} />}
        </div>
        <button className="icon-btn" title="复制画布链接" onClick={() => void share()}>
          <IconShare size={14} />
        </button>
        <button className="icon-btn" title="新建画布" onClick={() => void createGraph()}>
          <IconPlus size={15} />
        </button>
        <div className="avatar" title="本地单用户">SV</div>
      </div>

      {settingsDialog === 'image' && (
        <ImageSettingsDialog onClose={() => setSettingsDialog(null)} />
      )}
      {settingsDialog === 'video' && (
        <VideoSettingsDialog onClose={() => setSettingsDialog(null)} />
      )}
      {settingsDialog === 'llm' && (
        <LlmSettingsDialog onClose={() => setSettingsDialog(null)} />
      )}

      {pendingDelete && (
        <div className="modal-mask" onClick={() => setPendingDelete(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-icon">
              <IconX size={18} />
            </div>
            <h3>删除画布</h3>
            <p>
              确定删除「{pendingDelete.title}」吗？画布中的节点与执行记录将不再显示。
            </p>
            <div className="modal-actions">
              <button onClick={() => setPendingDelete(null)}>取消</button>
              <button
                className="danger"
                onClick={() => {
                  const target = pendingDelete;
                  setPendingDelete(null);
                  void deleteGraph(target.id);
                }}
              >
                删除
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
