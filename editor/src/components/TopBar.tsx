import { useEffect, useRef, useState } from 'react';

import type { GraphSummary } from '../lib/types';
import { useEditorStore } from '../store/editorStore';
import {
  IconChevronDown,
  IconHistory,
  IconLayers,
  IconPanel,
  IconPlus,
  IconSearch,
  IconShare,
  IconX,
} from './icons';

const SAVE_LABEL: Record<string, string> = {
  idle: '',
  saving: '保存中…',
  saved: '已保存',
  conflict: '版本冲突',
};

type MenuAnchor = 'project' | 'right' | null;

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
  const [pendingDelete, setPendingDelete] = useState<GraphSummary | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!anchor) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setAnchor(null);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [anchor]);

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
            <div className={`project-menu ${anchor === 'right' ? 'align-right' : ''}`}>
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
        <button
          className="icon-btn"
          title="搜索节点"
          onClick={() => window.dispatchEvent(new CustomEvent('sv-focus-search'))}
        >
          <IconSearch size={15} />
        </button>
        <button
          className="icon-btn"
          title="画布列表"
          onClick={() => setAnchor(anchor === 'right' ? null : 'right')}
        >
          <IconHistory size={15} />
        </button>
        <button className="icon-btn" title="复制画布链接" onClick={() => void share()}>
          <IconShare size={14} />
        </button>
        <button className="icon-btn" title="新建画布" onClick={() => void createGraph()}>
          <IconPlus size={15} />
        </button>
        <div className="avatar" title="本地单用户">SV</div>
      </div>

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
