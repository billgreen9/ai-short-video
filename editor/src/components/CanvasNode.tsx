import { Handle, Position, type NodeProps } from '@xyflow/react';
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import { createPortal } from 'react-dom';

import {
  IconChecks,
  IconCopy,
  IconCursor,
  IconFolder,
  IconImage,
  IconMore,
  IconPlus,
  IconRetry,
  IconSpark,
  IconStop,
  IconTrash,
  IconUpload,
  IconVideoBox,
} from './icons';
import { SafeImage } from './SafeImage';
import { useEditorStore, type CanvasNode as CanvasNodeType } from '../store/editorStore';
import { TypeIcon } from './typeIcons';

/** 竖排图标栏可创建的节点类型（+ 按钮菜单用） */
const RAIL_KINDS = ['text', 'image_asset', 'image_gen', 'video_gen', 'audio_asset', 'note'];

const STATUS_LABEL: Record<string, string> = {
  idle: '待生成',
  pending: '排队中',
  running: '生成中',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
};

export function CanvasNode({ id, data, selected }: NodeProps<CanvasNodeType>) {
  const specs = useEditorStore((state) => state.specs);
  const run = useEditorStore((state) => state.runs[id]);
  const versions = useEditorStore((state) => state.histories[id]);
  const updateNodeData = useEditorStore((state) => state.updateNodeData);
  const requestRunNode = useEditorStore((state) => state.requestRunNode);
  const runNode = useEditorStore((state) => state.runNode);
  const cancelRun = useEditorStore((state) => state.cancelRun);
  const loadHistory = useEditorStore((state) => state.loadHistory);
  const deleteVersion = useEditorStore((state) => state.deleteVersion);
  const uploadIntoNode = useEditorStore((state) => state.uploadIntoNode);
  const requestDeleteNode = useEditorStore((state) => state.requestDeleteNode);
  const openAssetPicker = useEditorStore((state) => state.openAssetPicker);
  const startPickSource = useEditorStore((state) => state.startPickSource);
  const setNodeAsset = useEditorStore((state) => state.setNodeAsset);
  const pickSourceFor = useEditorStore((state) => state.pickSourceFor);
  const setToast = useEditorStore((state) => state.setToast);
  const nodeMenuId = useEditorStore((state) => state.nodeMenuId);
  const setNodeMenu = useEditorStore((state) => state.setNodeMenu);
  const nodes = useEditorStore((state) => state.nodes);
  const edges = useEditorStore((state) => state.edges);
  const runs = useEditorStore((state) => state.runs);
  const connectFrom = useEditorStore((state) => state.connectFrom);
  const startConnect = useEditorStore((state) => state.startConnect);
  const cancelConnect = useEditorStore((state) => state.cancelConnect);
  const completeConnect = useEditorStore((state) => state.completeConnect);
  const composerFor = useEditorStore((state) => state.composerFor);
  const addNode = useEditorStore((state) => state.addNode);
  const onConnect = useEditorStore((state) => state.onConnect);

  const fileRef = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const addMenuRef = useRef<HTMLDivElement>(null);
  const menuOpen = nodeMenuId === id;
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [addMenuPort, setAddMenuPort] = useState<string | null>(null);

  // 历史版本浮层：悬停素材预览时并排展示，点击勾选默认版本
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versionsAnchor, setVersionsAnchor] = useState<{
    left: number;
    right: number;
    top: number;
    bottom: number;
    width: number;
  } | null>(null);
  const [versionsSize, setVersionsSize] = useState<number | null>(null);
  const [versionMenu, setVersionMenu] = useState<{
    x: number;
    y: number;
    runId: number;
    deleteFiles: boolean;
  } | null>(null);
  const versionsPopRef = useRef<HTMLDivElement>(null);
  const versionMenuRef = useRef<HTMLDivElement>(null);
  const versionsOpenTimer = useRef<number | null>(null);
  const versionsCloseTimer = useRef<number | null>(null);

  const openVersions = (anchor: HTMLElement) => {
    if ((run?.historyCount ?? 0) < 2) return;
    const rect = anchor.getBoundingClientRect();
    if (versionsCloseTimer.current) window.clearTimeout(versionsCloseTimer.current);
    if (versionsOpenTimer.current) window.clearTimeout(versionsOpenTimer.current);
    versionsOpenTimer.current = window.setTimeout(() => {
      setVersionsAnchor({
        left: rect.left,
        right: rect.right,
        top: rect.top,
        bottom: rect.bottom,
        width: rect.width,
      });
      setVersionsOpen(true);
      void loadHistory(id);
    }, 220);
  };

  const handleDeleteVersion = async (runId: number, deleteFiles: boolean) => {
    const remaining = (versions ?? []).filter((item) => item.run_id !== runId).length;
    if (remaining < 2) setVersionsOpen(false);
    await deleteVersion(id, runId, deleteFiles);
  };

  const scheduleVersionsClose = () => {
    if (versionsOpenTimer.current) window.clearTimeout(versionsOpenTimer.current);
    if (versionsCloseTimer.current) window.clearTimeout(versionsCloseTimer.current);
    versionsCloseTimer.current = window.setTimeout(() => setVersionsOpen(false), 200);
  };

  const cancelVersionsClose = () => {
    if (versionsCloseTimer.current) window.clearTimeout(versionsCloseTimer.current);
  };

  useEffect(() => {
    if (!versionsOpen) return;
    const target = versionsPopRef.current;
    const isInside = (event: Event) =>
      target?.contains(event.target as Node) ||
      versionMenuRef.current?.contains(event.target as Node);
    const onDown = (event: MouseEvent) => {
      if (isInside(event)) return;
      setVersionsOpen(false);
    };
    const onWheel = (event: WheelEvent) => {
      if (isInside(event)) return;
      setVersionsOpen(false);
    };
    const hide = () => setVersionsOpen(false);
    window.addEventListener('mousedown', onDown);
    window.addEventListener('wheel', onWheel, true);
    window.addEventListener('scroll', hide, true);
    window.addEventListener('resize', hide);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('wheel', onWheel, true);
      window.removeEventListener('scroll', hide, true);
      window.removeEventListener('resize', hide);
    };
  }, [versionsOpen]);

  // 弹层高度随素材纵横比变化，量出实际高度后再做翻转/贴边定位
  useLayoutEffect(() => {
    if (!versionsOpen) {
      setVersionsSize(null);
      return;
    }
    const el = versionsPopRef.current;
    if (!el) return;
    const update = () => setVersionsSize(el.offsetHeight);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [versionsOpen, versions?.length]);

  useEffect(() => {
    if (!versionMenu) return;
    const onDown = (event: MouseEvent) => {
      if (!versionMenuRef.current?.contains(event.target as Node)) setVersionMenu(null);
    };
    const hide = () => setVersionMenu(null);
    window.addEventListener('mousedown', onDown);
    window.addEventListener('wheel', hide, true);
    window.addEventListener('scroll', hide, true);
    window.addEventListener('resize', hide);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('wheel', hide, true);
      window.removeEventListener('scroll', hide, true);
      window.removeEventListener('resize', hide);
    };
  }, [versionMenu]);

  useEffect(() => {
    if (!versionsOpen) setVersionMenu(null);
  }, [versionsOpen]);

  useEffect(
    () => () => {
      if (versionsOpenTimer.current) window.clearTimeout(versionsOpenTimer.current);
      if (versionsCloseTimer.current) window.clearTimeout(versionsCloseTimer.current);
    },
    [],
  );

  const selectedRunId = data.selectedRunId;
  const isMediaGenKind = data.kind === 'image_gen' || data.kind === 'video_gen';
  const busyForPreview = run?.status === 'pending' || run?.status === 'running';
  useEffect(() => {
    if (!isMediaGenKind || versions) return;
    const needHistory =
      versionsOpen ||
      Boolean(selectedRunId) ||
      (busyForPreview && (run?.historyCount ?? 0) > 0);
    if (!needHistory) return;
    void loadHistory(id);
  }, [
    isMediaGenKind,
    versions,
    versionsOpen,
    selectedRunId,
    busyForPreview,
    run?.historyCount,
    id,
    loadHistory,
  ]);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setNodeMenu(null);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [menuOpen]);

  useEffect(() => {
    if (!addMenuPort) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement;
      if (addMenuRef.current?.contains(target)) return;
      if (target.closest('.react-flow__handle')) return;
      setAddMenuPort(null);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [addMenuPort]);

  const spec = specs.find((item) => item.type === data.kind);
  if (!spec) {
    return <div className="node-card">未知节点：{data.kind}</div>;
  }

  const status = run?.status ?? 'idle';
  const busy = status === 'pending' || status === 'running';
  const isGenerative = data.kind === 'image_gen' || data.kind === 'video_gen';
  const isTimeline = data.kind === 'timeline';
  const isNote = data.kind === 'note';
  const isAudio = data.kind === 'audio_asset';
  const isAsset = data.kind === 'image_asset' || data.kind === 'video_asset' || isAudio;
  const selectedVersion =
    selectedRunId && versions ? versions.find((item) => item.run_id === selectedRunId) : undefined;
  // 生成过程中 run.output 尚未产出时，退回最近一次成功的版本，保证预览不闪空
  const mediaUrl = isAsset
    ? data.assetUrl
    : (selectedVersion?.output?.url ?? run?.output?.url ?? versions?.[0]?.output?.url);
  const previewUrl = isAudio ? undefined : mediaUrl;
  const isVideo = data.kind === 'video_asset' || isTimeline || run?.output?.kind === 'video';
  const isPickingTarget = pickSourceFor === id;
  const canBePicked = Boolean(mediaUrl) && pickSourceFor !== null && pickSourceFor !== id;
  const isImageGen = data.kind === 'image_gen';
  const isVideoGen = data.kind === 'video_gen';
  const isMediaGen = isImageGen || isVideoGen;
  const sameKindIndex = isMediaGen
    ? nodes.filter((node) => node.data.kind === data.kind).findIndex((node) => node.id === id) + 1
    : 0;
  const defaultTitle = isMediaGen ? `${spec.label} ${sameKindIndex}` : spec.label;
  const title = (data.title ?? '').trim() || defaultTitle;

  const startEditTitle = () => {
    setTitleDraft(title);
    setEditingTitle(true);
  };

  const commitTitle = () => {
    const next = titleDraft.trim();
    updateNodeData(id, { title: next && next !== defaultTitle ? next : undefined });
    setEditingTitle(false);
  };

  const copyPrompt = async () => {
    setNodeMenu(null);
    try {
      await navigator.clipboard.writeText(data.prompt ?? '');
      setToast('提示词已复制');
    } catch {
      setToast('复制失败，请手动选择文本复制');
    }
  };

  const handleCardClick = (event: ReactMouseEvent) => {
    if (!canBePicked || !pickSourceFor || !mediaUrl) return;
    const target = event.target as HTMLElement;
    if (target.closest('button, input, textarea, select, .react-flow__handle')) return;
    setNodeAsset(pickSourceFor, mediaUrl);
  };

  const createLinkedNode = (sourcePort: string, kind: string) => {
    setAddMenuPort(null);
    const self = nodes.find((node) => node.id === id);
    if (!self) return;
    const outPort = spec.outputs.find((port) => port.port === sourcePort);
    const targetSpec = specs.find((item) => item.type === kind);
    const inPort =
      targetSpec?.inputs.find((input) => input.type === 'any' || input.type === outPort?.type) ??
      targetSpec?.inputs[0];
    const newId = addNode(kind, { x: self.position.x + 360, y: self.position.y + 20 });
    if (inPort) {
      onConnect({ source: id, sourceHandle: sourcePort, target: newId, targetHandle: inPort.port });
    } else if (kind !== 'note') {
      setToast('已新建节点，但没有兼容的输入端口，未连线');
    }
  };

  const sourceKindOf = (edge: { source: string }) =>
    nodes.find((node) => node.id === edge.source)?.data.kind;
  const clipEdges = isTimeline ? edges.filter((edge) => edge.target === id) : [];
  const clipNodes = clipEdges
    .filter((edge) => ['video_asset', 'video_gen', 'timeline'].includes(sourceKindOf(edge) ?? ''))
    .map((edge) => nodes.find((node) => node.id === edge.source))
    .filter((node): node is CanvasNodeType => Boolean(node));
  const audioNode = nodes.find(
    (node) =>
      node.id === clipEdges.find((edge) => sourceKindOf(edge) === 'audio_asset')?.source,
  );

  let versionsOverlay = null;
  let versionsMenuOverlay = null;
  if (isMediaGenKind && versionsOpen && versionsAnchor) {
    // 版本卡片宽度 = 预览宽度 × 0.8（宁窄勿宽），高度按素材自身纵横比自然收缩
    const CARD_W = Math.max(120, Math.min(Math.round(versionsAnchor.width * 0.8), 420));
    const pad = 10;
    const gap = 8;
    const list = versions ?? [];
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const height = versionsSize ?? 220;
    const contentW =
      Math.max(1, list.length) * CARD_W + Math.max(0, list.length - 1) * gap + pad * 2;
    const width = Math.min(contentW, Math.min(960, vw - 24));
    let left = versionsAnchor.right + 12;
    let top = versionsAnchor.top;
    if (left + width > vw - 12) {
      const flip = versionsAnchor.left - width - 12;
      if (flip >= 12) {
        left = flip;
      } else {
        // 两侧都放不下（窄视口）：改放预览下方或上方
        left = Math.max(12, Math.min(versionsAnchor.left, vw - 12 - width));
        const below = versionsAnchor.bottom + 12;
        top = below + height <= vh - 12 ? below : versionsAnchor.top - height - 12;
      }
    }
    left = Math.max(12, Math.min(left, vw - 12 - width));
    top = Math.max(12, Math.min(top, vh - 12 - height));
    const activeId = selectedRunId ?? list[0]?.run_id ?? null;
    versionsOverlay = createPortal(
      <div
        className="versions-pop"
        ref={versionsPopRef}
        style={{ left, top, width }}
        onMouseEnter={cancelVersionsClose}
        onMouseLeave={scheduleVersionsClose}
      >
        <div className="versions-head">
          <span>历史版本 · {list.length}</span>
          <span>点击勾选默认版本</span>
        </div>
        {versions === undefined ? (
          <div className="versions-empty">加载中…</div>
        ) : list.length === 0 ? (
          <div className="versions-empty">暂无历史版本</div>
        ) : (
          <div className="versions-strip">
            {list.map((item) => {
              const url = item.output?.url;
              if (!url) return null;
              const active = item.run_id === activeId;
              return (
                <button
                  key={item.run_id}
                  className={`version-card ${active ? 'is-active' : ''}`}
                  style={{ flex: `0 0 ${CARD_W}px`, width: CARD_W }}
                  title={active ? '当前默认版本' : '设为默认版本'}
                  onClick={() => updateNodeData(id, { selectedRunId: item.run_id })}
                  onContextMenu={(event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    setVersionMenu({
                      x: event.clientX,
                      y: event.clientY,
                      runId: item.run_id,
                      deleteFiles: false,
                    });
                  }}
                >
                  <span className="version-media">
                    {item.output?.kind === 'video' ? (
                      <video src={url} muted loop autoPlay playsInline preload="metadata" />
                    ) : (
                      <SafeImage src={url} alt="" />
                    )}
                  </span>
                  <span className={`version-check ${active ? 'is-on' : ''}`}>
                    {active && <IconChecks size={10} />}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>,
      document.body,
    );
  }

  if (versionMenu) {
    const MENU_W = 148;
    const MENU_H = 42;
    const menuLeft = Math.max(8, Math.min(versionMenu.x, window.innerWidth - 8 - MENU_W));
    const menuTop = Math.max(8, Math.min(versionMenu.y, window.innerHeight - 8 - MENU_H));
    versionsMenuOverlay = createPortal(
      <div
        className="versions-menu"
        ref={versionMenuRef}
        style={{ left: menuLeft, top: menuTop }}
        onMouseEnter={cancelVersionsClose}
      >
        <button
          className="danger"
          onClick={() => {
            const { runId, deleteFiles } = versionMenu;
            setVersionMenu(null);
            void handleDeleteVersion(runId, deleteFiles);
          }}
        >
          <IconTrash size={12} />
          删除当前的图
        </button>
        <label className="versions-check">
          <input
            type="checkbox"
            checked={versionMenu.deleteFiles}
            onChange={(event) =>
              setVersionMenu({ ...versionMenu, deleteFiles: event.target.checked })
            }
          />
          同时从云盘删除
        </label>
      </div>,
      document.body,
    );
  }

  return (
    <div
      className={`node-card ${isMediaGen ? 'media-card' : ''} ${isNote ? 'note-card' : ''} ${
        isTimeline ? 'timeline-card' : ''
      } ${selected ? 'is-selected' : ''} ${busy ? 'is-busy' : ''} ${
        canBePicked ? 'is-pickable' : ''
      } ${isPickingTarget ? 'is-picking' : ''} ${composerFor === id ? 'is-composing' : ''}`}
      onClick={handleCardClick}
    >
      <header className={`node-header ${isMediaGen ? 'media-header' : ''}`}>
        <span className={`dot status-${status}`} />
        {isMediaGen ? (
          <span className="media-badge">
            {isVideoGen ? <IconVideoBox size={10} /> : <IconImage size={10} />}
          </span>
        ) : (
          <TypeIcon kind={data.kind} size={12} />
        )}
        {editingTitle ? (
          <input
            className="node-title-input nodrag"
            value={titleDraft}
            autoFocus
            onChange={(event) => setTitleDraft(event.target.value)}
            onBlur={commitTitle}
            onKeyDown={(event) => {
              if (event.key === 'Enter') commitTitle();
              if (event.key === 'Escape') setEditingTitle(false);
            }}
          />
        ) : (
          <span
            className="node-title is-editable"
            title="点击修改标题"
            onClick={(event) => {
              event.stopPropagation();
              startEditTitle();
            }}
          >
            {title}
          </span>
        )}
        {!isNote && (
          <span className="node-status">
            {STATUS_LABEL[status] ?? status}
            {busy && <i className="spinner" />}
          </span>
        )}
        <button
          className="node-menu-btn nodrag"
          title="节点菜单"
          onClick={(event) => {
            event.stopPropagation();
            setNodeMenu(menuOpen ? null : id);
          }}
        >
          <IconMore size={14} />
        </button>
      </header>

      {menuOpen && (
        <div className="node-menu nodrag" ref={menuRef}>
          {isAsset && (
            <>
              <button
                onClick={() => {
                  setNodeMenu(null);
                  fileRef.current?.click();
                }}
              >
                <IconUpload size={13} />
                上传{isAudio ? '音频' : isVideo ? '视频' : '图片'}
              </button>
              <button
                onClick={() => {
                  setNodeMenu(null);
                  openAssetPicker(id);
                }}
              >
                <IconFolder size={13} />
                从资产添加
              </button>
              <button
                onClick={() => {
                  setNodeMenu(null);
                  startPickSource(id);
                }}
              >
                <IconCursor size={13} />
                从画布选择
              </button>
              <div className="menu-sep" />
            </>
          )}

          {(isGenerative || isTimeline) && (
            <>
              {busy ? (
                <button
                  onClick={() => {
                    setNodeMenu(null);
                    void cancelRun(id);
                  }}
                >
                  <IconStop size={12} />
                  取消生成
                </button>
              ) : (
                <button
                  onClick={() => {
                    setNodeMenu(null);
                    void requestRunNode(id);
                  }}
                >
                  <IconSpark size={13} />
                  {isTimeline
                    ? status === 'succeeded'
                      ? '重新合成'
                      : '合成视频'
                    : status === 'succeeded'
                      ? '重新生成'
                      : '生成'}
                </button>
              )}
              <button onClick={() => void copyPrompt()}>
                <IconCopy size={13} />
                复制提示词
              </button>
              <div className="menu-sep" />
            </>
          )}

          {(data.kind === 'text' || isNote) && (
            <>
              <button onClick={() => void copyPrompt()}>
                <IconCopy size={13} />
                复制提示词
              </button>
              <div className="menu-sep" />
            </>
          )}

          <button
            className="danger"
            onClick={() => {
              setNodeMenu(null);
              requestDeleteNode(id);
            }}
          >
            <IconTrash size={13} />
            删除
          </button>
        </div>
      )}

      <div className="node-body">
        {isMediaGen && (
          <div
            className={`media-frame nodrag ${busy ? 'is-busy' : ''}`}
            onMouseEnter={(event) => openVersions(event.currentTarget)}
            onMouseLeave={scheduleVersionsClose}
          >
            {previewUrl ? (
              isVideoGen ? (
                <video
                  className="media-preview-video"
                  src={previewUrl}
                  muted
                  loop
                  autoPlay
                  playsInline
                  preload="metadata"
                />
              ) : (
                <SafeImage src={previewUrl} alt={title} />
              )
            ) : (
              <div className="media-frame-empty">
                {isVideoGen ? <IconVideoBox size={22} /> : <IconImage size={22} />}
              </div>
            )}
            {(run?.historyCount ?? 0) >= 2 && (
              <button
                className="version-badge"
                title={`共 ${run?.historyCount} 个历史版本，悬停查看或点击勾选`}
                onClick={(event) => {
                  event.stopPropagation();
                  if (versionsOpen) {
                    setVersionsOpen(false);
                    return;
                  }
                  const frame = event.currentTarget.closest('.media-frame');
                  if (!frame) return;
                  const rect = frame.getBoundingClientRect();
                  setVersionsAnchor({
                    left: rect.left,
                    right: rect.right,
                    top: rect.top,
                    bottom: rect.bottom,
                    width: rect.width,
                  });
                  setVersionsOpen(true);
                  void loadHistory(id);
                }}
              >
                {run?.historyCount}
              </button>
            )}
          </div>
        )}

        {(data.kind === 'text' || isNote) && (
          <textarea
            className={`prompt nodrag ${isNote ? 'note-input' : ''}`}
            rows={data.kind === 'text' || isNote ? 5 : 3}
            placeholder={
              isNote
                ? '记录想法、分镜草稿…'
                : data.kind === 'text'
                  ? '输入提示词…'
                  : '补充提示词（可与上游文本拼接）'
            }
            value={data.prompt}
            onChange={(event) => updateNodeData(id, { prompt: event.target.value })}
          />
        )}

        {isTimeline && (
          <div className="timeline-box">
            <div className="tl-row tl-head">
              <span>视频片段 · {clipNodes.length}</span>
              <span>按连线顺序拼接</span>
            </div>
            {clipNodes.length === 0 && (
              <div className="tl-empty">把视频节点的输出连到「视频片段」端口</div>
            )}
            {clipNodes.map((clip, index) => (
              <div className="tl-row" key={clip.id}>
                <span className="tl-index">{index + 1}</span>
                <span className="tl-name">
                  {specs.find((item) => item.type === clip.data.kind)?.label ?? clip.data.kind}
                </span>
                <span className="tl-state">
                  {STATUS_LABEL[runs[clip.id]?.status ?? 'idle']}
                </span>
              </div>
            ))}
            <div className="tl-row">
              <span className="tl-index">♪</span>
              <span className="tl-name">{audioNode ? '已连接音频' : '未连接音频（可选）'}</span>
            </div>
          </div>
        )}

        {isAudio &&
          (data.assetUrl ? (
            <audio className="audio-player nodrag" controls src={data.assetUrl} />
          ) : (
            <div className="placeholder">上传音频文件（mp3 / wav / m4a）</div>
          ))}

        {!isMediaGen &&
          previewUrl &&
          (isVideo ? (
            <video className="preview" src={previewUrl} muted controls preload="metadata" />
          ) : (
            <SafeImage className="preview" src={previewUrl} alt="生成结果" />
          ))}

        {isAsset && !isAudio && !previewUrl && (
          <div className="placeholder">拖入文件，或点击下方按钮上传</div>
        )}
      </div>

      {!isMediaGen && !isNote && (
        <footer className="node-footer">
        {isAsset && (
          <>
            <input
              ref={fileRef}
              type="file"
              hidden
              accept={isAudio ? 'audio/*' : data.kind === 'video_asset' ? 'video/*' : 'image/*'}
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void uploadIntoNode(id, file);
                event.target.value = '';
              }}
            />
            <button className="ghost nodrag" onClick={() => fileRef.current?.click()}>
              {data.assetUrl ? '替换素材' : '上传素材'}
            </button>
          </>
        )}

        {isTimeline && (
          <button className="primary nodrag" disabled={busy} onClick={() => void requestRunNode(id)}>
            {busy
              ? '合成中…'
              : status === 'succeeded'
                ? '重新合成'
                : '合成视频'}
          </button>
        )}

        {run?.elapsedMs ? <span className="elapsed">{(run.elapsedMs / 1000).toFixed(1)}s</span> : null}
        </footer>
      )}

      {run?.error ? (
        <div className="node-error" title={run.error}>
          <span className="node-error-text">{run.error}</span>
          {isMediaGen && status === 'failed' && (
            <button
              className="node-retry nodrag"
              title="重新执行本节点"
              onClick={(event) => {
                event.stopPropagation();
                void runNode(id);
              }}
            >
              <IconRetry size={11} />
              重试
            </button>
          )}
        </div>
      ) : null}

      {spec.inputs.map((port, index) => (
        <Handle
          key={port.port}
          id={port.port}
          type="target"
          position={Position.Left}
          className={connectFrom ? 'handle-ready' : ''}
          style={{ top: 62 + index * 28 }}
          onClick={(event) => {
            if (!connectFrom) return;
            event.stopPropagation();
            completeConnect(id, port.port);
          }}
        />
      ))}

      {spec.outputs.map((port, index) => (
        <Handle
          key={port.port}
          id={port.port}
          type="source"
          position={Position.Right}
          className={`handle-plus ${
            connectFrom?.source === id && connectFrom.sourceHandle === port.port
              ? 'handle-active'
              : ''
          }`}
          style={{ top: 62 + index * 28 }}
          title="点击后新建节点并自动连线"
          onClick={(event) => {
            event.stopPropagation();
            if (connectFrom) cancelConnect();
            setAddMenuPort((current) => (current === port.port ? null : port.port));
          }}
        >
          <IconPlus size={10} />
        </Handle>
      ))}

      {addMenuPort && (
        <div
          className="add-menu nodrag"
          ref={addMenuRef}
          style={{ top: 62 + spec.outputs.findIndex((port) => port.port === addMenuPort) * 28 - 14 }}
        >
          {RAIL_KINDS.map((kind) => {
            const item = specs.find((specItem) => specItem.type === kind);
            if (!item) return null;
            return (
              <button key={kind} onClick={() => createLinkedNode(addMenuPort, kind)}>
                <TypeIcon kind={kind} size={12} />
                {item.label}
              </button>
            );
          })}
          <div className="menu-sep" />
          <button
            onClick={() => {
              const port = addMenuPort;
              setAddMenuPort(null);
              startConnect(id, port);
            }}
          >
            <IconCursor size={12} />
            连接到已有节点
          </button>
        </div>
      )}

      {versionsOverlay}
      {versionsMenuOverlay}
    </div>
  );
}
