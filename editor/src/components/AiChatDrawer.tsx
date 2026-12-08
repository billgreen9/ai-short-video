import { useEffect, useMemo, useRef, useState } from 'react';

import * as api from '../lib/api';
import { useEditorStore, type CanvasNode } from '../store/editorStore';
import { IconArrowUp, IconChatPlus, IconCollapse } from './icons';

interface WriteSnapshot {
  prompt: string;
  promptZh: string;
  promptZhSynced: string;
  refUrls: string[];
}

interface ChatEntry {
  role: 'user' | 'assistant';
  text: string;
  error?: boolean;
  write?: {
    name: string;
    prompt: string;
    refs: string[];
    targetId?: string;
    snapshot?: WriteSnapshot;
    undone?: boolean;
  };
}

const SUGGESTS = [
  '优化写入目标的提示词：画面更电影感，光影更细腻',
  '用图片3的人物坐在图片2的被告席上',
  '保持人物不变，把背景换成雨夜霓虹街头',
];

export function AiChatDrawer() {
  const aiOpen = useEditorStore((state) => state.aiOpen);
  const setAiOpen = useEditorStore((state) => state.setAiOpen);
  const graphId = useEditorStore((state) => state.graphId);
  const nodes = useEditorStore((state) => state.nodes);
  const specs = useEditorStore((state) => state.specs);
  const runs = useEditorStore((state) => state.runs);
  const updateNodeData = useEditorStore((state) => state.updateNodeData);
  const openComposer = useEditorStore((state) => state.openComposer);
  const selectNodes = useEditorStore((state) => state.selectNodes);

  const [entries, setEntries] = useState<ChatEntry[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [pickedId, setPickedId] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setEntries([]);
    setInput('');
    setPickedId(null);
  }, [graphId]);

  // 与节点卡片一致的名字：生成类按同类顺序编号（图片 1、图片 2…），否则用标题或类型名
  const nameOf = useMemo(() => {
    const counters: Record<string, number> = {};
    const map = new Map<string, string>();
    for (const node of nodes) {
      const kind = node.data.kind;
      const spec = specs.find((item) => item.type === kind);
      const mediaGen = kind === 'image_gen' || kind === 'video_gen';
      let name: string;
      if (mediaGen) {
        counters[kind] = (counters[kind] ?? 0) + 1;
        name = (node.data.title ?? '').trim() || `${spec?.label ?? kind} ${counters[kind]}`;
      } else {
        name = (node.data.title ?? '').trim() || spec?.label || kind;
      }
      map.set(node.id, name);
    }
    return map;
  }, [nodes, specs]);

  const candidates = useMemo(
    () => nodes.filter((node) => node.data.kind === 'image_gen' || node.data.kind === 'video_gen'),
    [nodes],
  );
  const selectedCandidate = candidates.find((node) => node.selected) ?? null;
  const target = selectedCandidate ?? candidates.find((node) => node.id === pickedId) ?? null;

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [entries, sending]);

  const mediaUrlOf = (node: CanvasNode): string =>
    runs[node.id]?.output?.url ?? node.data.assetUrl ?? '';

  const send = async () => {
    const text = input.trim();
    if (!text || sending) return;
    const history = entries
      .filter((entry) => !entry.error)
      .slice(-8)
      .map((entry) => ({ role: entry.role, content: entry.text }));
    const nodesPayload = nodes.map((node) => ({
      id: node.id,
      kind: node.data.kind,
      name: nameOf.get(node.id) ?? node.id,
      prompt: (node.data.promptZh || node.data.prompt || '').trim(),
    }));
    const targetPayload = target
      ? {
          id: target.id,
          kind: target.data.kind,
          name: nameOf.get(target.id) ?? target.id,
          prompt: (target.data.promptZh || target.data.prompt || '').trim(),
        }
      : null;
    setInput('');
    setEntries((prev) => [...prev, { role: 'user', text }]);
    setSending(true);
    try {
      const result = await api.canvasChat({
        message: text,
        history,
        nodes: nodesPayload,
        target: targetPayload,
      });
      let write: ChatEntry['write'];
      if (result.prompt) {
        if (target) {
          const refNodes = result.refs
            .map((name) => nodes.find((node) => (nameOf.get(node.id) ?? node.id) === name))
            .filter((node): node is CanvasNode => Boolean(node));
          const urls = refNodes.map(mediaUrlOf).filter(Boolean);
          const snapshot: WriteSnapshot = {
            prompt: target.data.prompt ?? '',
            promptZh: target.data.promptZh ?? '',
            promptZhSynced: target.data.promptZhSynced ?? '',
            refUrls: [...(target.data.refUrls ?? [])],
          };
          updateNodeData(target.id, {
            promptZh: result.prompt,
            promptZhSynced: '',
            // 无条件写入（空数组也写），清掉上一轮陈旧的参考图引用
            refUrls: urls,
          });
          openComposer(target.id);
          write = {
            name: nameOf.get(target.id) ?? '',
            prompt: result.prompt,
            refs: result.refs,
            targetId: target.id,
            snapshot,
          };
        } else {
          write = { name: '', prompt: result.prompt, refs: result.refs };
        }
      }
      setEntries((prev) => [...prev, { role: 'assistant', text: result.reply, write }]);
    } catch (error) {
      setEntries((prev) => [
        ...prev,
        { role: 'assistant', text: (error as Error).message, error: true },
      ]);
    } finally {
      setSending(false);
    }
  };

  const undoWrite = (index: number) => {
    const write = entries[index]?.write;
    if (!write?.targetId || !write.snapshot || write.undone) return;
    updateNodeData(write.targetId, { ...write.snapshot });
    setEntries((prev) =>
      prev.map((entry, i) =>
        i === index && entry.write ? { ...entry, write: { ...entry.write, undone: true } } : entry,
      ),
    );
  };

  return (
    <aside className={`ai-drawer ${aiOpen ? 'is-open' : ''}`}>
      <header className="ai-head">
        <div className="ai-head-title">
          <span className="ai-title">
            <span>画布助手</span>
          </span>
        </div>
        <div className="ai-head-actions">
          <button title="新对话（清空当前消息）" onClick={() => setEntries([])}>
            <IconChatPlus size={15} />
          </button>
          <button title="收起对话" onClick={() => setAiOpen(false)}>
            <IconCollapse size={14} />
          </button>
        </div>
      </header>

      <div className="ai-target">
        <span>写入目标</span>
        <select
          value={target?.id ?? ''}
          title="生成好的提示词会写入这个节点；也可以直接在画布上点选图片/视频节点"
          onChange={(event) => {
            const id = event.target.value;
            setPickedId(id || null);
            selectNodes(id ? [id] : []);
          }}
        >
          <option value="">未选择（在画布点选节点）</option>
          {candidates.map((node) => (
            <option key={node.id} value={node.id}>
              {nameOf.get(node.id)}
            </option>
          ))}
        </select>
      </div>

      <div className="ai-messages" ref={logRef}>
        {entries.length === 0 && !sending ? (
          <div className="ai-empty">
            <div>
              <p>描述你想怎么改画面，助手会生成提示词并写入目标节点。</p>
              <div className="ai-suggests">
                {SUGGESTS.map((text) => (
                  <button key={text} onClick={() => setInput(text)}>
                    {text}
                    <span className="ai-suggest-arrow">→</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          entries.map((entry, index) => (
            <div
              key={index}
              className={`ai-turn ${entry.role} ${entry.error ? 'is-error' : ''}`}
            >
              <div className="ai-bubble">
                {entry.text}
                {entry.write && (
                  <div className="ai-write">
                    <div className="ai-write-head">
                      {entry.write.name
                        ? `已写入「${entry.write.name}」的中文提示词`
                        : '生成结果（先在上方选择写入目标）'}
                    </div>
                    <div className="ai-write-body">{entry.write.prompt}</div>
                    {entry.write.refs.length > 0 && (
                      <div className="ai-write-refs">参考图：{entry.write.refs.join('、')}</div>
                    )}
                    {entry.write.targetId && entry.write.snapshot && (
                      entry.write.undone ? (
                        <div className="ai-write-undo is-done">已撤销本次写入</div>
                      ) : (
                        <button
                          className="ai-write-undo"
                          title="恢复写入前的提示词与参考图"
                          onClick={() => undoWrite(index)}
                        >
                          撤销本次写入
                        </button>
                      )
                    )}
                  </div>
                )}
              </div>
            </div>
          ))
        )}
        {sending && (
          <div className="ai-turn assistant">
            <div className="ai-bubble ai-thinking">思考中…</div>
          </div>
        )}
      </div>

      <footer className="ai-composer">
        <div className="ai-input-wrap">
          <textarea
            rows={2}
            value={input}
            placeholder="例如：我想用图片3坐在图片2中被告席位上；或：优化目标节点的提示词"
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                void send();
              }
            }}
          />
          <div className="ai-bar">
            <span className="ai-fb-note">
              {target ? `写入「${nameOf.get(target.id)}」` : '先在画布点选一个生成节点'}
            </span>
            <span style={{ flex: 1 }} />
            <button
              className="ai-send"
              title={sending ? '发送中…' : '发送（Enter）'}
              disabled={sending || !input.trim()}
              onClick={() => void send()}
            >
              <IconArrowUp size={15} />
            </button>
          </div>
        </div>
      </footer>
    </aside>
  );
}
