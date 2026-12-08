import {
  applyEdgeChanges,
  applyNodeChanges,
  type Connection,
  type Edge,
  type EdgeChange,
  type Node,
  type NodeChange,
} from '@xyflow/react';
import { create } from 'zustand';

import * as api from '../lib/api';
import { IMAGE_SIZES, pickImageSize } from '../lib/imageSizes';
import type {
  GraphJSON,
  GraphSummary,
  MentionRef,
  NodeRunState,
  NodeSpec,
  RunPayload,
  RunStatus,
} from '../lib/types';
import { VIDEO_RESOLUTIONS, useSettingsStore } from './settingsStore';

export interface CanvasNodeData extends Record<string, unknown> {
  kind: string;
  prompt: string;
  /** 中文提示词（编辑源）；prompt 为保存时自动翻译出的英文 */
  promptZh?: string;
  /** promptZh 中已翻译进 prompt 的版本标记 */
  promptZhSynced?: string;
  params: Record<string, unknown>;
  assetUrl?: string;
  title?: string;
  refUrls?: string[];
  selectedRunId?: number;
  mentions?: MentionRef[];
}

export type CanvasNode = Node<CanvasNodeData, 'canvas'>;

interface EditorState {
  specs: NodeSpec[];
  graphs: GraphSummary[];
  graphId: number | null;
  title: string;
  revision: number;
  nodes: CanvasNode[];
  edges: Edge[];
  viewport: { x: number; y: number; zoom: number };
  runs: Record<string, NodeRunState>;
  histories: Record<string, RunPayload[]>;
  saving: 'idle' | 'saving' | 'saved' | 'conflict';
  loading: boolean;
  sseSince: string | null;
  toast: string | null;
  pendingNodeDelete: CanvasNode | null;
  pendingDeleteIds: string[];
  pendingRegenerateId: string | null;
  connectFrom: { source: string; sourceHandle: string } | null;
  assetPickerFor: string | null;
  pickSourceFor: string | null;
  nodeMenuId: string | null;
  leftPanelOpen: boolean;
  leftPanelWidth: number;
  composerFor: string | null;
  aiOpen: boolean;

  loadSpecs: () => Promise<void>;
  init: () => Promise<void>;
  openGraph: (id: number) => Promise<void>;
  createGraph: () => Promise<void>;
  deleteGraph: (id: number) => Promise<void>;
  reload: () => Promise<void>;
  setTitle: (title: string) => void;
  onNodesChange: (changes: NodeChange<CanvasNode>[]) => void;
  onEdgesChange: (changes: EdgeChange[]) => void;
  onConnect: (connection: Connection) => void;
  isValidConnection: (connection: Connection | Edge) => boolean;
  addNode: (kind: string, position: { x: number; y: number }) => string;
  addAssetNode: (kind: string, url: string, position: { x: number; y: number }) => string;
  updateNodeData: (id: string, patch: Partial<CanvasNodeData>) => void;
  uploadIntoNode: (id: string, file: File) => Promise<void>;
  setViewport: (viewport: { x: number; y: number; zoom: number }) => void;
  save: () => Promise<void>;
  refreshRuns: () => Promise<void>;
  applyRun: (payload: RunPayload) => void;
  loadHistory: (id: string) => Promise<RunPayload[]>;
  deleteVersion: (id: string, runId: number, deleteFiles?: boolean) => Promise<boolean>;
  runNode: (id: string, force?: boolean) => Promise<void>;
  cancelRun: (id: string) => Promise<void>;
  requestRunNode: (id: string) => void;
  cancelRegenerate: () => void;
  confirmRegenerate: () => Promise<void>;
  runAll: () => Promise<void>;
  setToast: (message: string | null) => void;
  requestDeleteNode: (id: string) => void;
  requestDeleteNodes: (ids: string[]) => void;
  duplicateNodes: (ids: string[]) => void;
  selectNodes: (ids: string[]) => void;
  startConnect: (source: string, sourceHandle: string) => void;
  cancelConnect: () => void;
  completeConnect: (target: string, targetHandle: string) => void;
  cancelDeleteNode: () => void;
  confirmDeleteNode: (deleteFromCloud?: boolean) => Promise<void>;
  openAssetPicker: (id: string) => void;
  closeAssetPicker: () => void;
  startPickSource: (id: string) => void;
  cancelPickSource: () => void;
  setNodeMenu: (id: string | null) => void;
  toggleLeftPanel: (open?: boolean) => void;
  setLeftPanelWidth: (width: number) => void;
  setNodeAsset: (targetId: string, url: string) => void;
  openComposer: (id: string) => void;
  closeComposer: () => void;
  setAiOpen: (open: boolean) => void;
  attachReference: (id: string, file: File) => Promise<void>;
  removeEdge: (edgeId: string) => void;
}

const DEFAULT_VIEWPORT = { x: 0, y: 0, zoom: 1 };

const LEFT_PANEL_MIN = 180;
const LEFT_PANEL_MAX = 480;

function clampPanelWidth(width: number): number {
  return Math.min(LEFT_PANEL_MAX, Math.max(LEFT_PANEL_MIN, Math.round(width)));
}

const initialPanelWidth = (() => {
  try {
    return clampPanelWidth(Number(localStorage.getItem('sv.leftPanelWidth')) || 232);
  } catch {
    return 232;
  }
})();

let saveTimer: ReturnType<typeof setTimeout> | null = null;
let savePromise: Promise<void> | null = null;
let editSeq = 0; // 每次画布变更（scheduleSave 触发）递增，用于判断「最新改动是否已落盘」
let savedSeq = 0; // 最近一次成功保存所对应的 editSeq

function uid(prefix: string): string {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
}

function toFlowNodes(graph: GraphJSON): CanvasNode[] {
  return (graph.nodes ?? []).map((node) => ({
    id: node.id,
    type: 'canvas' as const,
    position: node.position,
    data: {
      kind: node.type,
      prompt: node.data?.prompt ?? '',
      promptZh: node.data?.promptZh,
      promptZhSynced: node.data?.promptZhSynced,
      params: node.data?.params ?? {},
      assetUrl: node.data?.assetUrl,
      title: node.data?.title,
      refUrls: node.data?.refUrls,
      selectedRunId: node.data?.selectedRunId,
      mentions: node.data?.mentions,
    },
  }));
}

function toFlowEdges(graph: GraphJSON): Edge[] {
  return (graph.edges ?? []).map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    sourceHandle: edge.sourcePort,
    targetHandle: edge.targetPort,
  }));
}

function toGraphJSON(
  nodes: CanvasNode[],
  edges: Edge[],
  viewport: { x: number; y: number; zoom: number },
): GraphJSON {
  return {
    version: 1,
    viewport,
    nodes: nodes.map((node) => ({
      id: node.id,
      type: node.data.kind,
      position: { x: node.position.x, y: node.position.y },
      data: {
        prompt: node.data.prompt ?? '',
        ...(node.data.promptZh ? { promptZh: node.data.promptZh } : {}),
        ...(node.data.promptZhSynced ? { promptZhSynced: node.data.promptZhSynced } : {}),
        params: node.data.params ?? {},
        ...(node.data.assetUrl ? { assetUrl: node.data.assetUrl } : {}),
        ...(node.data.title ? { title: node.data.title } : {}),
        ...(node.data.refUrls?.length ? { refUrls: node.data.refUrls } : {}),
        ...(node.data.selectedRunId ? { selectedRunId: node.data.selectedRunId } : {}),
        ...(node.data.mentions?.length ? { mentions: node.data.mentions } : {}),
      },
    })),
    edges: edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      sourcePort: edge.sourceHandle ?? '',
      target: edge.target,
      targetPort: edge.targetHandle ?? '',
    })),
  };
}

function armSaveTimer(get: () => EditorState): void {
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    saveTimer = null;
    void get().save();
  }, 800);
}

function scheduleSave(get: () => EditorState): void {
  editSeq += 1;
  armSaveTimer(get);
}

function specOf(specs: NodeSpec[], kind: string): NodeSpec | undefined {
  return specs.find((spec) => spec.type === kind);
}

export const useEditorStore = create<EditorState>()((set, get) => ({
  specs: [],
  graphs: [],
  graphId: null,
  title: '未命名画布',
  revision: 0,
  nodes: [],
  edges: [],
  viewport: DEFAULT_VIEWPORT,
  runs: {},
  histories: {},
  saving: 'idle',
  loading: false,
  sseSince: null,
  toast: null,
  pendingNodeDelete: null,
  pendingDeleteIds: [],
  pendingRegenerateId: null,
  connectFrom: null,
  assetPickerFor: null,
  pickSourceFor: null,
  nodeMenuId: null,
  leftPanelOpen: true,
  leftPanelWidth: initialPanelWidth,
  composerFor: null,
  aiOpen: false,

  setToast: (message) => set({ toast: message }),

  requestDeleteNode: (id) => set({ pendingDeleteIds: [id] }),

  requestDeleteNodes: (ids) => {
    if (ids.length) set({ pendingDeleteIds: ids });
  },

  cancelDeleteNode: () => set({ pendingDeleteIds: [], pendingNodeDelete: null }),

  confirmDeleteNode: async (deleteFromCloud = false) => {
    const ids = get().pendingDeleteIds;
    if (!ids.length) return;
    const graphId = get().graphId;
    const assetUrls = ids
      .map((id) => get().nodes.find((node) => node.id === id)?.data.assetUrl)
      .filter((url): url is string => Boolean(url));
    const runs = { ...get().runs };
    const histories = { ...get().histories };
    ids.forEach((id) => {
      delete runs[id];
      delete histories[id];
    });
    const doneText = ids.length > 1 ? `已删除 ${ids.length} 个节点` : '节点已删除';
    set({
      nodes: get().nodes.filter((item) => !ids.includes(item.id)),
      edges: get().edges.filter(
        (edge) => !ids.includes(edge.source) && !ids.includes(edge.target),
      ),
      runs,
      histories,
      pendingDeleteIds: [],
      pendingNodeDelete: null,
      composerFor: ids.includes(get().composerFor ?? '') ? null : get().composerFor,
      pendingRegenerateId: ids.includes(get().pendingRegenerateId ?? '')
        ? null
        : get().pendingRegenerateId,
      toast: doneText,
    });
    scheduleSave(get);
    if (!deleteFromCloud || !graphId) return;
    // 节点已移除，云盘文件异步清理；失败只提示，不回滚
    let failed = 0;
    for (const id of ids) {
      try {
        await api.purgeNodeFiles(graphId, id, assetUrls);
      } catch {
        failed += 1;
      }
    }
    if (failed) set({ toast: `${doneText}，${failed} 个节点的云盘文件删除失败` });
  },

  duplicateNodes: (ids) => {
    if (!ids.length) return;
    const idMap = new Map<string, string>();
    const clones = get()
      .nodes.filter((node) => ids.includes(node.id))
      .map((node) => {
        const newId = uid('n');
        idMap.set(node.id, newId);
        return {
          ...node,
          id: newId,
          selected: true,
          position: { x: node.position.x + 48, y: node.position.y + 48 },
          data: { ...node.data, params: { ...node.data.params } },
        };
      });
    // 只复制副本之间的连线，与外部节点的连线不复制
    const clonedEdges = get()
      .edges.filter((edge) => idMap.has(edge.source) && idMap.has(edge.target))
      .map((edge) => ({
        ...edge,
        id: uid('e'),
        source: idMap.get(edge.source) as string,
        target: idMap.get(edge.target) as string,
      }));
    set({
      nodes: [...get().nodes.map((node) => ({ ...node, selected: false })), ...clones],
      edges: [...get().edges, ...clonedEdges],
      toast: `已复制 ${clones.length} 个节点`,
    });
    scheduleSave(get);
  },

  selectNodes: (ids) =>
    set({
      nodes: get().nodes.map((node) =>
        node.selected === ids.includes(node.id)
          ? node
          : { ...node, selected: ids.includes(node.id) },
      ),
    }),

  startConnect: (source, sourceHandle) =>
    set({ connectFrom: { source, sourceHandle }, nodeMenuId: null }),
  cancelConnect: () => set({ connectFrom: null }),

  completeConnect: (target, targetHandle) => {
    const from = get().connectFrom;
    if (!from) return;
    set({ connectFrom: null });
    get().onConnect({
      source: from.source,
      sourceHandle: from.sourceHandle,
      target,
      targetHandle,
    });
  },

  openAssetPicker: (id) => set({ assetPickerFor: id }),
  closeAssetPicker: () => set({ assetPickerFor: null }),
  startPickSource: (id) =>
    set({ pickSourceFor: id, toast: '点击画布中的图片/视频节点，使用它的素材' }),
  cancelPickSource: () => set({ pickSourceFor: null }),
  setNodeMenu: (id) => set({ nodeMenuId: id }),
  toggleLeftPanel: (open) => set({ leftPanelOpen: open ?? !get().leftPanelOpen }),
  setLeftPanelWidth: (width) => {
    const next = clampPanelWidth(width);
    try {
      localStorage.setItem('sv.leftPanelWidth', String(next));
    } catch {
      // 隐私模式下 localStorage 可能不可用，忽略即可
    }
    set({ leftPanelWidth: next });
  },
  openComposer: (id) => set({ composerFor: id, nodeMenuId: null }),
  closeComposer: () => set({ composerFor: null }),
  setAiOpen: (open) => set({ aiOpen: open }),

  removeEdge: (edgeId) => {
    set({ edges: get().edges.filter((edge) => edge.id !== edgeId) });
    scheduleSave(get);
  },

  attachReference: async (id, file) => {
    try {
      const result = await api.uploadAsset(file);
      const node = get().nodes.find((item) => item.id === id);
      if (!node) return;
      get().updateNodeData(id, {
        refUrls: [...(node.data.refUrls ?? []), result.url],
      });
      set({ toast: '已上传参考内容' });
    } catch (error) {
      set({ toast: (error as Error).message });
    }
  },

  setNodeAsset: (targetId, url) => {
    const state = get();
    const target = state.nodes.find((node) => node.id === targetId);
    if (target && (target.data.kind === 'image_gen' || target.data.kind === 'video_gen')) {
      // 生成节点的「资产库/画布选择」= 连线成参考图，而不是覆盖自身素材
      const source = state.nodes.find(
        (node) =>
          node.id !== targetId &&
          (state.runs[node.id]?.output?.url ?? node.data.assetUrl) === url,
      );
      const outPort = source
        ? specOf(state.specs, source.data.kind)?.outputs.find((port) => port.type === 'image')
        : undefined;
      const inPort = target
        ? specOf(state.specs, target.data.kind)?.inputs[0]
        : undefined;
      set({ assetPickerFor: null, pickSourceFor: null });
      if (!source || !outPort || !inPort) {
        set({ toast: '该素材不能作为参考内容（仅支持图片）' });
        return;
      }
      state.onConnect({
        source: source.id,
        sourceHandle: outPort.port,
        target: targetId,
        targetHandle: inPort.port,
      });
      set({ toast: '已添加参考内容' });
      return;
    }
    get().updateNodeData(targetId, { assetUrl: url });
    set({ assetPickerFor: null, pickSourceFor: null });
  },

  loadSpecs: async () => {
    const data = await api.listNodeTypes();
    set({ specs: data.items });
  },

  init: async () => {
    const list = await api.listGraphs(20);
    set({ graphs: list.items });
    const match = window.location.hash.match(/^#\/g\/(\d+)/);
    const hashId = match ? Number(match[1]) : null;
    const target = hashId ?? list.items[0]?.id ?? null;
    if (target) {
      await get().openGraph(target);
    } else {
      await get().createGraph();
    }
  },

  openGraph: async (id) => {
    set({ loading: true });
    try {
      const detail = await api.getGraph(id);
      set({
        graphId: detail.id,
        title: detail.title,
        revision: detail.revision,
        nodes: toFlowNodes(detail.graph),
        edges: toFlowEdges(detail.graph),
        viewport: detail.graph.viewport ?? DEFAULT_VIEWPORT,
        runs: {},
        histories: {},
        nodeMenuId: null,
        pendingDeleteIds: [],
        pendingRegenerateId: null,
        connectFrom: null,
        composerFor: null,
        saving: 'idle',
        loading: false,
      });
      editSeq = 0;
      savedSeq = 0;
      window.location.hash = `#/g/${detail.id}`;
      await get().refreshRuns();
      if (!get().graphs.some((graph) => graph.id === detail.id)) {
        const list = await api.listGraphs(20);
        set({ graphs: list.items });
      }
    } catch (error) {
      console.error(error);
      set({ loading: false, toast: (error as Error).message });
    }
  },

  createGraph: async () => {
    const detail = await api.createGraph();
    set({
      graphId: detail.id,
      title: detail.title,
      revision: detail.revision,
      nodes: [],
      edges: [],
      runs: {},
      histories: {},
      pendingRegenerateId: null,
      viewport: DEFAULT_VIEWPORT,
      composerFor: null,
      saving: 'idle',
    });
    editSeq = 0;
    savedSeq = 0;
    window.location.hash = `#/g/${detail.id}`;
    const list = await api.listGraphs(20);
    set({ graphs: list.items });
  },

  deleteGraph: async (id) => {
    try {
      await api.deleteGraph(id);
      const list = await api.listGraphs(20);
      set({ graphs: list.items, toast: '画布已删除' });
      if (get().graphId === id) {
        const next = list.items[0]?.id;
        if (next) {
          await get().openGraph(next);
        } else {
          await get().createGraph();
        }
      }
    } catch (error) {
      set({ toast: (error as Error).message });
    }
  },

  reload: async () => {
    const graphId = get().graphId;
    if (graphId) await get().openGraph(graphId);
  },

  setTitle: (title) => {
    set({ title });
    const graphId = get().graphId;
    if (!graphId) return;
    void api
      .renameGraph(graphId, title)
      .then(() => {
        set({
          graphs: get().graphs.map((graph) =>
            graph.id === graphId ? { ...graph, title } : graph,
          ),
        });
      })
      .catch((error: Error) => set({ toast: error.message }));
  },

  onNodesChange: (changes) => {
    set({ nodes: applyNodeChanges(changes, get().nodes) });
    scheduleSave(get);
  },

  onEdgesChange: (changes) => {
    set({ edges: applyEdgeChanges(changes, get().edges) });
    scheduleSave(get);
  },

  isValidConnection: (connection) => {
    const { nodes } = get();
    const source = nodes.find((node) => node.id === connection.source);
    const target = nodes.find((node) => node.id === connection.target);
    return Boolean(source && target && source.id !== target.id);
  },

  onConnect: (connection) => {
    if (!get().isValidConnection(connection)) {
      set({ toast: '不能连接到节点自身' });
      return;
    }
    const { edges } = get();
    const exists = edges.some(
      (edge) =>
        edge.source === connection.source &&
        edge.sourceHandle === connection.sourceHandle &&
        edge.target === connection.target &&
        edge.targetHandle === connection.targetHandle,
    );
    if (exists) return;

    set({
      edges: [
        ...edges,
        {
          id: uid('e'),
          source: connection.source,
          target: connection.target,
          sourceHandle: connection.sourceHandle,
          targetHandle: connection.targetHandle,
        },
      ],
    });
    scheduleSave(get);
  },

  addNode: (kind, position) => {
    const spec = specOf(get().specs, kind);
    const params: Record<string, unknown> = {};
    for (const param of spec?.params ?? []) {
      if (param.default !== undefined) params[param.key] = param.default;
    }
    // 全局默认设置只影响新建节点
    const settings = useSettingsStore.getState();
    if (kind === 'image_gen') {
      params.model = settings.imageModel;
      params.ratio = settings.imageRatio;
      params.size = IMAGE_SIZES[settings.imageRatio]?.includes(settings.imageSize)
        ? settings.imageSize
        : pickImageSize(settings.imageRatio, settings.imageSize);
      params.llmModel = settings.imageLlmModel;
    } else if (kind === 'video_gen') {
      params.engine = settings.videoEngine;
      params.ratio = settings.videoRatio;
      params.duration = settings.videoDuration;
      params.llmModel = settings.videoLlmModel;
      const resolutions = VIDEO_RESOLUTIONS[settings.videoEngine] ?? VIDEO_RESOLUTIONS.ffmpeg;
      params.resolution = resolutions.includes(settings.videoResolution)
        ? settings.videoResolution
        : resolutions[0];
    }
    const isMedia = kind === 'image_gen' || kind === 'video_gen';
    const node: CanvasNode = {
      id: uid('n'),
      type: 'canvas',
      position,
      selected: isMedia,
      data: { kind, prompt: '', params },
    };
    set({
      nodes: [
        ...get().nodes.map((item) =>
          isMedia && item.selected ? { ...item, selected: false } : item,
        ),
        node,
      ],
      ...(isMedia ? { composerFor: node.id } : {}),
    });
    scheduleSave(get);
    return node.id;
  },

  addAssetNode: (kind, url, position) => {
    const node: CanvasNode = {
      id: uid('n'),
      type: 'canvas',
      position,
      data: { kind, prompt: '', params: {}, assetUrl: url },
    };
    set({ nodes: [...get().nodes, node] });
    scheduleSave(get);
    return node.id;
  },

  updateNodeData: (id, patch) => {
    set({
      nodes: get().nodes.map((node) =>
        node.id === id ? { ...node, data: { ...node.data, ...patch } } : node,
      ),
    });
    scheduleSave(get);
  },

  uploadIntoNode: async (id, file) => {
    try {
      const result = await api.uploadAsset(file);
      get().updateNodeData(id, { assetUrl: result.url });
    } catch (error) {
      set({ toast: (error as Error).message });
    }
  },

  setViewport: (viewport) => {
    // 只记录视口，不触发保存：拖动/缩放不该频繁写库，也能避免多标签页互相顶掉 revision
    set({ viewport });
  },

  save: async () => {
    const { graphId, revision, nodes, edges, viewport, saving } = get();
    if (!graphId || saving === 'conflict') return;
    if (saving === 'saving') {
      // 保存中（可能在翻译提示词）：把在飞 Promise 交给调用方等待，仍有新改动则排队再存
      if (editSeq !== savedSeq) armSaveTimer(get);
      return savePromise ?? undefined;
    }
    set({ saving: 'saving' });
    const seqAtStart = editSeq;
    savePromise = (async () => {
      try {
        const result = await api.saveGraph(
          graphId,
          revision,
          toGraphJSON(nodes, edges, viewport),
        );
        const patches = result.prompts ?? {};
        if (Object.keys(patches).length) {
          // 服务端把中文提示词翻译成了英文：同步回本地节点
          set({
            nodes: get().nodes.map((node) =>
              patches[node.id]
                ? { ...node, data: { ...node.data, ...patches[node.id] } }
                : node,
            ),
          });
        }
        savedSeq = seqAtStart;
        set({ revision: result.revision, saving: 'saved' });
      } catch (error) {
        if (error instanceof api.ApiError && error.code === 'REVISION_CONFLICT') {
          set({ saving: 'conflict' });
          return;
        }
        set({ saving: 'idle', toast: (error as Error).message });
      }
    })();
    try {
      await savePromise;
    } finally {
      savePromise = null;
    }
  },

  refreshRuns: async () => {
    const graphId = get().graphId;
    if (!graphId) return;
    const data = await api.latestRuns(graphId);
    const runs: Record<string, NodeRunState> = {};
    for (const item of data.items) {
      runs[item.node_id] = {
        nodeId: item.node_id,
        runId: item.run_id,
        status: item.status,
        output: item.output ?? null,
        error: item.error ?? null,
        elapsedMs: item.elapsed_ms ?? null,
        historyCount: item.history_count ?? 0,
      };
    }
    set({ runs, sseSince: data.server_time });
  },

  applyRun: (payload) => {
    const status = payload.status as RunStatus;
    const previous = get().runs[payload.node_id];
    const becameSucceeded = status === 'succeeded' && previous?.status !== 'succeeded';
    const historyCount =
      payload.history_count ??
      (previous?.historyCount ?? 0) + (becameSucceeded ? 1 : 0);
    let histories = get().histories;
    if (becameSucceeded && histories[payload.node_id]) {
      // 出现新的完成版本，让版本列表在下次打开时重新拉取
      histories = { ...histories };
      delete histories[payload.node_id];
    }
    set({
      histories,
      runs: {
        ...get().runs,
        [payload.node_id]: {
          nodeId: payload.node_id,
          runId: payload.run_id,
          status,
          output: payload.output ?? previous?.output ?? null,
          error: payload.error ?? null,
          elapsedMs: payload.elapsed_ms ?? previous?.elapsedMs ?? null,
          historyCount,
        },
      },
    });
  },

  loadHistory: async (id) => {
    const cached = get().histories[id];
    if (cached) return cached;
    const graphId = get().graphId;
    if (!graphId) return [];
    try {
      const data = await api.nodeHistory(graphId, id);
      set({ histories: { ...get().histories, [id]: data.items } });
      return data.items;
    } catch (error) {
      set({ toast: (error as Error).message });
      return [];
    }
  },

  deleteVersion: async (id, runId, deleteFiles = false) => {
    const graphId = get().graphId;
    if (!graphId) return false;
    try {
      const result = await api.deleteRunVersion(graphId, id, runId, deleteFiles);
      const state = get();
      const node = state.nodes.find((item) => item.id === id);
      if (node?.data.selectedRunId === runId) {
        get().updateNodeData(id, { selectedRunId: undefined });
      }
      const histories = { ...state.histories };
      if (histories[id]) histories[id] = histories[id].filter((item) => item.run_id !== runId);
      const runs = { ...state.runs };
      if (runs[id]) runs[id] = { ...runs[id], historyCount: result.remaining };
      set({
        histories,
        runs,
        toast:
          deleteFiles && result.file_deleted === false
            ? '已删除该版本，云盘文件删除失败'
            : '已删除该版本',
      });
      await get().refreshRuns();
      return true;
    } catch (error) {
      set({ toast: (error as Error).message });
      return false;
    }
  },

  runNode: async (id, force = false) => {
    const graphId = get().graphId;
    if (!graphId) return;
    // 后端按数据库中已保存的画布执行：先冲掉防抖计时器，等可能在飞的保存归位；
    // 在飞保存落的是旧数据，等它归位后若仍有新改动，补存一次再执行（最多两轮）
    if (saveTimer) {
      clearTimeout(saveTimer);
      saveTimer = null;
    }
    for (let attempt = 0; attempt < 2 && editSeq !== savedSeq; attempt += 1) {
      await get().save();
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
    }
    if (force) {
      // 重新生成后默认展示最新版本
      const node = get().nodes.find((item) => item.id === id);
      if (node?.data.selectedRunId) get().updateNodeData(id, { selectedRunId: undefined });
    }
    try {
      const result = await api.runNode(graphId, id, force);
      if (result.skipped) {
        await get().refreshRuns();
        const active = result.status === 'pending' || result.status === 'running';
        set({
          toast: active ? '该节点已有任务在执行，已为你接管进度' : '输入未变化，已复用上次生成结果',
        });
        return;
      }
      // 生成过程中保留上一次的产物作预览，任务完成后再由新结果接管
      const previous = get().runs[id];
      set({
        runs: {
          ...get().runs,
          [id]: {
            nodeId: id,
            runId: result.run_id,
            status: 'pending',
            output: previous?.output ?? null,
            error: null,
            elapsedMs: null,
            historyCount: previous?.historyCount ?? 0,
          },
        },
      });
    } catch (error) {
      set({ toast: (error as Error).message });
    }
  },

  cancelRun: async (id) => {
    const graphId = get().graphId;
    if (!graphId) return;
    try {
      const result = await api.cancelRun(graphId, id);
      const run = get().runs[id];
      if (result.canceled_run_id) {
        set({
          runs: run
            ? {
                ...get().runs,
                [id]: { ...run, status: 'canceled', error: null, elapsedMs: null },
              }
            : get().runs,
          toast: '已取消生成',
        });
      } else {
        set({ toast: '当前没有可取消的任务' });
      }
    } catch (error) {
      set({ toast: (error as Error).message });
    }
  },

  requestRunNode: (id) => {
    const run = get().runs[id];
    if (run?.status === 'pending' || run?.status === 'running') return;
    if (run?.status === 'succeeded' || (run?.historyCount ?? 0) > 0) {
      set({ pendingRegenerateId: id });
      return;
    }
    void get().runNode(id);
  },

  cancelRegenerate: () => set({ pendingRegenerateId: null }),

  confirmRegenerate: async () => {
    const id = get().pendingRegenerateId;
    set({ pendingRegenerateId: null });
    if (id) await get().runNode(id, true);
  },

  runAll: async () => {
    const graphId = get().graphId;
    if (!graphId) return;
    try {
      const result = await api.runGraph(graphId);
      if (result.runs.length === 0) {
        set({ toast: '所有可生成节点都已是最新，无需重复执行' });
        return;
      }
      const runs = { ...get().runs };
      for (const item of result.runs) {
        runs[item.node_id] = {
          nodeId: item.node_id,
          runId: item.run_id,
          status: 'pending',
        };
      }
      set({ runs, toast: `已提交 ${result.runs.length} 个节点` });
    } catch (error) {
      set({ toast: (error as Error).message });
    }
  },
}));
