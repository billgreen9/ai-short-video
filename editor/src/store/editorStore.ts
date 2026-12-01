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
import type {
  GraphJSON,
  GraphSummary,
  NodeRunState,
  NodeSpec,
  RunPayload,
  RunStatus,
} from '../lib/types';

export interface CanvasNodeData extends Record<string, unknown> {
  kind: string;
  prompt: string;
  params: Record<string, unknown>;
  assetUrl?: string;
  title?: string;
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
  saving: 'idle' | 'saving' | 'saved' | 'conflict';
  loading: boolean;
  sseSince: string | null;
  toast: string | null;
  pendingNodeDelete: CanvasNode | null;
  pendingDeleteIds: string[];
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
  runNode: (id: string) => Promise<void>;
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
  confirmDeleteNode: () => void;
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
      params: node.data?.params ?? {},
      assetUrl: node.data?.assetUrl,
      title: node.data?.title,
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
        params: node.data.params ?? {},
        ...(node.data.assetUrl ? { assetUrl: node.data.assetUrl } : {}),
        ...(node.data.title ? { title: node.data.title } : {}),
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

function scheduleSave(get: () => EditorState): void {
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    saveTimer = null;
    void get().save();
  }, 800);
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
  saving: 'idle',
  loading: false,
  sseSince: null,
  toast: null,
  pendingNodeDelete: null,
  pendingDeleteIds: [],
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

  confirmDeleteNode: () => {
    const ids = get().pendingDeleteIds;
    if (!ids.length) return;
    const runs = { ...get().runs };
    ids.forEach((id) => delete runs[id]);
    set({
      nodes: get().nodes.filter((item) => !ids.includes(item.id)),
      edges: get().edges.filter(
        (edge) => !ids.includes(edge.source) && !ids.includes(edge.target),
      ),
      runs,
      pendingDeleteIds: [],
      pendingNodeDelete: null,
      composerFor: ids.includes(get().composerFor ?? '') ? null : get().composerFor,
      toast: ids.length > 1 ? `已删除 ${ids.length} 个节点` : '节点已删除',
    });
    scheduleSave(get);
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
      const refCount = get().edges.filter(
        (edge) => edge.target === id && edge.targetHandle === 'image',
      ).length;
      const assetId = get().addAssetNode('image_asset', result.url, {
        x: node.position.x - 320,
        y: node.position.y + 40 + refCount * 250,
      });
      get().onConnect({
        source: assetId,
        sourceHandle: 'image',
        target: id,
        targetHandle: 'image',
      });
      set({ toast: '已上传参考图并连线' });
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
      set({ assetPickerFor: null, pickSourceFor: null });
      if (!source || !outPort) {
        set({ toast: '该素材不能作为参考内容（仅支持图片）' });
        return;
      }
      state.onConnect({
        source: source.id,
        sourceHandle: outPort.port,
        target: targetId,
        targetHandle: 'image',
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
        nodeMenuId: null,
        pendingDeleteIds: [],
        connectFrom: null,
        composerFor: null,
        saving: 'idle',
        loading: false,
      });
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
      viewport: DEFAULT_VIEWPORT,
      composerFor: null,
      saving: 'idle',
    });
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
    const { specs, nodes } = get();
    const source = nodes.find((node) => node.id === connection.source);
    const target = nodes.find((node) => node.id === connection.target);
    if (!source || !target || source.id === target.id) return false;

    const sourceSpec = specOf(specs, source.data.kind);
    const targetSpec = specOf(specs, target.data.kind);
    if (!sourceSpec || !targetSpec) return false;

    const output = sourceSpec.outputs.find((port) => port.port === connection.sourceHandle);
    const input = targetSpec.inputs.find((port) => port.port === connection.targetHandle);
    return Boolean(output && input && output.type === input.type);
  },

  onConnect: (connection) => {
    if (!get().isValidConnection(connection)) {
      set({ toast: '端口类型不匹配，文本只能连文本输入、图片只能连图片输入' });
      return;
    }
    const { specs, nodes, edges } = get();
    const target = nodes.find((node) => node.id === connection.target);
    const inPort = target
      ? specOf(specs, target.data.kind)?.inputs.find(
          (port) => port.port === connection.targetHandle,
        )
      : undefined;
    const maxEdges = Math.max(1, inPort?.maxEdges ?? 1);

    // 超出端口上限时保留最新的连线（如参考图端口可连多张，满了先挤掉最早的）
    const samePort = edges.filter(
      (edge) =>
        edge.target === connection.target && edge.targetHandle === connection.targetHandle,
    );
    const others = samePort.filter((edge) => edge.source !== connection.source);
    const keep = others.slice(Math.max(0, others.length - (maxEdges - 1)));

    set({
      edges: [
        ...edges.filter((edge) => !samePort.includes(edge)),
        ...keep,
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
    set({ saving: 'saving' });
    try {
      const result = await api.saveGraph(
        graphId,
        revision,
        toGraphJSON(nodes, edges, viewport),
      );
      set({ revision: result.revision, saving: 'saved' });
    } catch (error) {
      if (error instanceof api.ApiError && error.code === 'REVISION_CONFLICT') {
        set({ saving: 'conflict' });
        return;
      }
      set({ saving: 'idle', toast: (error as Error).message });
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
      };
    }
    set({ runs, sseSince: data.server_time });
  },

  applyRun: (payload) => {
    const status = payload.status as RunStatus;
    set({
      runs: {
        ...get().runs,
        [payload.node_id]: {
          nodeId: payload.node_id,
          runId: payload.run_id,
          status,
          output: payload.output ?? get().runs[payload.node_id]?.output ?? null,
          error: payload.error ?? null,
          elapsedMs: payload.elapsed_ms ?? get().runs[payload.node_id]?.elapsedMs ?? null,
        },
      },
    });
  },

  runNode: async (id) => {
    const graphId = get().graphId;
    if (!graphId) return;
    // 后端按数据库中已保存的画布执行，先落盘未保存的编辑（如提示词）
    if (saveTimer) {
      clearTimeout(saveTimer);
      saveTimer = null;
      await get().save();
    }
    try {
      const result = await api.runNode(graphId, id);
      if (result.skipped) {
        await get().refreshRuns();
        set({ toast: '输入未变化，已复用上次生成结果' });
        return;
      }
      set({
        runs: {
          ...get().runs,
          [id]: { nodeId: id, runId: result.run_id, status: 'pending' },
        },
      });
    } catch (error) {
      set({ toast: (error as Error).message });
    }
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
