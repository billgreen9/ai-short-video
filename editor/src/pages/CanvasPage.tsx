import {
  Background,
  BackgroundVariant,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  useViewport,
  type NodeTypes,
} from '@xyflow/react';
import { useCallback, useEffect, useRef, useState } from 'react';

import * as api from '../lib/api';
import { AssetPanel } from '../components/AssetPanel';
import { CanvasNode } from '../components/CanvasNode';
import { NodeRail } from '../components/NodeRail';
import { TopBar } from '../components/TopBar';
import {
  IconChevronDown,
  IconHand,
  IconMap,
  IconShare,
  IconSpark,
  IconTrash,
} from '../components/icons';
import { useEditorStore, type CanvasNode as CanvasNodeType } from '../store/editorStore';

const nodeTypes = { canvas: CanvasNode } as unknown as NodeTypes;

function Flow() {
  const nodes = useEditorStore((state) => state.nodes);
  const edges = useEditorStore((state) => state.edges);
  const specs = useEditorStore((state) => state.specs);
  const graphId = useEditorStore((state) => state.graphId);
  const loading = useEditorStore((state) => state.loading);
  const toast = useEditorStore((state) => state.toast);
  const setToast = useEditorStore((state) => state.setToast);
  const onNodesChange = useEditorStore((state) => state.onNodesChange);
  const onEdgesChange = useEditorStore((state) => state.onEdgesChange);
  const onConnect = useEditorStore((state) => state.onConnect);
  const isValidConnection = useEditorStore((state) => state.isValidConnection);
  const addNode = useEditorStore((state) => state.addNode);
  const addAssetNode = useEditorStore((state) => state.addAssetNode);
  const setViewport = useEditorStore((state) => state.setViewport);
  const applyRun = useEditorStore((state) => state.applyRun);
  const runs = useEditorStore((state) => state.runs);
  const pendingDeleteIds = useEditorStore((state) => state.pendingDeleteIds);
  const cancelDeleteNode = useEditorStore((state) => state.cancelDeleteNode);
  const confirmDeleteNode = useEditorStore((state) => state.confirmDeleteNode);
  const connectFrom = useEditorStore((state) => state.connectFrom);
  const cancelConnect = useEditorStore((state) => state.cancelConnect);
  const selectNodes = useEditorStore((state) => state.selectNodes);
  const assetPickerFor = useEditorStore((state) => state.assetPickerFor);
  const closeAssetPicker = useEditorStore((state) => state.closeAssetPicker);
  const setNodeAsset = useEditorStore((state) => state.setNodeAsset);
  const pickSourceFor = useEditorStore((state) => state.pickSourceFor);
  const cancelPickSource = useEditorStore((state) => state.cancelPickSource);
  const setNodeMenu = useEditorStore((state) => state.setNodeMenu);
  const leftPanelOpen = useEditorStore((state) => state.leftPanelOpen);

  const { screenToFlowPosition, fitView, zoomIn, zoomOut, zoomTo } = useReactFlow();
  const { zoom } = useViewport();
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [ctx, setCtx] = useState<{ x: number; y: number } | null>(null);
  const [handMode, setHandMode] = useState(false);
  const [showMiniMap, setShowMiniMap] = useState(false);
  const [showEdges, setShowEdges] = useState(true);
  const [zoomMenu, setZoomMenu] = useState(false);
  const selectedNodes = nodes.filter((node) => node.selected);

  const pickerOptions = nodes
    .filter((node) => node.id !== assetPickerFor)
    .map((node) => ({
      node,
      url: runs[node.id]?.output?.url ?? node.data.assetUrl,
      label: specs.find((item) => item.type === node.data.kind)?.label ?? node.data.kind,
      isVideo:
        node.data.kind === 'video_asset' || runs[node.id]?.output?.kind === 'video',
    }))
    .filter((item) => Boolean(item.url));

  useEffect(() => {
    if (!graphId) return;
    const timer = window.setTimeout(() => {
      void fitView({ padding: 0.25 });
    }, 80);
    return () => window.clearTimeout(timer);
  }, [graphId, fitView]);

  useEffect(() => {
    if (!graphId) return;
    const since = useEditorStore.getState().sseSince;
    const url = `/api/graphs/${graphId}/events${since ? `?since=${encodeURIComponent(since)}` : ''}`;
    const source = new EventSource(url);
    source.addEventListener('node.updated', (event) => {
      try {
        applyRun(JSON.parse((event as MessageEvent).data));
      } catch {
        // 忽略脏帧
      }
    });
    return () => source.close();
  }, [graphId, applyRun]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(timer);
  }, [toast, setToast]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenu(null);
        setCtx(null);
        setZoomMenu(false);
        setNodeMenu(null);
        cancelConnect();
        return;
      }

      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;

      const meta = event.metaKey || event.ctrlKey;
      if (!meta) return;

      if (event.key === '=' || event.key === '+') {
        event.preventDefault();
        void zoomIn({ duration: 160 });
      } else if (event.key === '-' || event.key === '_') {
        event.preventDefault();
        void zoomOut({ duration: 160 });
      } else if (event.key === '0') {
        event.preventDefault();
        void fitView({ padding: 0.25, duration: 260 });
      } else if (event.key === '1') {
        event.preventDefault();
        void zoomTo(1, { duration: 200 });
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [zoomIn, zoomOut, fitView, zoomTo, setNodeMenu, cancelConnect]);

  const onDrop = useCallback(
    async (event: React.DragEvent) => {
      event.preventDefault();
      const position = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      const kind = event.dataTransfer.getData('application/sv-node');
      if (kind) {
        addNode(kind, position);
        return;
      }

      const files = Array.from(event.dataTransfer.files);
      let offset = 0;
      for (const file of files) {
        try {
          const result = await api.uploadAsset(file);
          addAssetNode(
            result.kind === 'video'
              ? 'video_asset'
              : result.kind === 'audio'
                ? 'audio_asset'
                : 'image_asset',
            result.url,
            { x: position.x + offset * 40, y: position.y + offset * 40 },
          );
          offset += 1;
        } catch (error) {
          setToast((error as Error).message);
        }
      }
    },
    [screenToFlowPosition, addNode, addAssetNode, setToast],
  );

  return (
    <div
      className={`canvas-wrap ${handMode ? 'hand-mode' : ''}`}
      onContextMenu={(event) => event.preventDefault()}
      onDrop={onDrop}
      onDragOver={(event) => {
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
      }}
      onDoubleClick={(event) => {
        if (!(event.target as HTMLElement).classList.contains('react-flow__pane')) return;
        setMenu({ x: event.clientX, y: event.clientY });
      }}
    >
      <ReactFlow<CanvasNodeType>
        nodes={nodes}
        edges={showEdges ? edges : []}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        isValidConnection={isValidConnection}
        onMoveEnd={(_event, viewport) => setViewport(viewport)}
        onPaneClick={() => {
          setMenu(null);
          setCtx(null);
          setZoomMenu(false);
          setNodeMenu(null);
        }}
        onPaneContextMenu={(event) => {
          event.preventDefault();
          setMenu(null);
          setNodeMenu(null);
          setCtx({ x: event.clientX, y: event.clientY });
        }}
        onNodeContextMenu={(event, node) => {
          event.preventDefault();
          setCtx(null);
          setMenu(null);
          setNodeMenu(node.id);
        }}
        onSelectionChange={undefined}
        panOnDrag={handMode ? true : [1, 2]}
        selectionOnDrag={!handMode}
        selectionKeyCode="Shift"
        panOnScroll
        minZoom={0.2}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#262b36" />
        {showMiniMap && (
          <MiniMap
            pannable
            zoomable
            bgColor="#11131a"
            maskColor="rgba(8,9,12,0.72)"
            nodeColor="#3d4c74"
            nodeStrokeColor="#5b6b9c"
            position="bottom-left"
            style={{ bottom: 12, left: leftPanelOpen ? 288 : 62 }}
            onNodeClick={(_event, node) => {
              selectNodes([node.id]);
              void fitView({ nodes: [{ id: node.id }], padding: 1.5, duration: 300 });
            }}
          />
        )}
      </ReactFlow>

      {nodes.length === 0 && !loading && (
        <div className="empty-hint">
          <p>双击画布 → 创建节点</p>
          <p className="muted">或从左侧图标栏添加</p>
        </div>
      )}

      <div className="canvas-toolbar">
        <button
          className={handMode ? 'active' : ''}
          title={handMode ? '抓手模式：左键拖动画布' : '框选模式：左键框选节点，中/右键拖动画布'}
          onClick={() => setHandMode((value) => !value)}
        >
          <IconHand size={17} />
        </button>
        <button
          className={showMiniMap ? 'active' : ''}
          title="小地图"
          onClick={() => setShowMiniMap((value) => !value)}
        >
          <IconMap size={17} />
        </button>
        <button
          className={showEdges ? '' : 'active'}
          title={showEdges ? '隐藏连线' : '显示连线'}
          onClick={() => setShowEdges((value) => !value)}
        >
          <IconShare size={16} />
        </button>
        <div className="toolbar-sep" />
        <div className="zoom-select">
          <button
            className="zoom-trigger"
            title="缩放比例（⌘+ 放大 / ⌘- 缩小 / ⌘0 适配 / ⌘1 100%）"
            onClick={() => setZoomMenu((value) => !value)}
          >
            {Math.round(zoom * 100)}%
            <IconChevronDown size={12} />
          </button>
          {zoomMenu && (
            <div className="zoom-menu">
              <button
                onClick={() => {
                  void fitView({ padding: 0.25, duration: 260 });
                  setZoomMenu(false);
                }}
              >
                适配画布
              </button>
              {[25, 50, 100, 150, 200].map((percent) => (
                <button
                  key={percent}
                  className={Math.round(zoom * 100) === percent ? 'active' : ''}
                  onClick={() => {
                    void zoomTo(percent / 100, { duration: 200 });
                    setZoomMenu(false);
                  }}
                >
                  {percent}%
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      <button
        className="ai-btn"
        onClick={() => setToast('AI 对话暂未接入，先手动搭建节点')}
      >
        <IconSpark size={14} />
        与 AI 对话
      </button>

      {menu && (
        <div className="dbl-menu" style={{ left: menu.x, top: menu.y }}>
          {specs.map((spec) => (
            <button
              key={spec.type}
              onClick={() => {
                addNode(spec.type, screenToFlowPosition(menu));
                setMenu(null);
              }}
            >
              {spec.label}
            </button>
          ))}
        </div>
      )}

      {ctx && (
        <div className="ctx-menu" style={{ left: ctx.x, top: ctx.y }}>
          <button
            onClick={() => {
              void zoomIn({ duration: 160 });
              setCtx(null);
            }}
          >
            <span>放大视图</span>
            <kbd>⌘ +</kbd>
          </button>
          <button
            onClick={() => {
              void zoomOut({ duration: 160 });
              setCtx(null);
            }}
          >
            <span>缩小视图</span>
            <kbd>⌘ -</kbd>
          </button>
          <button
            onClick={() => {
              void fitView({ padding: 0.25, duration: 260 });
              setCtx(null);
            }}
          >
            <span>适配画布</span>
            <kbd>⤢ 1</kbd>
          </button>
          <button
            disabled={selectedNodes.length === 0}
            onClick={() => {
              void fitView({ nodes: selectedNodes, padding: 1.5, duration: 260 });
              setCtx(null);
            }}
          >
            <span>缩放至选中项</span>
            <kbd>⤢ 2</kbd>
          </button>
          <div className="ctx-sep" />
          {[50, 100, 200].map((percent) => (
            <button
              key={percent}
              onClick={() => {
                void zoomTo(percent / 100, { duration: 200 });
                setCtx(null);
              }}
            >
              <span>缩放至 {percent}%</span>
              <kbd>{percent === 100 ? '⌘ 1' : ''}</kbd>
            </button>
          ))}
          <div className="ctx-sep" />
          <button
            onClick={() => {
              setHandMode((value) => !value);
              setCtx(null);
            }}
          >
            <span>{handMode ? '切换为框选模式' : '切换为抓手模式'}</span>
          </button>
          <button
            onClick={() => {
              setShowMiniMap((value) => !value);
              setCtx(null);
            }}
          >
            <span>{showMiniMap ? '隐藏小地图' : '显示小地图'}</span>
          </button>
          <button
            onClick={() => {
              setShowEdges((value) => !value);
              setCtx(null);
            }}
          >
            <span>{showEdges ? '隐藏连线' : '显示连线'}</span>
          </button>
        </div>
      )}

      {pickSourceFor && (
        <div className="pick-hint">
          点击画布中的图片/视频节点，使用它的素材
          <button onClick={cancelPickSource}>取消</button>
        </div>
      )}

      {connectFrom && (
        <div className="pick-hint" style={{ top: pickSourceFor ? 52 : 16 }}>
          点击目标节点左侧的输入端口完成连线
          <button onClick={cancelConnect}>取消</button>
        </div>
      )}

      {pendingDeleteIds.length > 0 && (
        <div className="modal-mask" onClick={cancelDeleteNode}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-icon">
              <IconTrash size={18} />
            </div>
            <h3>删除节点</h3>
            <p>
              {pendingDeleteIds.length === 1
                ? `确定删除「${
                    specs.find(
                      (item) =>
                        item.type ===
                        nodes.find((node) => node.id === pendingDeleteIds[0])?.data.kind,
                    )?.label ?? '该'
                  }」节点吗？与它相连的连线会一并移除。`
                : `确定删除选中的 ${pendingDeleteIds.length} 个节点吗？相关连线会一并移除。`}
            </p>
            <div className="modal-actions">
              <button onClick={cancelDeleteNode}>取消</button>
              <button className="danger" onClick={confirmDeleteNode}>
                删除
              </button>
            </div>
          </div>
        </div>
      )}

      {assetPickerFor && (
        <div className="modal-mask" onClick={closeAssetPicker}>
          <div className="modal wide" onClick={(event) => event.stopPropagation()}>
            <h3>从资产添加</h3>
            <p className="modal-sub">选择画布中已有节点产出的图片或视频</p>
            {pickerOptions.length === 0 ? (
              <div className="picker-empty">画布中还没有可用素材</div>
            ) : (
              <div className="picker-grid">
                {pickerOptions.map((option) => (
                  <button
                    key={option.node.id}
                    className="picker-tile"
                    onClick={() => setNodeAsset(assetPickerFor, option.url as string)}
                  >
                    {option.isVideo ? (
                      <video
                        src={`${option.url}#t=0.1`}
                        muted
                        playsInline
                        preload="metadata"
                      />
                    ) : (
                      <img src={option.url} alt={option.label} />
                    )}
                    <span>{option.label}</span>
                  </button>
                ))}
              </div>
            )}
            <div className="modal-actions">
              <button onClick={closeAssetPicker}>取消</button>
            </div>
          </div>
        </div>
      )}

      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}

function Shell() {
  const addNode = useEditorStore((state) => state.addNode);
  const leftPanelOpen = useEditorStore((state) => state.leftPanelOpen);
  const { screenToFlowPosition } = useReactFlow();
  const bodyRef = useRef<HTMLDivElement>(null);

  const addAtCenter = useCallback(
    (kind: string) => {
      const rect = bodyRef.current?.getBoundingClientRect();
      const point = rect
        ? { x: rect.right - rect.width / 3, y: rect.top + rect.height / 2 }
        : { x: 0, y: 0 };
      addNode(kind, screenToFlowPosition(point));
    },
    [addNode, screenToFlowPosition],
  );

  return (
    <div className="app">
      <TopBar />
      <div className="app-body" ref={bodyRef}>
        <Flow />
        <div className={`left-drawer ${leftPanelOpen ? '' : 'closed'}`}>
          <AssetPanel />
          <NodeRail onAdd={addAtCenter} />
        </div>
      </div>
    </div>
  );
}

export default function CanvasPage() {
  const loadSpecs = useEditorStore((state) => state.loadSpecs);
  const init = useEditorStore((state) => state.init);
  const loading = useEditorStore((state) => state.loading);

  useEffect(() => {
    void (async () => {
      try {
        await loadSpecs();
        await init();
      } catch (error) {
        console.error(error);
      }
    })();
  }, [loadSpecs, init]);

  return (
    <ReactFlowProvider>
      <Shell />
      {loading && <div className="loading-mask">加载画布…</div>}
    </ReactFlowProvider>
  );
}
