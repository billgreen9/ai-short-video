import { Handle, Position, type NodeProps } from '@xyflow/react';
import { useEffect, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react';

import type { ParamSpec } from '../lib/types';
import {
  IconCopy,
  IconCursor,
  IconFolder,
  IconImage,
  IconMore,
  IconPlus,
  IconSpark,
  IconTrash,
  IconUpload,
  IconVideoBox,
} from './icons';
import { useEditorStore, type CanvasNode as CanvasNodeType } from '../store/editorStore';
import { TypeIcon } from './typeIcons';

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
};

function optionLabel(option: string | number) {
  return OPTION_LABELS[String(option)] ?? String(option);
}

export function CanvasNode({ id, data, selected }: NodeProps<CanvasNodeType>) {
  const specs = useEditorStore((state) => state.specs);
  const run = useEditorStore((state) => state.runs[id]);
  const updateNodeData = useEditorStore((state) => state.updateNodeData);
  const runNode = useEditorStore((state) => state.runNode);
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

  const fileRef = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuOpen = nodeMenuId === id;
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setNodeMenu(null);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [menuOpen]);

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
  const mediaUrl = isAsset ? data.assetUrl : run?.output?.url;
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

  const setParam = (key: string, value: string | number) => {
    updateNodeData(id, { params: { ...data.params, [key]: value } });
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

  const clipEdges = isTimeline ? edges.filter((edge) => edge.target === id) : [];
  const clipNodes = clipEdges
    .filter((edge) => edge.targetHandle === 'video')
    .map((edge) => nodes.find((node) => node.id === edge.source))
    .filter((node): node is CanvasNodeType => Boolean(node));
  const audioNode = nodes.find(
    (node) => node.id === clipEdges.find((edge) => edge.targetHandle === 'audio')?.source,
  );

  return (
    <div
      className={`node-card ${isMediaGen ? 'media-card' : ''} ${isNote ? 'note-card' : ''} ${
        isTimeline ? 'timeline-card' : ''
      } ${selected ? 'is-selected' : ''} ${busy ? 'is-busy' : ''} ${
        canBePicked ? 'is-pickable' : ''
      } ${isPickingTarget ? 'is-picking' : ''}`}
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
            className={`node-title ${isMediaGen ? 'is-editable' : ''}`}
            title={isMediaGen ? '点击修改标题' : undefined}
            onClick={
              isMediaGen
                ? (event) => {
                    event.stopPropagation();
                    startEditTitle();
                  }
                : undefined
            }
          >
            {title}
          </span>
        )}
        <span className="node-status">
          {STATUS_LABEL[status] ?? status}
          {busy && <i className="spinner" />}
        </span>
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
              <button
                disabled={busy}
                onClick={() => {
                  setNodeMenu(null);
                  void runNode(id);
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
          <>
            <div className={`media-frame nodrag ${busy ? 'is-busy' : ''}`}>
              {previewUrl ? (
                isVideoGen ? (
                  <video src={previewUrl} muted loop controls preload="metadata" />
                ) : (
                  <img src={previewUrl} alt={title} />
                )
              ) : (
                <div className="media-frame-empty">
                  {isVideoGen ? <IconVideoBox size={22} /> : <IconImage size={22} />}
                  <span>{busy ? (isVideoGen ? '生成中…' : '生成中…') : '还没有生成结果'}</span>
                </div>
              )}
            </div>

            <div className="media-form">
              <textarea
                className="media-prompt nodrag"
                rows={3}
                placeholder={
                  isVideoGen
                    ? '描述想要的视频效果，可与上游文本拼接'
                    : '描述你想生成的图片'
                }
                value={data.prompt}
                onChange={(event) => updateNodeData(id, { prompt: event.target.value })}
              />

              <div className="media-params nodrag">
                {spec.params.map((param) =>
                  param.type === 'number' ? (
                    <label className="media-number" key={param.key} title={param.label}>
                      <input
                        type="number"
                        min={1}
                        max={30}
                        value={Number(data.params?.[param.key] ?? param.default ?? 1)}
                        onChange={(event) => setParam(param.key, Number(event.target.value))}
                      />
                      <span>{param.label}</span>
                    </label>
                  ) : (
                    <select
                      key={param.key}
                      className="media-select"
                      title={param.label}
                      value={String(data.params?.[param.key] ?? param.default ?? '')}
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
              </div>

              <div className="media-actions">
                <span className="media-state">
                  {run?.error
                    ? run.error
                    : run?.elapsedMs
                      ? `${(run.elapsedMs / 1000).toFixed(1)}s`
                      : ''}
                </span>
                <button
                  className="media-generate"
                  disabled={busy}
                  title={busy ? '生成中' : '生成'}
                  onClick={() => void runNode(id)}
                >
                  {busy ? <i className="spinner" /> : <IconSpark size={14} />}
                  <span>{busy ? '生成中' : status === 'succeeded' ? '重新生成' : '生成'}</span>
                </button>
              </div>
            </div>
          </>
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
            <img className="preview" src={previewUrl} alt="生成结果" />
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
          <button className="primary nodrag" disabled={busy} onClick={() => void runNode(id)}>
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
          {run.error}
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
          title="点击后开始连线，再点目标节点的输入端口"
          onClick={(event) => {
            event.stopPropagation();
            if (connectFrom?.source === id && connectFrom.sourceHandle === port.port) {
              cancelConnect();
            } else {
              startConnect(id, port.port);
            }
          }}
        >
          <IconPlus size={10} />
        </Handle>
      ))}

      {spec.inputs.map((port, index) => (
        <span
          key={`in-label-${port.port}`}
          className="port-label port-label-in"
          style={{ top: 62 + index * 28 }}
        >
          {port.label ?? port.port}
        </span>
      ))}

      {spec.outputs.map((port, index) => (
        <span
          key={`out-label-${port.port}`}
          className="port-label port-label-out"
          style={{ top: 62 + index * 28 }}
        >
          {port.label ?? port.port}
        </span>
      ))}
    </div>
  );
}
