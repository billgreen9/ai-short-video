import {
  Background,
  BackgroundVariant,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  useViewport,
  type EdgeTypes,
  type NodeTypes,
} from '@xyflow/react';
import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';

import * as api from '../lib/api';
import { AiChatDrawer } from '../components/AiChatDrawer';
import { AssetPanel } from '../components/AssetPanel';
import { CanvasEdge } from '../components/CanvasEdge';
import { CanvasNode } from '../components/CanvasNode';
import { MediaComposer } from '../components/MediaComposer';
import { NodeRail } from '../components/NodeRail';
import { SafeImage } from '../components/SafeImage';
import { TopBar } from '../components/TopBar';
import {
  IconCursor,
  IconHand,
  IconMap,
  IconShare,
  IconSpark,
  IconTrash,
} from '../components/icons';
import { useEditorStore, type CanvasNode as CanvasNodeType } from '../store/editorStore';

const nodeTypes = { canvas: CanvasNode } as unknown as NodeTypes;
const edgeTypes = { canvas: CanvasEdge } as unknown as EdgeTypes;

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
  const pendingRegenerateId = useEditorStore((state) => state.pendingRegenerateId);
  const cancelRegenerate = useEditorStore((state) => state.cancelRegenerate);
  const confirmRegenerate = useEditorStore((state) => state.confirmRegenerate);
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
  const leftPanelWidth = useEditorStore((state) => state.leftPanelWidth);
  const composerFor = useEditorStore((state) => state.composerFor);
  const openComposer = useEditorStore((state) => state.openComposer);
  const closeComposer = useEditorStore((state) => state.closeComposer);
  const setAiOpen = useEditorStore((state) => state.setAiOpen);

  const { screenToFlowPosition, fitView, zoomIn, zoomOut, zoomTo } = useReactFlow();
  const { zoom } = useViewport();
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [ctx, setCtx] = useState<{ x: number; y: number } | null>(null);
  const [handMode, setHandMode] = useState(false);
  const [showMiniMap, setShowMiniMap] = useState(false);
  const [showEdges, setShowEdges] = useState(true);
  const [zoomMenu, setZoomMenu] = useState(false);
  const [deleteFromCloud, setDeleteFromCloud] = useState(false);
  const selectedNodes = nodes.filter((node) => node.selected);

  useEffect(() => {
    if (pendingDeleteIds.length > 0) setDeleteFromCloud(false);
  }, [pendingDeleteIds]);

  const CLOUD_MEDIA_KINDS = new Set([
    'image_gen',
    'video_gen',
    'timeline',
    'image_asset',
    'video_asset',
    'audio_asset',
  ]);
  const pendingHasCloudMedia = nodes.some(
    (node) => pendingDeleteIds.includes(node.id) && CLOUD_MEDIA_KINDS.has(node.data.kind),
  );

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

  // 画布空白处粘贴图片：上传后生成素材节点
  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;
      const files = Array.from(event.clipboardData?.files ?? []).filter((file) =>
        file.type.startsWith('image/'),
      );
      if (!files.length) return;
      event.preventDefault();
      void (async () => {
        const base = screenToFlowPosition({
          x: window.innerWidth / 2,
          y: window.innerHeight / 2,
        });
        let offset = 0;
        for (const file of files) {
          try {
            const result = await api.uploadAsset(file);
            addAssetNode('image_asset', result.url, {
              x: base.x + offset * 40,
              y: base.y + offset * 40,
            });
            offset += 1;
          } catch (error) {
            setToast((error as Error).message);
          }
        }
      })();
    };
    window.addEventListener('paste', onPaste);
    return () => window.removeEventListener('paste', onPaste);
  }, [screenToFlowPosition, addAssetNode, setToast]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenu(null);
        setCtx(null);
        setZoomMenu(false);
        setNodeMenu(null);
        closeComposer();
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
  }, [zoomIn, zoomOut, fitView, zoomTo, setNodeMenu, closeComposer, cancelConnect]);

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
        edgeTypes={edgeTypes}
        defaultEdgeOptions={{ type: 'canvas' }}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        isValidConnection={isValidConnection}
        onMoveEnd={(_event, viewport) => setViewport(viewport)}
        onNodeClick={(_event, node) => {
          if (pickSourceFor || connectFrom) return;
          if (node.data.kind === 'image_gen' || node.data.kind === 'video_gen') {
            openComposer(node.id);
          }
        }}
        onPaneClick={() => {
          setMenu(null);
          setCtx(null);
          setZoomMenu(false);
          setNodeMenu(null);
          closeComposer();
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
        onSelectionChange={({ nodes: selectedNodes }) => {
          if (pickSourceFor || connectFrom || selectedNodes.length !== 1) return;
          const selected = selectedNodes[0];
          if (selected.data.kind === 'video_gen') openComposer(selected.id);
        }}
        panOnDrag={handMode ? true : [1, 2]}
        selectionOnDrag={!handMode}
        selectionKeyCode="Shift"
        panOnScroll
        minZoom={0.05}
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
            style={{ bottom: 62, left: leftPanelOpen ? leftPanelWidth + 52 : 10 }}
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

      <div
        className="canvas-toolbar"
        style={{ left: leftPanelOpen ? leftPanelWidth + 52 : 10 }}
      >
        <button
          className={showMiniMap ? '' : 'active'}
          title={
            handMode
              ? '抓手模式：左键拖动画布，点击切回选择'
              : '选择模式：左键框选，点击切换抓手'
          }
          onClick={() => {
            if (showMiniMap) {
              setShowMiniMap(false);
              setHandMode(false);
              return;
            }
            setHandMode((value) => !value);
          }}
        >
          {handMode ? <IconHand size={17} /> : <IconCursor size={16} />}
        </button>
        <button
          className={showMiniMap ? 'active' : ''}
          title={showMiniMap ? '收起小地图' : '展开小地图'}
          onClick={() =>
            setShowMiniMap((value) => {
              if (!value) setHandMode(false);
              return !value;
            })
          }
        >
          <IconMap size={16} />
        </button>
        <button
          title={showEdges ? '隐藏连接线' : '显示连接线'}
          onClick={() => setShowEdges((value) => !value)}
        >
          <IconShare size={15} />
        </button>
        <div className="toolbar-sep" />
        <div className="zoom-select">
          <button
            className="zoom-trigger"
            title="缩放比例（⌘+ 放大 / ⌘- 缩小 / ⌘0 适配 / ⌘1 100%）"
            onClick={() => setZoomMenu((value) => !value)}
          >
            {Math.round(zoom * 100)}%
          </button>
          {zoomMenu && (
            <div className="zoom-menu">
              <button
                onClick={() => {
                  void zoomIn({ duration: 160 });
                  setZoomMenu(false);
                }}
              >
                <span>放大</span>
                <kbd>⌘ +</kbd>
              </button>
              <button
                onClick={() => {
                  void zoomOut({ duration: 160 });
                  setZoomMenu(false);
                }}
              >
                <span>缩小</span>
                <kbd>⌘ -</kbd>
              </button>
              <button
                onClick={() => {
                  void fitView({ padding: 0.25, duration: 260 });
                  setZoomMenu(false);
                }}
              >
                <span>适配画布</span>
                <kbd>⌘ 0</kbd>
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
                  <span>{percent}%</span>
                  {percent === 100 && <kbd>⌘ 1</kbd>}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      <button className="ai-btn" title="打开 AI 对话" onClick={() => setAiOpen(true)}>
        <IconSpark size={14} />
        与 AI 对话
      </button>

      <AiChatDrawer />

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
            {pendingHasCloudMedia && (
              <label className="modal-check">
                <input
                  type="checkbox"
                  checked={deleteFromCloud}
                  onChange={(event) => setDeleteFromCloud(event.target.checked)}
                />
                同时从云盘删除相关图片/视频
              </label>
            )}
            <div className="modal-actions">
              <button onClick={cancelDeleteNode}>取消</button>
              <button className="danger" onClick={() => void confirmDeleteNode(deleteFromCloud)}>
                删除
              </button>
            </div>
          </div>
        </div>
      )}

      {pendingRegenerateId && (
        <div className="modal-mask" onClick={cancelRegenerate}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-icon">
              <IconSpark size={18} />
            </div>
            <h3>重新生成</h3>
            <p>
              「
              {specs.find(
                (item) =>
                  item.type ===
                  nodes.find((node) => node.id === pendingRegenerateId)?.data.kind,
              )?.label ?? '该'}
              」已有生成结果，重新生成会新增一个版本，原结果会保留在历史版本中。
            </p>
            <div className="modal-actions">
              <button onClick={cancelRegenerate}>取消</button>
              <button className="primary" onClick={() => void confirmRegenerate()}>
                重新生成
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
                      <SafeImage src={option.url} alt={option.label} />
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

      <MediaComposer />

      {toast && (
        <div className="toast" style={composerFor ? { bottom: 210 } : undefined}>
          {toast}
        </div>
      )}
    </div>
  );
}

function Shell() {
  const addNode = useEditorStore((state) => state.addNode);
  const leftPanelOpen = useEditorStore((state) => state.leftPanelOpen);
  const leftPanelWidth = useEditorStore((state) => state.leftPanelWidth);
  const setLeftPanelWidth = useEditorStore((state) => state.setLeftPanelWidth);
  const { screenToFlowPosition } = useReactFlow();
  const bodyRef = useRef<HTMLDivElement>(null);
  const resizeRef = useRef<{ startX: number; base: number } | null>(null);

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

  const startResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    resizeRef.current = { startX: event.clientX, base: leftPanelWidth };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onResizeMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const resize = resizeRef.current;
    if (!resize) return;
    setLeftPanelWidth(resize.base + event.clientX - resize.startX);
  };

  const endResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!resizeRef.current) return;
    resizeRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  return (
    <div className="app">
      <TopBar />
      <div className="app-body" ref={bodyRef}>
        <Flow />
        <div
          className={`left-drawer ${leftPanelOpen ? '' : 'closed'}`}
          style={{ width: leftPanelWidth + 44 }}
        >
          <AssetPanel />
          <NodeRail onAdd={addAtCenter} />
          {leftPanelOpen && (
            <div
              className="drawer-resizer"
              title="拖动调整资产面板宽度"
              onPointerDown={startResize}
              onPointerMove={onResizeMove}
              onPointerUp={endResize}
              onPointerCancel={endResize}
            />
          )}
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
