import { useEffect, useRef, useState, type ChangeEvent, type KeyboardEvent, type ReactNode } from 'react';
import { srcOf, type Asset, type Skeleton, type StageView } from './api';

export type RunFn = <T>(fn: () => Promise<T>, ok?: string) => Promise<T | undefined>;
export type ViewProps = {
  data: StageView;
  skeleton: Skeleton;
  run: RunFn;
  reload: () => void;
  /** 仅录入页用：新建成功后切到新故事 */
  created?: (id: number) => void;
  /** 当前正在查看的阶段（回看旧阶段时视图按它渲染） */
  viewing?: string;
};

/* ---------- 轻量提示：模块级事件，避免到处传 context ---------- */
type ToastMsg = { id: number; text: string; kind: 'ok' | 'err' };
let listeners: ((t: ToastMsg) => void)[] = [];
export function notify(text: string, kind: 'ok' | 'err' = 'ok') {
  const t = { id: Date.now() + Math.random(), text, kind };
  listeners.forEach((fn) => fn(t));
}
export function Toaster() {
  const [items, setItems] = useState<ToastMsg[]>([]);
  useEffect(() => {
    const fn = (t: ToastMsg) => {
      setItems((cur) => [...cur.slice(-3), t]);
      setTimeout(() => setItems((cur) => cur.filter((i) => i.id !== t.id)), 5200);
    };
    listeners.push(fn);
    return () => { listeners = listeners.filter((l) => l !== fn); };
  }, []);
  return (
    <>
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.kind === 'err' ? 'err' : ''}`}>{t.text}</div>
      ))}
    </>
  );
}

/* ---------- 状态标签 ---------- */
export function Chip({ kind = '', className = '', children, title }: { kind?: string; className?: string; children: ReactNode; title?: string }) {
  return <span className={`tag ${kind} ${className}`} title={title}>{children}</span>;
}

export function statusKind(status: string): string {
  if (status === 'APPROVED' || status === 'READY' || status === 'SCRIPT_READY') return 'ok';
  if (status === 'REJECTED' || status === 'FAILED') return 'err';
  if (status === 'RUNNING' || status === 'RENDERING') return 'run';
  if (['QUEUED', 'PENDING', 'WAITING_REVIEW', 'AWAITING_REVIEW', 'SKIPPED', 'CANDIDATE', 'CLAIMED', 'PROMPT_QUEUED'].includes(status)) return 'warn';
  return '';
}

const STATUS_CN: Record<string, string> = {
  DRAFT: '草稿', QUEUED: '排队中', RUNNING: '执行中', WAITING_REVIEW: '待人工确认',
  AWAITING_REVIEW: '待人工确认', SCRIPT_READY: '分镜已就绪',
  READY: '可推进', COMPLETED: '已完成', FAILED: '失败', CANCELED: '已取消',
  PENDING: '待处理', RENDERING: '生成中', DONE: '已回写', SKIPPED: '已跳过',
  APPROVED: '已通过', REJECTED: '已退回', CANDIDATE: '待审', CLAIMED: '已领取',
  PROMPT_QUEUED: '提示词排队',
};
export const cn = (s: string) => STATUS_CN[s] || s;

/* ---------- 提示词展示（每个生成物都必须看得见提示词） ---------- */
export function Prompt({ label = '提示词', text }: { label?: string; text?: string | null }) {
  if (!text) return null;
  return (
    <details className="prompt">
      <summary>{label} · {text.length} 字</summary>
      <pre>{text}</pre>
      <button
        className="ghost sm"
        style={{ marginTop: 6 }}
        title="复制提示词，改完可粘到别处重试"
        onClick={() => navigator.clipboard?.writeText(text).then(() => notify('提示词已复制'))}
      >📋 复制</button>
    </details>
  );
}

/* ---------- 提示词三层编辑：元提示词 → 中/英 → 图片 ---------- */
export function PromptEditor({
  data, busy, onSave, onGenerate, onTranslate,
}: {
  data: { meta?: string; zh?: string; en?: string };
  busy?: boolean;
  onSave: (patch: { meta: string; zh: string; en: string }) => void;
  onGenerate: (meta: string) => void;
  onTranslate: (payload: { meta: string; zh: string }) => void;
}) {
  const meta0 = data.meta || '';
  const zh0 = data.zh || '';
  const en0 = data.en || '';
  const [meta, setMeta] = useState(meta0);
  const [zh, setZh] = useState(zh0);
  const [en, setEn] = useState(en0);
  useEffect(() => { setMeta(meta0); setZh(zh0); setEn(en0); }, [meta0, zh0, en0]);
  const dirty = meta !== meta0 || zh !== zh0 || en !== en0;
  const ta = (value: string, set: (v: string) => void, rows: number, placeholder: string) => (
    <textarea
      value={value}
      rows={rows}
      placeholder={placeholder}
      spellCheck={false}
      onChange={(e) => set(e.target.value)}
      style={{ width: '100%', resize: 'vertical', fontFamily: 'inherit', fontSize: 12, lineHeight: 1.6 }}
    />
  );
  return (
    <div className="promptedit">
      <div className="pe-label" title="写提示词的提示词：点「重新生成提示词」时作为用户的补充要求传给 LLM">元提示词</div>
      {ta(meta, setMeta, 2, '描述你想要的画面重点，例如：背景更简洁 / 人物再靠近镜头一点')}
      <div className="pe-label" title="LLM 写出的中文提示词，供人工审阅；可直接改">中文提示词</div>
      {ta(zh, setZh, 3, '中文审阅版（重新生成或手写）')}
      <div className="pe-label" title="真正喂给 flux 生图的英文提示词；可直接改">英文提示词（实际生图）</div>
      {ta(en, setEn, 4, 'English prompt used by flux')}
      <div className="row" style={{ gap: 6 }}>
        <button
          className="ghost sm"
          disabled={busy}
          title="按元提示词让 LLM 重写中英两栏（会覆盖当前两栏内容）"
          onClick={() => onGenerate(meta)}
        >{busy ? '⏳ 生成中…' : '🪄 重新生成提示词'}</button>
        <button
          className="sm"
          disabled={busy || !dirty}
          title={dirty ? '保存三层提示词（只写入改动字段，不翻译）；改完英文提示词后点「重出」生成新图' : '没有改动'}
          onClick={() => onSave({ meta, zh, en })}
        >💾 保存提示词</button>
        <button
          className="sm"
          disabled={busy || !zh.trim()}
          title={zh.trim() ? '把中文提示词翻译成英文，保存中英两栏（元提示词一起保存）' : '中文提示词为空，无法翻译'}
          onClick={() => onTranslate({ meta, zh })}
        >🌐 保存并翻译</button>
      </div>
    </div>
  );
}

/* ---------- 图片/视频 ---------- */
export function Media({ asset, alt, style }: { asset: Asset | null; alt: string; style?: React.CSSProperties }) {
  const url = srcOf(asset);
  if (!url) return <div className="dim small" style={{ padding: 18, textAlign: 'center' }}>暂无素材</div>;
  if (/\.(mp4|mov|webm)(\?|$)/i.test(url)) {
    return <video src={url} controls preload="metadata" style={style} />;
  }
  return <img src={url} alt={alt} style={style} loading="lazy" />;
}

/* ---------- 版本条：右键式选版（点缩略图选为当前） ---------- */
export function Versions({ items, currentId, onUse }: { items: Asset[]; currentId?: number | null; onUse?: (a: Asset) => void }) {
  if (!items.length) return null;
  return (
    <div className="versions">
      {items.map((a) => {
        const isCur = a.id === currentId;
        const url = srcOf(a);
        return (
          <div key={a.id} style={{ position: 'relative' }}>
            {/\.(mp4|mov|webm)(\?|$)/i.test(url) ? (
              <video
                src={url}
                className={`${isCur ? 'cur' : ''} ${a.review_status === 'APPROVED' ? 'appr' : ''}`}
                title={`v${a.version} · ${cn(a.review_status)} · 点击选为当前`}
                onClick={() => onUse?.(a)}
              />
            ) : (
              <img
                src={url}
                className={`${isCur ? 'cur' : ''} ${a.review_status === 'APPROVED' ? 'appr' : ''}`}
                title={`v${a.version} · ${cn(a.review_status)} · 点击选为当前`}
                onClick={() => onUse?.(a)}
              />
            )}
            <span style={{ position: 'absolute', left: 3, bottom: 2, fontSize: 10, background: 'rgba(0,0,0,.7)', padding: '0 4px', borderRadius: 3 }}>
              v{a.version}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/* ---------- 审核条（人工闸门的核心动作） ---------- */
export function ReviewBar({ asset, busy, onReview }: { asset: Asset | null; busy: boolean; onReview: (passed: boolean, note: string) => void }) {
  const [note, setNote] = useState('');
  if (!asset) return null;
  const approved = asset.review_status === 'APPROVED';
  return (
    <div className="row" style={{ gap: 6 }}>
      <input
        value={note}
        placeholder="退回时写清问题（会作为重生成提示词的一部分）"
        onChange={(e) => setNote(e.target.value)}
        style={{ flex: 1, minWidth: 130 }}
      />
      <button
        className={approved ? '' : 'primary'}
        disabled={busy || approved}
        title={approved ? '这一版已通过，无需重复确认' : '通过：本阶段闸门计入已确认'}
        onClick={() => { onReview(true, note); setNote(''); }}
      >✓ 通过</button>
      <button
        className="ghost danger"
        disabled={busy || asset.review_status === 'REJECTED'}
        title={asset.review_status === 'REJECTED' ? '已退回过' : '退回：下一版按备注重生成'}
        onClick={() => { onReview(false, note); setNote(''); }}
      >✕ 退回</button>
    </div>
  );
}

/* ---------- 带备注的「重出一版」：备注直接进下一次提示词 ---------- */
export function Regen({
  placeholder, busy, danger, onGo,
}: { placeholder: string; busy: boolean; danger?: boolean; onGo: (note: string) => void }) {
  const [note, setNote] = useState('');
  return (
    <div className="row" style={{ gap: 6 }}>
      <input value={note} placeholder={placeholder} onChange={(e) => setNote(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
      <button
        className={danger ? 'ghost sm' : 'ghost sm'}
        disabled={busy}
        title="带这个要求重出一版，旧版本仍在版本条里可切回"
        onClick={() => { onGo(note.trim()); setNote(''); }}
      >🎨 重出</button>
    </div>
  );
}

/* ---------- 确认弹窗：校验只提示不硬拦 ---------- */
export function Confirm({
  title, lines, confirmText, onOk, onCancel,
}: { title: string; lines: string[]; confirmText: string; onOk: () => void; onCancel: () => void }) {
  const boxRef = useRef<HTMLDivElement>(null);
  useEffect(() => { boxRef.current?.focus(); }, []);
  return (
    <div
      style={{ position: 'fixed', inset: 0, background: 'rgba(3,7,15,.72)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 60 }}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onCancel(); }}
    >
      <div ref={boxRef} tabIndex={-1} style={{ width: 'min(620px, 92vw)', background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 14, padding: 18, outline: 'none' }}>
        <h3 style={{ margin: '0 0 10px', fontSize: 15, color: 'var(--amber)' }}>{title}</h3>
        <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: 'var(--muted)', lineHeight: 1.9 }}>
          {lines.map((l, i) => <li key={i}>{l}</li>)}
        </ul>
        <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
          <button className="ghost" onClick={onCancel}>返回处理</button>
          <button className="primary" onClick={onOk}>{confirmText}</button>
        </div>
      </div>
    </div>
  );
}

/* ---------- 行内编辑：失焦/回车保存，Esc 还原 ---------- */
export function Field({
  label, value, onSave, area, placeholder, mono,
}: { label: string; value: string; onSave: (v: string) => void; area?: boolean; placeholder?: string; mono?: boolean }) {
  const [draft, setDraft] = useState(value);
  const [saving, setSaving] = useState(false);
  useEffect(() => setDraft(value), [value]);
  const dirty = draft !== value;
  const save = () => {
    if (!dirty || saving) return;
    setSaving(true);
    onSave(draft);
    setSaving(false);
  };
  const common = {
    value: draft,
    placeholder,
    spellCheck: false as const,
    className: mono ? 'mono' : undefined,
    onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft(e.target.value),
    onBlur: save,
    onKeyDown: (e: KeyboardEvent) => {
      if (e.key === 'Enter' && !area) (e.target as HTMLInputElement).blur();
      if (e.key === 'Escape') setDraft(value);
    },
  };
  return (
    <label className="fields" style={{ gridTemplateColumns: '78px 1fr' }}>
      <span>{label}</span>
      <span style={{ display: 'flex', gap: 5, alignItems: 'flex-start' }}>
        {area ? (
          <textarea {...common} rows={2} style={{ minHeight: 52, resize: 'vertical' }} />
        ) : (
          <input {...common} />
        )}
        {dirty && (
          <button className="sm primary" title="保存（或按回车）" onClick={save}>存</button>
        )}
      </span>
    </label>
  );
}

/* ---------- 轮询：阶段内有活就定时刷 ---------- */
export function useAutoReload(active: boolean, ms: number, reload: () => void) {
  useEffect(() => {
    if (!active) return;
    const t = setInterval(reload, ms);
    return () => clearInterval(t);
  }, [active, ms, reload]);
}
