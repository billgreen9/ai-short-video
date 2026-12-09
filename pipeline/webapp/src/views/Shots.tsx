import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import {
  api, srcOf,
  type MainCandidates, type RefCandidateCell, type RefCandidates, type Shot,
  type TalkVideo, type TalkVideos,
} from '../api';
import { Chip, Confirm, notify, useAutoReload, type ViewProps } from '../ui';

const KIND_CN: Record<string, string> = { character: '角色', scene: '场景', shot: '分镜' };
const KIND_EMOJI: Record<string, string> = { character: '🧑', scene: '🏛', shot: '🖼' };

/* ---------- 生成尺寸：预设下拉 + 自定义（本机保存、可删除） ---------- */
const SIZE_PRESETS = ['576x1024', '720x1280', '864x1536', '1024x1792', '768x768', '1024x768'];
const CUSTOM_SIZES_KEY = 'pipeline.board.customSizes';
const fmtSize = (s: string) => s.replace('x', '×');
const snap16 = (v: number) => Math.max(128, Math.min(2048, Math.round(v / 16) * 16));

function loadCustomSizes(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(CUSTOM_SIZES_KEY) || '[]');
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

function SizePicker({ value, fallback, onChange }: {
  value: string;
  fallback: string;
  onChange: (v: string) => void;
}) {
  const [customs, setCustoms] = useState<string[]>(loadCustomSizes);
  const [customOpen, setCustomOpen] = useState(false);
  const [cw, setCw] = useState('');
  const [ch, setCh] = useState('');

  const eff = value || fallback;
  const options = Array.from(new Set([fallback, ...SIZE_PRESETS, ...customs, eff].filter(Boolean)));
  const wNum = Number(cw);
  const hNum = Number(ch);
  const canApply = Number.isFinite(wNum) && Number.isFinite(hNum) && cw !== '' && ch !== ''
    && wNum >= 128 && hNum >= 128 && wNum <= 2048 && hNum <= 2048;

  function persist(list: string[]) {
    setCustoms(list);
    try { localStorage.setItem(CUSTOM_SIZES_KEY, JSON.stringify(list)); } catch { /* 隐私模式：仅当次有效 */ }
  }

  function pick(v: string) {
    if (v === '__custom__') {
      const [w, h] = (eff || fallback).split('x');
      setCw(w || '');
      setCh(h || '');
      setCustomOpen(true);
      return;
    }
    setCustomOpen(false);
    onChange(v);
  }

  function apply() {
    if (!canApply) return;
    const v = `${snap16(wNum)}x${snap16(hNum)}`;
    if (!customs.includes(v)) persist([...customs, v]);
    setCustomOpen(false);
    onChange(v);
    notify(`生成尺寸已设为 ${fmtSize(v)}`);
  }

  function removeCustom() {
    persist(customs.filter((x) => x !== eff));
    notify(`已从常用尺寸中删除 ${fmtSize(eff)}`);
  }

  return (
    <span className="size-pick">
      <span className="dim small" title="生成尺寸（宽x高）；宽高自动对齐 16 的倍数，范围 128–2048">尺寸</span>
      <select
        className="size-select"
        value={customOpen ? '__custom__' : eff}
        title="选择生成尺寸；自定义尺寸保存在本机浏览器，可随时删除"
        onChange={(e) => pick(e.target.value)}
      >
        {options.map((o) => <option key={o} value={o}>{fmtSize(o)}{o === fallback ? '（默认）' : ''}</option>)}
        <option value="__custom__">自定义…</option>
      </select>
      {customOpen && (
        <>
          <input
            type="number" min={128} max={2048} step={16} value={cw} placeholder="宽"
            title="宽度：128–2048，应用时自动对齐到 16 的倍数"
            style={{ width: 76 }} onChange={(e) => setCw(e.target.value)}
          />
          <span className="dim small">×</span>
          <input
            type="number" min={128} max={2048} step={16} value={ch} placeholder="高"
            title="高度：128–2048，应用时自动对齐到 16 的倍数"
            style={{ width: 76 }} onChange={(e) => setCh(e.target.value)}
          />
          <button
            className="sm"
            disabled={!canApply}
            title={canApply ? `应用 ${fmtSize(`${snap16(wNum)}x${snap16(hNum)}`)}（自动对齐 16 的倍数）` : '先填宽高（128–2048），应用时会自动对齐 16 的倍数'}
            onClick={apply}
          >应用</button>
          <button className="ghost sm" title="收起自定义输入，不改尺寸" onClick={() => setCustomOpen(false)}>✕</button>
        </>
      )}
      {!customOpen && customs.includes(eff) && (
        <button className="ghost sm" title="从常用尺寸中删除这个自定义项（不影响已生成的图）" onClick={removeCustom}>🗑</button>
      )}
    </span>
  );
}

/* ---------- 超分控制条：比例输入 + 预计输出尺寸 + 执行按钮 ---------- */
function UpscaleBar({
  dims, value, onChange, why, busy, disabled, onRun,
}: {
  dims?: [number, number] | null;
  value: string;
  onChange: (v: string) => void;
  why: string;
  busy: boolean;
  disabled: boolean;
  onRun: () => void;
}) {
  const n = Math.round(Number(value));
  const scale = value !== '' && Number.isFinite(n) && n >= 2 && n <= 4 ? n : 0;
  const out = dims && scale ? `${dims[0] * scale}×${dims[1] * scale}` : '—';
  return (
    <span className="scale-ctl">
      <span className="dim small" title="超分比例（2–4 整数倍）；按所选图的宽高自动换算输出尺寸">比例</span>
      <input
        className="scale-num" value={value} inputMode="numeric" placeholder="4"
        title="填 2–4 的整数倍；右侧自动显示对应输出尺寸"
        onChange={(e) => onChange(e.target.value.replace(/[^\d]/g, '').slice(0, 1))}
      />
      <span className="dim small" title="超分后的输出宽×高">× → <b>{out}</b></span>
      <button
        className="sm"
        disabled={disabled || busy || scale === 0}
        title={scale === 0 ? '超分比例需为 2–4 的整数' : why}
        onClick={onRun}
      >{busy ? '超分中…' : '⤴ 超分'}</button>
    </span>
  );
}

/* ---------- 框选裁剪视图：在大图上拖框，按框裁剪形成新图 ---------- */
function CropView({
  src, dims, title, busy, err, onCancel, onConfirm,
}: {
  src: string;
  dims: [number, number];
  title: string;
  busy: boolean;
  err?: string;
  onCancel: () => void;
  onConfirm: (box: { x: number; y: number; w: number; h: number }) => void;
}) {
  const imgRef = useRef<HTMLImageElement>(null);
  const [rect, setRect] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  const drag = useRef<{ sx: number; sy: number } | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onCancel(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onCancel]);

  function localPos(e: { clientX: number; clientY: number }) {
    const img = imgRef.current;
    if (!img) return { x: 0, y: 0, w: 0, h: 0 };
    const r = img.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(e.clientX - r.left, r.width)),
      y: Math.max(0, Math.min(e.clientY - r.top, r.height)),
      w: r.width,
      h: r.height,
    };
  }

  useEffect(() => {
    const move = (e: MouseEvent) => {
      if (!drag.current) return;
      const p = localPos(e);
      const { sx, sy } = drag.current;
      setRect({ x: Math.min(sx, p.x), y: Math.min(sy, p.y), w: Math.abs(p.x - sx), h: Math.abs(p.y - sy) });
    };
    const up = () => { drag.current = null; };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
  }, []);

  // 显示坐标 → 原图像素坐标
  const box = (() => {
    const img = imgRef.current;
    if (!img || !rect) return null;
    const r = img.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    const kx = dims[0] / r.width;
    const ky = dims[1] / r.height;
    return {
      x: Math.round(rect.x * kx), y: Math.round(rect.y * ky),
      w: Math.round(rect.w * kx), h: Math.round(rect.h * ky),
    };
  })();
  const valid = !!box && box.w >= 32 && box.h >= 32;

  return (
    <div className="crop-mask" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onCancel(); }}>
      <div className="crop-panel">
        <div className="sm-head">
          <div className="sm-title">
            <b>{title}</b>
            <span className="dim small">在图上按住拖动框选要保留的区域 · 原图 {dims[0]}×{dims[1]}</span>
          </div>
          <button className="ghost sm" title="关闭裁剪（Esc / 点遮罩也可关）" disabled={busy} onClick={onCancel}>✕</button>
        </div>
        <div className="sm-body">
          <div
            className="crop-stage"
            onMouseDown={(e) => {
              if (busy) return;
              e.preventDefault();
              const p = localPos(e);
              drag.current = { sx: p.x, sy: p.y };
              setRect({ x: p.x, y: p.y, w: 0, h: 0 });
            }}
          >
            <img ref={imgRef} src={src} alt="裁剪源图" draggable={false} />
            {rect && rect.w >= 1 && rect.h >= 1 && (
              <div className="crop-box" style={{ left: rect.x, top: rect.y, width: rect.w, height: rect.h }}>
                {valid && <span className="crop-dim">{box.w}×{box.h}</span>}
              </div>
            )}
          </div>
          {err && <div className="err-text small">{err}</div>}
        </div>
        <div className="sm-foot">
          <span className="dim small">
            {valid
              ? `裁剪框：${box.w}×${box.h}（左上 ${box.x},${box.y}）；拖动可重画，确认后形成新图`
              : '在图片上按住拖动画框（可反复重画）；框太小（<32px）会无法确认'}
          </span>
          <span style={{ flex: 1 }} />
          <button className="sm" disabled={busy} onClick={onCancel}>取消</button>
          <button
            className="primary sm"
            disabled={busy || !valid}
            title={!valid ? '先在图上拖出至少 32×32 像素的框' : '按框裁剪并形成新图'}
            onClick={() => box && onConfirm(box)}
          >{busy ? '裁剪中…' : '✂ 确认裁剪'}</button>
        </div>
      </div>
    </div>
  );
}

/* ---------- hover 全文浮层（长文本截断后鼠标移上去看全文） ---------- */
function Tip({ text, className = '', children }: { text: string; className?: string; children: ReactNode }) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  if (!text) return <span className={className}>{children}</span>;
  return (
    <span
      className={className}
      onMouseEnter={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        setPos({
          x: Math.max(12, Math.min(r.left, window.innerWidth - 440)),
          y: Math.min(r.bottom + 6, window.innerHeight - 180),
        });
      }}
      onMouseLeave={() => setPos(null)}
    >
      {children}
      {pos && createPortal(<div className="tip-layer" style={{ left: pos.x, top: pos.y }}>{text}</div>, document.body)}
    </span>
  );
}

/* ---------- 小缩略图 ---------- */
function Thumb({ url, alt, kind, badge }: { url?: string | null; alt: string; kind?: string; badge?: string }) {
  return (
    <span className={`sthumb ${kind || ''}`} title={alt}>
      {url ? <img src={url} alt={alt} loading="lazy" /> : <span className="ph">{KIND_EMOJI[kind || ''] || '🖼'}</span>}
      {badge && <i className="n">{badge}</i>}
    </span>
  );
}

/* ---------- 弹窗外壳 ---------- */
function Modal({
  title, sub, width = 960, onClose, footer, children,
}: { title: ReactNode; sub?: ReactNode; width?: number; onClose: () => void; footer?: ReactNode; children: ReactNode }) {
  return (
    <div className="modal-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="smodal" style={{ width }}>
        <div className="sm-head">
          <div className="sm-title"><b>{title}</b>{sub && <span className="dim small">{sub}</span>}</div>
          <button className="ghost sm" title="关闭（Esc / 点遮罩也可关）" onClick={onClose}>✕</button>
        </div>
        <div className="sm-body">{children}</div>
        {footer && <div className="sm-foot">{footer}</div>}
      </div>
    </div>
  );
}

/* ---------- 生成尺寸确认：参考图实际尺寸与目标尺寸不一致时弹窗选尺寸 ---------- */
const dimCache = new Map<string, Promise<{ w: number; h: number } | null>>();

function imgDims(url: string): Promise<{ w: number; h: number } | null> {
  let p = dimCache.get(url);
  if (!p) {
    p = new Promise((resolve) => {
      const im = new Image();
      im.onload = () => resolve(im.naturalWidth && im.naturalHeight ? { w: im.naturalWidth, h: im.naturalHeight } : null);
      im.onerror = () => resolve(null);
      im.src = url;
    });
    dimCache.set(url, p);
  }
  return p;
}

function fitSize(w: number, h: number): string {
  const scale = Math.max(w, h) > 2048 ? 2048 / Math.max(w, h) : 1;
  return `${snap16(w * scale)}x${snap16(h * scale)}`;
}

/* 主图实际像素尺寸（随图加载读取，dimCache 复用） */
function DimLabel({ url }: { url: string }) {
  const [d, setD] = useState<{ w: number; h: number } | null>(null);
  useEffect(() => {
    let on = true;
    if (!url) { setD(null); return; }
    imgDims(url).then((v) => { if (on) setD(v); });
    return () => { on = false; };
  }, [url]);
  if (!d) return null;
  return <span className="main-dims" title={`主图实际尺寸 ${d.w}×${d.h}`}>{d.w}×{d.h}</span>;
}

type SizeGateRef = { label: string; kind: string; url: string; w: number; h: number };
type SizeGateState = { items: SizeGateRef[]; target: string; options: string[]; decide: (v: string | null) => void };

function SizeGateModal({ gate }: { gate: SizeGateState }) {
  const [sel, setSel] = useState(gate.target);
  const refUsers = (size: string) => gate.items.filter((b) => fitSize(b.w, b.h) === size).map((b) => b.label).join('、');
  return (
    <div className="modal-mask" style={{ zIndex: 85 }} onMouseDown={(e) => { if (e.target === e.currentTarget) gate.decide(null); }}>
      <div className="smodal" style={{ width: 620 }}>
        <div className="sm-head">
          <div className="sm-title"><b>参考图尺寸与生成尺寸不一致</b><span className="dim small">生成前确认本次尺寸</span></div>
          <button className="ghost sm" title="关闭（本次不生图）" onClick={() => gate.decide(null)}>✕</button>
        </div>
        <div className="sm-body">
          <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
            {gate.items.map((b) => (
              <span key={b.url} className="refseq-item" style={{ cursor: 'default' }} title={`${b.label}：实际 ${fmtSize(`${b.w}x${b.h}`)}`}>
                <span className="refwrap"><Thumb url={b.url} alt={b.label} kind={b.kind} /></span>
                <em style={{ maxWidth: 'none' }}>{b.label} · {fmtSize(`${b.w}x${b.h}`)}</em>
              </span>
            ))}
          </div>
          <div className="dim small">
            目标尺寸 {fmtSize(gate.target)}；上方参考图的实际尺寸与目标不一致，直接生成可能构图比例偏差，请确认本次用哪个尺寸：
          </div>
          {gate.options.map((o) => (
            <label
              key={o}
              className="row"
              style={{ gap: 8, alignItems: 'center', cursor: 'pointer' }}
              title={o === gate.target ? '沿用当前目标尺寸，参考图会被缩放适配' : `改用参考图 ${refUsers(o)} 的实际尺寸生成`}
            >
              <input type="radio" checked={sel === o} onChange={() => setSel(o)} />
              <span>{fmtSize(o)}{o === gate.target ? '（当前目标尺寸）' : `（与参考图 ${refUsers(o)} 一致）`}</span>
            </label>
          ))}
          <div className="dim small">尺寸自动对齐 16 的倍数（128–2048）；所选尺寸会记为该镜头后续生成尺寸，更多尺寸可在「提示词」弹窗自定义。</div>
        </div>
        <div className="sm-foot">
          <span className="dim small">取消 = 本次不生图</span>
          <span style={{ flex: 1 }} />
          <button className="sm" onClick={() => gate.decide(null)}>取消</button>
          <button className="primary sm" title={`按 ${fmtSize(sel)} 排队生成`} onClick={() => gate.decide(sel)}>按所选尺寸生成</button>
        </div>
      </div>
    </div>
  );
}

function useSizeGate() {
  const [gate, setGate] = useState<SizeGateState | null>(null);

  async function ask(refs: { label: string; kind: string; url: string }[], target: string): Promise<string | null> {
    const dims = await Promise.all(refs.map(async (r) => {
      if (!r.url) return null;
      const d = await imgDims(r.url);
      return d ? { ...r, w: d.w, h: d.h } : null;
    }));
    const bad = dims.filter((x): x is SizeGateRef => !!x && `${x.w}x${x.h}` !== target);
    if (bad.length === 0) return target;
    const options = [target];
    for (const b of bad) {
      const s = fitSize(b.w, b.h);
      if (!options.includes(s)) options.push(s);
    }
    return new Promise<string | null>((resolve) => {
      setGate({ items: bad, target, options, decide: (v) => { setGate(null); resolve(v); } });
    });
  }

  const node = gate ? <SizeGateModal gate={gate} /> : null;
  return { ask, node };
}

/* ================= 参考图选择弹窗 ================= */


function RefPicker({ shot, onClose, onSaved }: { shot: Shot; onClose: () => void; onSaved: () => void }) {
  const [cand, setCand] = useState<RefCandidates | null>(null);
  const [tab, setTab] = useState<'all' | 'character' | 'scene' | 'shot'>('all');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [focus, setFocus] = useState<number | null>(null);
  const [upscaling, setUpscaling] = useState(false);
  const [scaleText, setScaleText] = useState('4');
  const [cropOpen, setCropOpen] = useState(false);
  const [cropping, setCropping] = useState(false);
  const [cropErr, setCropErr] = useState('');

  useEffect(() => {
    let alive = true;
    api.refCandidates(shot.id)
      .then((r) => { if (alive) { setCand(r); setSel(r.selected); } })
      .catch((e) => { if (alive) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, [shot.id]);

  async function refreshCand() {
    const r = await api.refCandidates(shot.id);
    setCand(r);
    return r;
  }

  const cells = useMemo(() => {
    if (!cand) return [] as RefCandidateCell[];
    const pool = tab === 'all'
      ? [...cand.characters, ...cand.scenes, ...cand.shots]
      : tab === 'character' ? cand.characters : tab === 'scene' ? cand.scenes : cand.shots;
    const needle = q.trim().toLowerCase();
    return pool.filter((c) => !needle || `${c.label} ${c.caption}`.toLowerCase().includes(needle));
  }, [cand, tab, q]);

  const count = (k: 'all' | 'character' | 'scene' | 'shot') => !cand ? 0 : k === 'all'
    ? cand.characters.length + cand.scenes.length + cand.shots.length
    : k === 'character' ? cand.characters.length : k === 'scene' ? cand.scenes.length : cand.shots.length;

  const toggle = (id: number) => setSel((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));

  const focusCell = cand
    ? [...cand.characters, ...cand.scenes, ...cand.shots].find((c) => c.asset_id === focus) || null
    : null;
  const focusDims: [number, number] | null = focusCell?.width && focusCell.height
    ? [focusCell.width, focusCell.height] : null;

  const upscaleWhy = upscaling
    ? '超分进行中，等待完成即可'
    : !focusCell
      ? '先点一张候选图（再点一次取消勾选亦可）作为超分对象'
      : `按所选比例超分「${focusCell.caption || focusCell.label}」：形成新图并自动勾选${focusCell.kind === 'shot' ? '（不改来源镜头主图）' : '（角色/场景自动设为当前版本）'}`;
  const cropWhy = cropping
    ? '裁剪进行中，等待完成即可'
    : !focusCell
      ? '先点一张候选图（再点一次取消勾选亦可）作为裁剪对象'
      : !focusDims
        ? '该图缺少尺寸信息，无法裁剪'
        : `框选裁剪「${focusCell.caption || focusCell.label}」：在大图上拖框，裁剪形成新图并自动勾选${focusCell.kind === 'shot' ? '（不改来源镜头主图）' : '（角色/场景自动设为当前版本）'}`;

  async function doUpscale() {
    const n = Math.round(Number(scaleText));
    if (!focus || upscaling || !(n >= 2 && n <= 4)) return;
    setUpscaling(true);
    setErr('');
    try {
      const r = await api.upscaleAsset(focus, n);
      await refreshCand();
      setSel((cur) => (cur.includes(r.asset_id) ? cur : [...cur, r.asset_id]));
      setFocus(r.asset_id);
      notify(`超分完成：v${r.from_version} → 新图 v${r.version}（${fmtSize(r.size)}），已勾选，确认添加即生效`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setUpscaling(false);
    }
  }

  async function doCrop(box: { x: number; y: number; w: number; h: number }) {
    if (!focus || cropping) return;
    setCropping(true);
    setCropErr('');
    try {
      const r = await api.cropAsset(focus, box);
      await refreshCand();
      setSel((cur) => (cur.includes(r.asset_id) ? cur : [...cur, r.asset_id]));
      setFocus(r.asset_id);
      setCropOpen(false);
      notify(`裁剪完成：v${r.from_version} → 新图 v${r.version}（${fmtSize(r.size)}），已勾选，确认添加即生效`);
    } catch (e) {
      setCropErr(e instanceof Error ? e.message : String(e));
    } finally {
      setCropping(false);
    }
  }

  async function save(reset = false) {
    setBusy(true);
    setErr('');
    try {
      await api.saveShotRefs(shot.id, reset ? { reset: true } : { asset_ids: sel });
      notify(reset ? '已恢复默认参考图（角色图 + 场景图）' : sel.length ? `参考图已保存（${sel.length} 张）` : '已清空参考图：生成图将走文生图');
      onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <>
    <Modal
      width={1000}
      title={`镜头 #${shot.sequence} 的参考图`}
      sub={<span>宫格多选，顺序即提示词里的 image 1/2… · 已选 {sel.length} 张{sel.length === 0 ? '（= 文生图）' : ''}</span>}
      onClose={onClose}
      footer={(
        <>
          <span className="dim small" title="参考图是生成主图的依据；保存为空 = 文生图，生成时不带参考图">
            参考图按添加顺序排列；一张不选直接确认 = 清空参考图，改走文生图。
          </span>
          <span style={{ flex: 1 }} />
          <button
            className="sm"
            disabled={busy || upscaling || cropping || !focusCell || !focusDims || !srcOf(focusCell)}
            title={cropWhy}
            onClick={() => { setCropErr(''); setCropOpen(true); }}
          >✂ 裁剪</button>
          <UpscaleBar
            dims={focusDims}
            value={scaleText}
            onChange={setScaleText}
            disabled={busy || upscaling || !focusCell}
            why={upscaleWhy}
            busy={upscaling}
            onRun={doUpscale}
          />
          {cand?.customized && (
            <button className="ghost sm" disabled={busy} title="丢弃人工选择，回到默认的角色定妆图 + 场景空镜图" onClick={() => save(true)}>恢复默认</button>
          )}
          <button className="sm" onClick={onClose}>取消</button>
          <button className="primary sm" disabled={busy || !cand} title={sel.length ? '把勾选的图按顺序保存为本镜头的参考图' : '一张不选直接确认 = 清空参考图，该镜头改为文生图'} onClick={() => save(false)}>确认添加</button>
        </>
      )}
    >
      <div className="vm-tabs">
        {(['all', 'character', 'scene', 'shot'] as const).map((k) => (
          <button key={k} className={`sm ${tab === k ? 'on' : ''}`} onClick={() => setTab(k)} title={`只看${k === 'all' ? '全部候选' : KIND_CN[k] + '图'}`}>
            {k === 'all' ? '全部' : KIND_CN[k]} {count(k)}
          </button>
        ))}
        <input value={q} placeholder="搜索角色 / 场景 / 分镜号…" onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 160 }} />
      </div>
      {err && <div className="err-text small">{err}</div>}
      <div className="ref-grid">
        {cells.map((c) => {
          const on = sel.includes(c.asset_id);
          return (
            <div
              key={c.asset_id}
              className={`ref-cell ${c.kind} ${on ? 'sel' : ''} ${focus === c.asset_id ? 'focus' : ''}`}
              title={`${KIND_CN[c.kind]}：${c.label}${c.kind === 'shot' ? `（分镜 #${c.sequence}${c.is_main ? ' · 主图' : ''}）` : ''}\n点击${on ? '取消勾选' : '勾选'}；最近点击的图作为「超分」对象`}
              onClick={() => { setFocus(c.asset_id); toggle(c.asset_id); }}
            >
              <div className="graphic">
                {srcOf(c) ? <img src={srcOf(c)} alt={c.label} loading="lazy" /> : <span>{KIND_EMOJI[c.kind]}</span>}
                {c.width && c.height ? <span className="dimtag" title="记录尺寸（宽×高）；悬停放大浮层显示文件实际尺寸">{c.width}×{c.height}</span> : null}
              </div>
              <span className={`tag ${c.kind === 'character' ? 'ok' : c.kind === 'scene' ? 'violet' : 'warn'}`}>
                {c.kind === 'shot' ? `分镜 #${c.sequence}` : KIND_CN[c.kind]}
              </span>
              <span className="tick">{on ? '✓' : ''}</span>
              <div className="cap">{c.caption || c.label}</div>
            </div>
          );
        })}
        {cand && cells.length === 0 && <div className="dim small" style={{ padding: 12 }}>没有匹配的候选图</div>}
        {!cand && !err && <div className="dim small" style={{ padding: 12 }}>加载候选图中…</div>}
      </div>
    </Modal>
    {cropOpen && focusCell && focusDims && srcOf(focusCell) && (
      <CropView
        src={srcOf(focusCell)}
        dims={focusDims}
        title={`裁剪参考图：${focusCell.caption || focusCell.label}`}
        busy={cropping}
        err={cropErr || undefined}
        onCancel={() => { if (!cropping) setCropOpen(false); }}
        onConfirm={doCrop}
      />
    )}
    </>
  );
}

/* ================= 主图选择弹窗（唯一主图，可共享） ================= */
function MainPicker({ shot, onClose, onSaved }: { shot: Shot; onClose: () => void; onSaved: () => void }) {
  const [cand, setCand] = useState<MainCandidates | null>(null);
  const [picked, setPicked] = useState<number | null>(shot.fusion_asset?.id ?? null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [delMode, setDelMode] = useState(false);
  const [delSel, setDelSel] = useState<number[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [upscaling, setUpscaling] = useState(false);
  const [scaleText, setScaleText] = useState('4');
  const [cropOpen, setCropOpen] = useState(false);
  const [cropping, setCropping] = useState(false);
  const [cropErr, setCropErr] = useState('');

  async function load() {
    setErr('');
    try {
      setCand(await api.mainCandidates(shot.id));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }

  useEffect(() => { load(); }, [shot.id]);

  async function save() {
    if (!picked || picked === cand?.current) { onClose(); return; }
    setBusy(true);
    setErr('');
    try {
      await api.setShotMain(shot.id, picked);
      notify('主图已更新（每个镜头只有一张主图）');
      onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  async function doDelete() {
    setBusy(true);
    setErr('');
    try {
      const r = await api.deleteShotVersions(shot.id, delSel);
      notify(`已删除 ${r.deleted.length} 张分镜图`);
      if (picked && delSel.includes(picked)) setPicked(cand?.current ?? null);
      setConfirming(false);
      setDelMode(false);
      setDelSel([]);
      setBusy(false);
      load();
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setConfirming(false);
      setBusy(false);
    }
  }

  function toggleDel(assetId: number) {
    setDelSel((prev) => prev.includes(assetId) ? prev.filter((x) => x !== assetId) : [...prev, assetId]);
  }

  async function doUpscale() {
    const n = Math.round(Number(scaleText));
    if (!picked || upscaling || !(n >= 2 && n <= 4)) return;
    setUpscaling(true);
    setErr('');
    try {
      const r = await api.upscaleShotVersion(shot.id, picked, n);
      setPicked(r.asset_id);
      await load();
      onSaved();
      notify(`超分完成：v${r.from_version} → 新图 v${r.version}（${fmtSize(r.size)}），已设为主图`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setUpscaling(false);
    }
  }

  async function doCrop(box: { x: number; y: number; w: number; h: number }) {
    if (!picked || cropping) return;
    setCropping(true);
    setCropErr('');
    try {
      const r = await api.cropShotVersion(shot.id, picked, box);
      setPicked(r.asset_id);
      await load();
      onSaved();
      setCropOpen(false);
      notify(`裁剪完成：v${r.from_version} → 新图 v${r.version}（${fmtSize(r.size)}），已设为主图`);
    } catch (e) {
      setCropErr(e instanceof Error ? e.message : String(e));
    } finally {
      setCropping(false);
    }
  }

  const pickedOwn = (cand?.own || []).some((it) => it.asset_id === picked);
  const pickedCell = (cand?.own || []).find((it) => it.asset_id === picked);
  const pickedDims: [number, number] | null = pickedCell?.width && pickedCell.height
    ? [pickedCell.width, pickedCell.height] : null;
  const upscaleWhy = upscaling
    ? '超分进行中，等待完成即可'
    : !picked
      ? '先点选一张本镜头已生成的分镜图'
      : !pickedOwn
        ? '只能超分本镜头自己生成的版本（共享图请到来源镜头操作）'
        : delMode
          ? '先退出多选删除模式，再点超分'
          : '按所选比例等比放大提升清晰度（本机 Real-ESRGAN）：形成新图并自动设为主图';
  const cropWhy = cropping
    ? '裁剪进行中，等待完成即可'
    : !picked
      ? '先点选一张本镜头已生成的分镜图'
      : !pickedOwn
        ? '只能裁剪本镜头自己生成的版本（共享图请到来源镜头操作）'
        : delMode
          ? '先退出多选删除模式，再点裁剪'
          : !pickedDims
            ? '该图缺少尺寸信息，无法裁剪'
            : '在大图上拖框选择要保留的区域（本机 ffmpeg）：形成新图并自动设为主图';

  const delCaptions = (cand?.own || []).filter((it) => delSel.includes(it.asset_id)).map((it) => it.caption || `v${it.version}`);

  const cell = (
    item: { asset_id: number; version: number; caption: string; is_current: boolean; url?: string | null; media_url?: string | null; width?: number | null; height?: number | null; shared?: boolean; sequence?: number },
    extra?: ReactNode,
    own = false,
  ) => {
    const on = picked === item.asset_id;
    const selected = delSel.includes(item.asset_id);
    const delBlocked = delMode && own && item.is_current;
    const title = delMode
      ? own
        ? delBlocked
          ? '当前主图不可删除：先切换主图，再删这个版本'
          : '点击勾选 / 取消勾选要删除的版本'
        : '删除模式下只能删本镜头自己的版本'
      : `${item.caption || `v${item.version}`}\n点击${on ? '保持' : '选为'}该镜头主图`;
    return (
      <div
        key={item.asset_id}
        className={`main-cell ${on ? 'sel' : ''} ${selected ? 'dsel' : ''} ${delBlocked ? 'dlock' : ''}`}
        title={title}
        onClick={() => {
          if (delMode) {
            if (own && !item.is_current) toggleDel(item.asset_id);
            return;
          }
          setPicked(item.asset_id);
        }}
      >
        <div className="graphic">
          {srcOf(item) ? <img src={srcOf(item)} alt={`v${item.version}`} loading="lazy" /> : <span>🖼</span>}
          <span className="vtag">{extra || `v${item.version}`}</span>
          {item.width && item.height ? <span className="dimtag" title="记录尺寸（宽×高）；悬停放大浮层显示文件实际尺寸">{item.width}×{item.height}</span> : null}
          {item.shared && <span className="sharetag" title="该图同时被多个镜头用作主图">已共享</span>}
          {item.is_current && <span className="curtag">当前</span>}
          {delMode && own && !item.is_current && (
            <span className="deltag">{selected ? '✓ 待删' : '○'}</span>
          )}
        </div>
        <div className="cap">{item.caption || `v${item.version}`}</div>
      </div>
    );
  };

  return (
    <>
    <Modal
      width={980}
      title={`镜头 #${shot.sequence} 的主图`}
      sub={<span>主图唯一；可以复用其他分镜已生成的主图（共享）</span>}
      onClose={onClose}
      footer={(
        <>
          <span className="dim small" title="主图决定说话视频与成片的画面；参考图只用于生成新图">
            主图 = 该镜头最终画面（说话视频、成片用）；切换只动指针，删除请用「多选删除」。
          </span>
          <span style={{ flex: 1 }} />
          <button
            className="sm"
            disabled={busy || upscaling || cropping || !picked || !pickedOwn || delMode || !pickedDims || !srcOf(pickedCell ?? null)}
            title={cropWhy}
            onClick={() => { setCropErr(''); setCropOpen(true); }}
          >✂ 裁剪</button>
          <UpscaleBar
            dims={pickedDims}
            value={scaleText}
            onChange={setScaleText}
            disabled={busy || upscaling || !picked || !pickedOwn || delMode}
            why={upscaleWhy}
            busy={upscaling}
            onRun={doUpscale}
          />
          <button className="sm" onClick={onClose}>取消</button>
          <button className="primary sm" disabled={busy || upscaling || !picked} title={picked ? '把选中图设为该镜头主图' : '先点选一张图'} onClick={save}>设为主图</button>
        </>
      )}
    >
      {err && <div className="err-text small">{err}</div>}
      <div className="main-sec">
        <div className="sec-t">
          <b>本镜头已生成的图</b>
          <span className="dim small">{delMode ? '点图勾选要删的版本；当前主图不可勾选' : '按版本倒序，点选一张'}</span>
          <span style={{ flex: 1 }} />
          {!delMode && (cand?.own.length ?? 0) > 0 && (
            <button className="ghost sm" title="进入多选模式，勾选本镜头已生成的图批量删除（被引用的版本会被拒绝）" onClick={() => setDelMode(true)}>🗑 多选删除</button>
          )}
          {delMode && (
            <>
              <span className="dim small">已选 {delSel.length}</span>
              <button className="ghost sm" title="退出删除模式，不删任何图" onClick={() => { setDelMode(false); setDelSel([]); }}>退出</button>
              <button
                className="danger sm"
                disabled={busy || delSel.length === 0}
                title={delSel.length === 0 ? '先勾选要删除的版本' : `删除选中的 ${delSel.length} 个版本（不可恢复）`}
                onClick={() => setConfirming(true)}
              >删除所选（{delSel.length}）</button>
            </>
          )}
        </div>
        {cand && cand.own.length === 0 && (
          <div className="dim small" style={{ padding: 8 }}>
            本镜头还没有生成过图：先写提示词点「生成图」，或直接用下方其他分镜的主图。
          </div>
        )}
        <div className="main-grid">{cand?.own.map((it) => cell(it, undefined, true))}</div>
      </div>
      <div className="main-sec">
        <div className="sec-t"><b>复用其他分镜的主图</b><span className="dim small">已共享 = 正被多个镜头使用</span></div>
        {cand && cand.others.length === 0 && <div className="dim small" style={{ padding: 8 }}>其他分镜还没有主图</div>}
        <div className="main-grid">
          {cand?.others.map((it) => cell({ ...it, caption: it.caption || `分镜 #${it.sequence}`, shared: it.shared }, `#${it.sequence}`))}
        </div>
      </div>
      {confirming && (
        <Confirm
          title={`确认删除这 ${delSel.length} 张分镜图？`}
          lines={[
            `将删除：${delCaptions.join('、')}`,
            '删除后不可恢复；云盘上的历史成片不受影响。',
            '当前主图、被说话视频任务引用的版本不会被删除。',
          ]}
          confirmText="删除"
          onOk={doDelete}
          onCancel={() => setConfirming(false)}
        />
      )}
    </Modal>
    {cropOpen && pickedCell && pickedDims && srcOf(pickedCell) && (
      <CropView
        src={srcOf(pickedCell)}
        dims={pickedDims}
        title={`裁剪主图：${pickedCell.caption || `v${pickedCell.version}`}`}
        busy={cropping}
        err={cropErr || undefined}
        onCancel={() => { if (!cropping) setCropOpen(false); }}
        onConfirm={doCrop}
      />
    )}
    </>
  );
}

/* ================= 提示词弹窗（一份提示词：有参考图=图生图，无=文生图） ================= */
function PromptDialog({
  shot, defaultSize, onClose, onSaved, onEditRefs,
}: { shot: Shot; defaultSize: string; onClose: () => void; onSaved: () => void; onEditRefs: () => void }) {
  const p = shot.image_prompt || {};
  const [zh, setZh] = useState(p.zh || '');
  const [en, setEn] = useState(p.en || '');
  const [size, setSize] = useState(shot.gen_size || '');
  const [busy, setBusy] = useState(false);
  const [aiBusy, setAiBusy] = useState<'' | 'write' | 'optimize'>('');
  // 用户最后编辑的是哪一栏：优化时以它为准，另一栏只作对照
  const [basis, setBasis] = useState<'zh' | 'en'>('zh');
  const [refs, setRefs] = useState(shot.refs_effective || []);
  const [refBusy, setRefBusy] = useState(false);
  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [overIdx, setOverIdx] = useState<number | null>(null);
  const [genGate, setGenGate] = useState(false);
  const [useTr, setUseTr] = useState(true);
  const [err, setErr] = useState('');
  const sizeGate = useSizeGate();

  const effSize = size || defaultSize;
  const zhDirty = zh.trim() !== (p.zh || '').trim();

  useEffect(() => { setRefs(shot.refs_effective || []); }, [shot.refs_effective]);

  useEffect(() => {
    if (dragIdx === null) return;
    const up = () => {
      if (overIdx !== null && overIdx !== dragIdx) moveRef(dragIdx, overIdx);
      setDragIdx(null);
      setOverIdx(null);
    };
    window.addEventListener('mouseup', up);
    return () => window.removeEventListener('mouseup', up);
  }, [dragIdx, overIdx]); // eslint-disable-line react-hooks/exhaustive-deps

  async function removeRef(assetId: number) {
    const rest = refs.filter((it) => it.asset_id !== assetId);
    setRefBusy(true);
    setErr('');
    try {
      await api.saveShotRefs(shot.id, { asset_ids: rest.map((it) => it.asset_id) });
      setRefs(rest);
      onSaved();
      notify(rest.length ? '参考图已删除' : '参考图已清空：保存生图时将走文生图');
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
    setRefBusy(false);
  }

  async function moveRef(from: number, to: number) {
    if (from === to || to < 0 || to >= refs.length) return;
    const next = refs.slice();
    const [it] = next.splice(from, 1);
    next.splice(to, 0, it);
    setRefBusy(true);
    setErr('');
    try {
      await api.saveShotRefs(shot.id, { asset_ids: next.map((x) => x.asset_id) });
      setRefs(next);
      onSaved();
      notify(`参考图顺序已调整：「${it.label}」现在是 image ${to + 1}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
    setRefBusy(false);
  }

  async function ai() {
    setAiBusy('write');
    setErr('');
    try {
      const d = await api.promptDraft(shot.id, {});
      if (d.zh) setZh(d.zh);
      if (d.en) setEn(d.en);
      setBasis('zh');
      notify('草稿已填入输入框（未保存、不会自动生成图）');
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
    setAiBusy('');
  }

  async function optimize() {
    setAiBusy('optimize');
    setErr('');
    try {
      const d = await api.optimizePrompt('shot', shot.id, { zh, en, basis });
      if (d.zh) setZh(d.zh);
      if (d.en) setEn(d.en);
      notify('优化稿已填入输入框（未保存、不会自动生成图）');
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
    setAiBusy('');
  }

  async function doSave(next: 'save' | 'translate' | 'gen', useTranslate = false) {
    setBusy(true);
    setErr('');
    try {
      let useSize = effSize;
      if (next === 'gen') {
        const chosen = await sizeGate.ask(
          refs.map((it) => ({ label: `${KIND_CN[it.kind]}：${it.label}`, kind: it.kind, url: srcOf(it) })),
          effSize,
        );
        if (!chosen) { setBusy(false); return; }
        useSize = chosen;
        if (chosen !== effSize) setSize(chosen);
      }
      if (next === 'translate' || (next === 'gen' && useTranslate)) {
        const r = await api.translatePrompt('shot', shot.id, { zh });
        if (r.en) setEn(r.en);
        if (next === 'translate') {
          notify('已翻译并保存（英文提示词已回填）');
          onSaved();
          setBusy(false);
          return;
        }
        await api.regenShot(shot.id, undefined, useSize);
        notify(`已按翻译后的英文保存，生成图已排队（${fmtSize(useSize)}）`);
      } else {
        await api.savePrompt('shot', shot.id, { zh, en, size: useSize });
        if (next === 'gen') {
          await api.regenShot(shot.id, undefined, useSize);
          notify(`提示词已保存，生成图已排队（${fmtSize(useSize)}）`);
        } else {
          notify('提示词已保存');
        }
      }
      onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  function save(next: 'save' | 'translate' | 'gen') {
    if (next === 'translate' && !zh.trim()) { setErr('中文提示词为空，无法翻译'); return; }
    if (next === 'gen') {
      if (!zh.trim() && !en.trim()) { setErr('中文和英文提示词都为空，先写点内容'); return; }
      if (zhDirty && zh.trim()) {
        setUseTr(true);
        setGenGate(true);
        return;
      }
      if (!en.trim()) { setErr('英文提示词为空：先「保存并翻译」或手写英文'); return; }
    }
    doSave(next);
  }

  const field = (label: string, hint: string, value: string, set: (v: string) => void, rows: number, ph: string, minH: number) => (
    <>
      <div className="pe-label" title={hint}>{label}</div>
      <textarea
        value={value}
        rows={rows}
        placeholder={ph}
        spellCheck={false}
        onChange={(e) => set(e.target.value)}
        style={{ width: '100%', minHeight: minH, resize: 'vertical', fontFamily: 'inherit', fontSize: 12, lineHeight: 1.6 }}
      />
    </>
  );

  return (
    <>
      <Modal
        width={920}
        title={(
          <span className="row" style={{ gap: 8 }}>
            镜头 #{shot.sequence} 的提示词
            {shot.needs_talking && <Chip kind="ok" title="说话镜头">说话</Chip>}
            <span className="dim small" style={{ fontWeight: 400 }}>{shot.characters.map((c) => c).join('、')}</span>
          </span>
        )}
        sub={<Tip text={shot.dialogue || ''} className="clip dim small">{shot.dialogue ? `“${shot.dialogue}”` : '无台词'}</Tip>}
        onClose={onClose}
        footer={(
          <>
            <span className="dim small">只保存文本，不会自动生成图</span>
            <span style={{ flex: 1 }} />
            <button className="sm" disabled={busy} title="只保存中英提示词" onClick={() => save('save')}>💾 保存提示词</button>
            <button className="sm" disabled={busy || !zh.trim()} title={zh.trim() ? '把中文翻译成英文并保存中英两层' : '中文提示词为空，无法翻译'} onClick={() => save('translate')}>🌐 保存并翻译</button>
            <button className="primary sm" disabled={busy || !en.trim()} title={en.trim() ? `保存提示词并排队生成一版新图（尺寸 ${fmtSize(effSize)}）` : '英文提示词为空：先翻译或手写'} onClick={() => save('gen')}>🖼 保存并生成图</button>
          </>
        )}
      >
        <div className="vm-tabs">
          <Chip
            kind={refs.length ? 'run' : ''}
            title={refs.length
              ? '图生图：生成时带上参考图，提示词按 image 1 / image 2… 描述每张图的作用'
              : '文生图：没有参考图，生成时按纯文字描述，提示词里不要写 image 1/2'}
          >{refs.length ? `图生图 · ${refs.length} 张参考图` : '文生图'}</Chip>
          <SizePicker value={size} fallback={defaultSize} onChange={setSize} />
          <span style={{ flex: 1 }} />
          <button className="ghost sm" title="打开参考图弹窗，选择本镜头用作生成依据的图；删除全部参考图即改为文生图" onClick={onEditRefs}>编辑参考图…</button>
        </div>
        <div className="refseq" title="参考图按顺序对应提示词里的 image 1 / image 2…；按住缩略图拖动可调整顺序；点右上角 ✕ 删除该参考图">
          <span className="dim small">{refs.length ? '参考图顺序（可拖动排序）' : '无参考图'}</span>
          {refs.map((it, i) => (
            <span
              key={it.asset_id}
              className={`refseq-item ${dragIdx === i ? 'dragging' : ''} ${dragIdx !== null && overIdx === i && dragIdx !== i ? 'dragover' : ''}`}
              title={`${KIND_CN[it.kind]}：${it.label}\n拖动调整顺序（image ${i + 1}）`}
              onMouseDown={(e) => {
                if (refBusy || (e.target as Element).closest('.refx')) return;
                e.preventDefault();
                setDragIdx(i);
                setOverIdx(i);
              }}
              onMouseEnter={() => { if (dragIdx !== null && dragIdx !== i) setOverIdx(i); }}
            >
              <span className="refwrap">
                <Thumb url={srcOf(it)} kind={it.kind} alt={it.label} badge={String(i + 1)} />
                <button className="refx" disabled={refBusy} title="删除这张参考图（全部删除=文生图）" onClick={() => removeRef(it.asset_id)}>✕</button>
              </span>
              <em>{it.label}</em>
            </span>
          ))}
          {refs.length === 0 && <span className="dim small">没有参考图：按纯文字生成，提示词里不要写 image 1/2</span>}
        </div>
        <div className="ai-row">
          <button className="sm" disabled={!!aiBusy || busy} title="让 AI 按镜头事实写一版草稿（有参考图按图生图、没有按文生图），只填输入框，不保存不生成图" onClick={ai}>
            {aiBusy === 'write' ? '⏳ 正在写…' : '🪄 AI 写提示词'}
          </button>
          <button
            className="sm"
            disabled={!!aiBusy || busy || (!zh.trim() && !en.trim())}
            title={zh.trim() || en.trim()
              ? '以你最后编辑的那一栏为底稿，按参考图有无（图生图/文生图）与画面硬约束优化提示词（只填输入框，不保存不生成图）'
              : '中英提示词都为空，先写点内容或点「AI 写提示词」再优化'}
            onClick={optimize}
          >
            {aiBusy === 'optimize' ? '⏳ 正在优化…' : '✨ AI 优化当前提示词'}
          </button>
          <span className="dim small">AI 辅助只填输入框，需人工确认后保存</span>
        </div>
        {err && <div className="err-text small">{err}</div>}
        {field('中文提示词', '人工审阅版；AI 优化以你最后改的那栏为准', zh, (v) => { setZh(v); setBasis('zh'); }, 3, '中文画面描述', 76)}
        {field('英文提示词（实际生图）', '真正喂给 flux 的英文提示词；手动改这里后，AI 优化以此为准', en, (v) => { setEn(v); setBasis('en'); }, 4, 'English prompt used by flux', 96)}
      </Modal>
      {genGate && (
        <div className="modal-mask" style={{ zIndex: 80 }} onMouseDown={(e) => { if (e.target === e.currentTarget) setGenGate(false); }}>
          <div className="smodal" style={{ width: 560 }}>
            <div className="sm-head">
              <div className="sm-title"><b>中文提示词已修改</b><span className="dim small">保存并生成图前确认</span></div>
              <button className="ghost sm" title="取消本次操作" onClick={() => setGenGate(false)}>✕</button>
            </div>
            <div className="sm-body">
              <label className="row" style={{ gap: 8, alignItems: 'center', cursor: 'pointer' }}
                title="勾选：先用大模型把修改后的中文翻译成英文再生图；不勾选：直接用当前英文提示词生图">
                <input type="checkbox" checked={useTr} onChange={(e) => setUseTr(e.target.checked)} />
                <span>使用翻译后的英文提示词（按修改后的中文重新翻译）</span>
              </label>
              <div className="dim small">
                {useTr
                  ? '先调大模型翻译中文并回填英文，再保存并排队生成图。'
                  : en.trim()
                    ? '不翻译：直接保存当前英文提示词并生图。'
                    : '不翻译且英文为空：无法生图，请勾选翻译或取消后手写英文。'}
              </div>
            </div>
            <div className="sm-foot">
              <span className="dim small">取消 = 本次不保存、不生图</span>
              <span style={{ flex: 1 }} />
              <button className="sm" onClick={() => setGenGate(false)}>取消</button>
              <button
                className="primary sm"
                disabled={busy || (!useTr && !en.trim())}
                title={(!useTr && !en.trim()) ? '英文提示词为空：勾选使用翻译，或取消后手写英文' : '按勾选状态保存并排队生成图'}
                onClick={() => { setGenGate(false); doSave('gen', useTr); }}
              >确定</button>
            </div>
          </div>
        </div>
      )}
      {sizeGate.node}
    </>
  );
}

/* ================= 说话视频历史浮层（当前采用 + 预览 / 切换 / 删除） ================= */
function TalkVideosModal({ shot, onClose, onSaved }: { shot: Shot; onClose: () => void; onSaved: () => void }) {
  const [data, setData] = useState<TalkVideos | null>(null);
  const [selId, setSelId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [delId, setDelId] = useState<number | null>(null);

  async function load(keepSel: boolean) {
    setErr('');
    try {
      const r = await api.talkVideos(shot.id);
      setData(r);
      setSelId((prev) => (
        keepSel && prev && r.items.some((i) => i.id === prev)
          ? prev
          : r.current ?? r.items[0]?.id ?? null
      ));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }

  useEffect(() => { load(false); }, [shot.id]);

  const sel = data?.items.find((v) => v.id === selId) || null;
  const selUrl = sel ? sel.url || sel.media_url || '' : '';

  async function adopt(v: TalkVideo) {
    if (busy) return;
    setBusy(true);
    setErr('');
    try {
      await api.adoptTalkVideo(shot.id, v.id);
      notify(`已把 v${v.version} 设为该分镜采用的视频`);
      await load(true);
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function del(v: TalkVideo) {
    if (busy) return;
    setBusy(true);
    setErr('');
    try {
      await api.deleteTalkVideos(shot.id, [v.id]);
      notify(`已删除 v${v.version} 的成片（记录与文件）`);
      setDelId(null);
      if (selId === v.id) setSelId(null);
      await load(false);
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setDelId(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={`镜头 #${shot.sequence} · 说话视频`}
      sub="当前采用 + 全部历史成片"
      width={880}
      onClose={onClose}
      footer={sel ? (
        <>
          <span className="tiny dim mono" style={{ wordBreak: 'break-all' }}>{selUrl}</span>
          <span style={{ flex: 1 }} />
          <button className="sm ghost" title="复制该版本地址" onClick={() => navigator.clipboard?.writeText(selUrl).then(() => notify('地址已复制'))}>📋 复制地址</button>
          <button className="sm" title="在新窗口打开该版本原文件" onClick={() => window.open(selUrl, '_blank')}>↗ 新窗口</button>
        </>
      ) : undefined}
    >
      {sel && (
        <video
          key={sel.id}
          src={selUrl}
          controls
          autoPlay
          playsInline
          style={{ width: '100%', maxHeight: '46vh', background: '#000', borderRadius: 8 }}
        />
      )}
      <div className="tv-list">
        {data?.items.map((v) => (
          <div key={v.id} className={`tv-row ${v.id === selId ? 'cur' : ''}`}>
            <button className="tv-play" title="在浮层里预览这一版" onClick={() => { setSelId(v.id); setDelId(null); }}>▶</button>
            <span className="tv-main">
              <b>v{v.version}</b>
              <em className="dim tiny">
                {(v.created_at || '').slice(0, 16).replace('T', ' ')}
                {v.duration_sec ? ` · ${Math.round(v.duration_sec * 10) / 10}s` : ''}
                {v.source_label ? ` · ${v.source_label}` : ''}
                {v.task_no ? ` · ${v.task_no}` : ''}
              </em>
            </span>
            {v.is_current && <Chip kind="ok" title="分镜展示与合成导出都使用这一版">当前采用</Chip>}
            {!v.is_current && (
              <button
                className="sm ghost"
                disabled={busy}
                title={`把 v${v.version} 设为该分镜采用的视频（合成导出按它取片）`}
                onClick={() => adopt(v)}
              >设为分镜视频</button>
            )}
            {delId === v.id ? (
              <>
                <button className="sm" disabled={busy} title="确认删除该版本的记录与文件（不可恢复）" onClick={() => del(v)}>确认删除</button>
                <button className="sm ghost" disabled={busy} onClick={() => setDelId(null)}>取消</button>
              </>
            ) : (
              <button
                className="sm ghost"
                disabled={busy || v.is_current}
                title={v.is_current ? '当前采用的视频不能删除；先把其他版本设为分镜视频再删' : '删除该历史成片（记录与文件一并删除，不可恢复）'}
                onClick={() => setDelId(v.id)}
              >删除</button>
            )}
          </div>
        ))}
        {data && data.items.length === 0 && (
          <div className="dim small" style={{ padding: 18, textAlign: 'center' }}>还没有任何历史成片</div>
        )}
      </div>
      {err && <div className="err-text small">{err}</div>}
    </Modal>
  );
}

/* ================= 列表页 ================= */
const FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'speak', label: '说话镜头' },
  { key: 'nomain', label: '无主图' },
  { key: 'noprompt', label: '未写提示词' },
  { key: 'abandoned', label: '已放弃' },
] as const;
type FilterKey = typeof FILTERS[number]['key'];

/* 视频（说话视频）状态筛选：与上方 chips、搜索为 AND 关系 */
const TALK_FILTERS = [
  { key: 'all', label: '全部视频状态' },
  { key: 'none', label: '未合成' },
  { key: 'pending', label: '待确认' },
  { key: 'rendering', label: '进行中' },
  { key: 'done', label: '已完成' },
  { key: 'failed', label: '失败' },
  { key: 'skipped', label: '已跳过' },
] as const;
type TalkFilterKey = typeof TALK_FILTERS[number]['key'];

function talkMatch(s: Shot, key: TalkFilterKey): boolean {
  if (key === 'all') return true;
  const st = s.talk_task?.status;
  if (key === 'none') return s.needs_talking && !s.talk_task && !s.clip_asset;
  if (key === 'pending') return st === 'PENDING';
  if (key === 'rendering') return st === 'RENDERING';
  if (key === 'done') return st === 'DONE' || (!s.talk_task && !!s.clip_asset);
  if (key === 'failed') return st === 'FAILED';
  return st === 'SKIPPED';
}

export default function Shots({ data, skeleton, run, reload }: ViewProps) {
  const story = data.story;
  const shots = data.shots;
  const defaultSize = skeleton?.sizes?.fusion || '368x640';
  const [filter, setFilter] = useState<FilterKey>('all');
  const [talkFilter, setTalkFilter] = useState<TalkFilterKey>('all');
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [refId, setRefId] = useState<number | null>(null);
  const [mainId, setMainId] = useState<number | null>(null);
  const [promptId, setPromptId] = useState<number | null>(null);
  const [composeBusy, setComposeBusy] = useState(false);
  const [composeGate, setComposeGate] = useState<string[] | null>(null);
  const [talkVid, setTalkVid] = useState<number | null>(null);
  const [regenTalk, setRegenTalk] = useState<Shot | null>(null);
  const sizeGate = useSizeGate();

  useEffect(() => {
    if (!talkVid) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setTalkVid(null); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [talkVid]);

  const charName = useMemo(
    () => Object.fromEntries(data.characters.map((c) => [c.char_id, c.name || c.char_id])),
    [data.characters],
  );

  const hasJobs = data.jobs.some((j) => j.status === 'QUEUED' || j.status === 'RUNNING');
  useAutoReload(hasJobs, 3200, reload);

  const active = shots.filter((s) => !s.abandoned);
  const speaking = active.filter((s) => s.needs_talking);
  const stat = {
    shots: shots.length,
    speaking: speaking.length,
    main: active.filter((s) => s.fusion_asset).length,
    dubbed: speaking.filter((s) => s.audio_url).length,
    talkDone: speaking.filter((s) => s.talk_task?.status === 'DONE').length,
    abandoned: shots.length - active.length,
  };

  const rows = shots.filter((s) => {
    if (filter === 'speak' && (!s.needs_talking || s.abandoned)) return false;
    if (filter === 'nomain' && (s.fusion_asset || s.abandoned)) return false;
    if (filter === 'noprompt' && ((s.image_prompt.en || '').trim() || s.abandoned)) return false;
    if (filter === 'abandoned' && !s.abandoned) return false;
    if (!talkMatch(s, talkFilter)) return false;
    if (!q.trim()) return true;
    const hay = [
      s.shot_id, String(s.sequence), s.dialogue, s.action, s.expression, s.emotion,
      s.visual_description, s.background_description,
      ...(s.characters || []).map((c) => charName[c] || c),
    ].join(' ').toLowerCase();
    return hay.includes(q.trim().toLowerCase());
  });

  const promptShot = shots.find((s) => s.id === promptId) || null;
  const refShot = shots.find((s) => s.id === refId) || null;
  const mainShot = shots.find((s) => s.id === mainId) || null;
  const talkShot = shots.find((s) => s.id === talkVid) || null;

  async function act(fn: () => Promise<unknown>, ok: string) {
    if (busy) return;
    setBusy(true);
    const r = await run(fn, ok);
    setBusy(false);
    if (r !== undefined) reload();
  }

  const genImage = async (s: Shot) => {
    if (busy) return;
    setBusy(true);
    const target = s.gen_size || defaultSize;
    const chosen = await sizeGate.ask(
      s.refs_effective.map((it) => ({ label: `${KIND_CN[it.kind]}：${it.label}`, kind: it.kind, url: srcOf(it) })),
      target,
    );
    setBusy(false);
    if (!chosen) return;
    act(() => api.regenShot(s.id, undefined, chosen === target ? undefined : chosen), `生成图已排队（${fmtSize(chosen)}，worker 串行执行）`);
  };
  const cancelGen = (jobId: number) => act(() => api.cancelJob(jobId), '已取消排队中的生成图');
  const dub = (s: Shot) => act(() => api.regenAudio(s.id), '配音合成已排队');
  const talk = async (s: Shot, force = false) => {
    if (busy) return;
    const t0 = s.talk_task;
    // 已有任务数据（待确认/进行中/已出片）：默认跳到工作台；force=按当前主图重新提交
    if (!force && t0 && ['PENDING', 'RENDERING', 'DONE'].includes(t0.status)) {
      window.open(t0.workbench_url, '_blank');
      return;
    }
    // 无数据：先补充（缺配音后端自动补），完成就跳工作台 —— 一步到位，不用再点第二次
    const w = window.open('', '_blank');           // 点击当下先占窗口，异步完成后导航，避免被拦截
    setBusy(true);
    const r = await run(
      () => api.submitShotTalk(s.id),
      force ? '已按当前主图重新提交，正在打开工作台…' : '已推送数字人，正在打开工作台…',
    );
    setBusy(false);
    if (r !== undefined) {
      if (w) w.location.href = r.workbench_url;
      else window.open(r.workbench_url, '_blank');
      reload();
    } else if (w) {
      w.close();
    }
  };
  const skipTalk = (s: Shot) => s.talk_task && act(() => api.skipTask(s.talk_task!.task_no, '人工跳过'), '已跳过说话视频（成片用静帧兜底）');
  const abandon = (s: Shot) => act(() => api.abandonShot(s.id, !s.abandoned), s.abandoned ? '已恢复制作' : '已放弃制作（不参与配音/说话视频/成片）');
  const openPrompt = (s: Shot) => setPromptId(s.id);
  const removeRef = async (s: Shot, assetId: number) => {
    const rest = s.refs_effective.filter((it) => it.asset_id !== assetId).map((it) => it.asset_id);
    const r = await run(
      () => api.saveShotRefs(s.id, { asset_ids: rest }),
      rest.length ? '参考图已删除' : '参考图已清空：该镜头改为文生图',
    );
    if (r) reload();
  };

  async function doCompose() {
    if (composeBusy) return;
    setComposeBusy(true);
    const r = await run(() => api.compose(story.id), '合成导出已排队（先补齐静默片，再打包）');
    setComposeBusy(false);
    if (r) reload();
  }

  function compose() {
    if (story.gate.blockers.length) { setComposeGate(story.gate.blockers); return; }
    doCompose();
  }

  const talkChip = (s: Shot) => {
    const t = s.talk_task;
    const st = t?.status;
    const clip = s.clip_asset;
    const clipUrl = clip ? srcOf(clip) : '';
    const openVideos = () => setTalkVid(s.id);
    // 有成片时状态 chip 也可点：统一打开历史视频浮层（播放当前采用 / 切换 / 删除）
    const doneBtn = clipUrl
      ? <button className="tag ok" title={`当前分镜采用的说话视频 v${clip!.version}（点击查看历史视频：播放 / 切换 / 删除）`} onClick={openVideos}>说话视频·成片 ▶</button>
      : null;
    const stateChip = (kind: string, label: string, title: string) => (
      clipUrl
        ? <button className={`tag ${kind}`} title={`${title}；当前采用 v${clip!.version}，点击查看历史视频`} onClick={openVideos}>{label}</button>
        : <Chip kind={kind} title={title}>{label}</Chip>
    );
    if (st === 'DONE') return doneBtn ?? <Chip kind="ok" title="数字人说话视频已回流成片">说话视频·成片</Chip>;
    if (st === 'RENDERING') return stateChip('run', '说话视频·进行中', '数字人正在制作');
    if (st === 'PENDING') return stateChip('warn', '说话视频·待确认', '已推送数字人，等待工作台确认裁剪');
    if (st === 'FAILED') return stateChip('err', '说话视频·失败', t?.error || '数字人侧失败');
    if (st === 'SKIPPED') return stateChip('warn', '说话视频·已跳过', '已人工跳过，成片用静帧兜底');
    if (clipUrl) return doneBtn!;
    return <Chip title="还没有合成说话视频">未合成</Chip>;
  };

  if (!shots.length) {
    return (
      <section className="card">
        <h2>分镜生成</h2>
        <p className="dim">还没有分镜。先回到「分镜确认」推进，或检查剧本拆分任务。</p>
      </section>
    );
  }

  return (
    <section className="shots-page">
      {composeGate && (
        <Confirm
          title="还有缺口，合成可能中止，仍要现在合成导出？"
          lines={composeGate}
          confirmText="仍要合成导出"
          onCancel={() => setComposeGate(null)}
          onOk={() => { setComposeGate(null); doCompose(); }}
        />
      )}
      <div className="sp-top card">
        <div className="sp-title">
          <h2>分镜生成</h2>
          <div className="stat-chips">
            <Chip title="镜头总数">镜头 {stat.shots}</Chip>
            <Chip title="有台词的镜头数">说话 {stat.speaking}</Chip>
            <Chip kind={stat.main === active.length ? 'ok' : 'warn'} title="已设主图的镜头 / 未放弃的镜头">主图 {stat.main}/{active.length}</Chip>
            <Chip kind={stat.dubbed === speaking.length ? 'ok' : 'warn'} title="已合成配音的说话镜头 / 说话镜头">配音 {stat.dubbed}/{speaking.length}</Chip>
            <Chip kind={stat.talkDone === speaking.length ? 'ok' : 'warn'} title="已回流说话视频的镜头 / 说话镜头">说话视频 {stat.talkDone}/{speaking.length}</Chip>
            <Chip kind={stat.abandoned ? 'err' : ''} title="已放弃制作的镜头数（不参与配音/说话视频/成片）">放弃 {stat.abandoned}</Chip>
          </div>
        </div>
        <button
          className="primary"
          disabled={composeBusy}
          title="先为未成片镜头补静默片（跳过视频/已放弃不参与），再打包导出全部素材"
          onClick={compose}
        >{composeBusy ? '⏳ 排队中…' : '合成导出'}</button>
      </div>

      <div className="sp-filter card">
        <div className="stat-chips">
          {FILTERS.map((f) => (
            <button key={f.key} className={`sm ${filter === f.key ? 'on' : ''}`} onClick={() => setFilter(f.key)} title={`筛选：${f.label}`}>
              {f.label}
              {f.key === 'all' && ` ${shots.length}`}
              {f.key === 'speak' && ` ${stat.speaking}`}
              {f.key === 'nomain' && ` ${active.filter((s) => !s.fusion_asset).length}`}
              {f.key === 'noprompt' && ` ${active.filter((s) => !(s.image_prompt.en || '').trim()).length}`}
              {f.key === 'abandoned' && ` ${stat.abandoned}`}
            </button>
          ))}
        </div>
        <input value={q} placeholder="搜索：镜头号 / 角色 / 台词 / 动作…" onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 180, maxWidth: 320 }} />
        <select
          value={talkFilter}
          onChange={(e) => setTalkFilter(e.target.value as TalkFilterKey)}
          title="按说话视频状态筛选镜头（与左侧筛选、搜索叠加生效）"
          style={{ width: 'auto', minWidth: 148 }}
        >
          {TALK_FILTERS.map((t) => (
            <option key={t.key} value={t.key}>
              {t.label}{t.key !== 'all' ? `（${shots.filter((s) => talkMatch(s, t.key)).length}）` : ''}
            </option>
          ))}
        </select>
        <span className="dim small">共 {rows.length} 行</span>
        {story.gate.blockers.length > 0 && (
          <span className="dim small" title={story.gate.blockers.join('\n')}>闸门提醒 {story.gate.blockers.length}</span>
        )}
      </div>

      <div className="shot-list">
        <div className="shot-head">
          <span>序号</span>
          <span>角色</span>
          <span>分镜内容</span>
          <span>说话</span>
          <span>参考图</span>
          <span>主图</span>
          <span>提示词</span>
          <span>操作</span>
        </div>
        {rows.map((s) => {
          const en = (s.image_prompt.en || '').trim();
          const genBlocked = s.abandoned ? '已放弃制作，不生成' : !en ? '先写英文提示词，再生成图' : '';
          const talkBlocked = s.abandoned ? '已放弃制作'
            : !s.fusion_asset ? '先设主图，才能合成说话视频' : '';
          const t = s.talk_task;
          const talkHasData = !!(t && ['PENDING', 'RENDERING', 'DONE'].includes(t.status));
          // 说话视频绑定的主图已被更换：给出「用新主图重生成」入口
          const talkStale = !!(t && s.fusion_asset && talkHasData
            && t.image.asset_id != null && t.image.asset_id !== s.fusion_asset.id);
          const genJob = data.jobs.find(
            (j) => j.kind === 'BOARD_ONE' && j.ref_id === String(s.id)
              && (j.status === 'QUEUED' || j.status === 'RUNNING'),
          );
          return (
            <div key={s.id} className={`shot-row ${s.abandoned ? 'off' : ''}`}>
              <span className="c-seq">
                <b>{s.sequence}</b>
                <em className="mono tiny">{s.shot_id}</em>
                {s.abandoned && <Chip kind="err" className="tiny">已放弃</Chip>}
              </span>

              <span className="c-roles">
                {(s.characters || []).map((c) => (
                  <span key={c} className="role" title={`角色：${charName[c] || c}`}>{charName[c] || c}</span>
                ))}
                {(s.characters || []).length === 0 && <span className="dim small">无</span>}
              </span>

              <span className="c-content">
                <Tip text={s.visual_description || s.action || s.shot_id} className="clip-2">{s.visual_description || s.action || '—'}</Tip>
                {s.scene_id && <em className="dim tiny" title={`场景：${s.scene_id}`}>🏛 {s.scene_id}</em>}
              </span>

              <span className="c-speak">
                {!s.needs_talking ? <Chip>无台词</Chip> : (
                  <>
                    <div className="row" style={{ gap: 4 }}>
                      <Chip kind="ok">说话</Chip>
                      {s.abandoned && <Chip kind="warn">已放弃</Chip>}
                    </div>
                    <Tip text={s.dialogue} className="clip">“{s.dialogue}”</Tip>
                    <div className="av-line">
                      {s.audio_url ? (
                        <>
                          <Chip kind="ok" title="已合成角色说话声音">配音·已合成{s.audio_duration_sec ? ` ${s.audio_duration_sec.toFixed(1)}s` : ''}</Chip>
                          <audio controls preload="none" src={s.audio_url} style={{ height: 26, maxWidth: 150 }} />
                          <button className="sm ghost" disabled={busy || s.abandoned} title={s.abandoned ? '已放弃制作' : '按台词重新合成配音（TTS）'} onClick={() => dub(s)}>重配</button>
                        </>
                      ) : (
                        <>
                          <Chip title="还没有合成配音">未配音</Chip>
                          <button className="sm" disabled={busy || s.abandoned} title={s.abandoned ? '已放弃制作' : '按台词合成角色说话声音（不依赖主图，可先配）'} onClick={() => dub(s)}>配音</button>
                        </>
                      )}
                    </div>
                    <div className="av-line">
                      {talkChip(s)}
                      <button
                        className="sm"
                        disabled={busy || !!talkBlocked}
                        title={talkBlocked
                          || (talkStale ? '打开数字人工作台：查看旧任务进度；要换新主图请点「用新主图重生成」'
                            : talkHasData ? '打开数字人工作台：查看进度 / 重新生成'
                                          : '按当前主图与配音推数字人合成说话视频（缺配音自动补），提交后直接打开工作台')}
                        onClick={() => talk(s)}
                      >合成说话视频{talkHasData ? ' ↗' : ''}</button>
                      {talkStale && (
                        <button
                          className="sm primary"
                          disabled={busy || s.abandoned}
                          title={`说话视频用的还是旧主图，与当前主图 v${s.fusion_asset!.version} 不一致；点击按新主图重新推数字人（旧成片保留在历史视频里，新成片完成后自动采用）`}
                          onClick={() => setRegenTalk(s)}
                        >🖼 用新主图重生成</button>
                      )}
                      {talkBlocked && <span className="tiny dim" title={talkBlocked}>{talkBlocked.split('，')[0]}</span>}
                    </div>
                  </>
                )}
              </span>

              <span className="c-refs">
                {s.refs_effective.slice(0, 3).map((it) => (
                  <span key={it.asset_id} className="refwrap">
                    <Thumb
                      url={srcOf(it)}
                      kind={it.kind}
                      alt={`${KIND_CN[it.kind]}：${it.label}`}
                      badge={it.kind === 'shot' ? (it.label.match(/#(\d+)/) || [])[0] : undefined}
                    />
                    <button
                      className="refx"
                      disabled={busy}
                      title="删除这张参考图（全部删除=文生图）"
                      onClick={() => removeRef(s, it.asset_id)}
                    >✕</button>
                  </span>
                ))}
                <span className="cnt" title={`参考图共 ${s.refs_effective.length} 张${s.refs_effective.length ? '' : '（无参考图=文生图）'}`}>共{s.refs_effective.length}</span>
                <button className="addref" title="添加参考图：角色图 / 场景图 / 其他分镜图（多选，顺序即提示词 image 1/2…）" onClick={() => setRefId(s.id)}>＋添加</button>
              </span>

              <span className="c-main">
                {s.fusion_asset ? (
                  <>
                    <span className="mainimgwrap" title={`主图 v${s.fusion_asset.version}（点击打开主图选择）`} onClick={() => setMainId(s.id)}>
                      {srcOf(s.fusion_asset) ? <img src={srcOf(s.fusion_asset)} alt="主图" loading="lazy" /> : '🖼'}
                    </span>
                    <DimLabel url={srcOf(s.fusion_asset)} />
                    {s.main_shared && (
                      <span className="shared" title={`该主图属于分镜 #${s.main_shared.from_sequence}，被本镜头共享使用`}>共享自 #{s.main_shared.from_sequence}</span>
                    )}
                  </>
                ) : (
                  <span className="no-main" title="还没有主图：从本镜头已生成的图或其他分镜主图里选"><span>未设主图</span></span>
                )}
                <button className="mv" title="每个镜头只有一张主图；可复用其他分镜的主图" onClick={() => setMainId(s.id)}>
                  {s.fusion_asset ? '更换主图' : '选主图'}
                </button>
              </span>

              <span className="c-prompt">
                <Chip
                  kind={en ? 'run' : ''}
                  title={en
                    ? `已写英文提示词（参考图 ${s.refs_effective.length} 张：${s.refs_effective.length ? '图生图' : '文生图'}）`
                    : '还没有英文提示词；生成图前必须先写'}
                >{s.refs_effective.length ? '图生图' : '文生图'}·{en ? '已写' : '未写'}</Chip>
                <span className="btns">
                  <button className="sm" title="编写提示词（一份；有参考图按图生图、无参考图按文生图）" onClick={() => openPrompt(s)}>提示词</button>
                </span>
              </span>

              <span className="c-ops">
                {genJob ? (
                  <span className="row" style={{ gap: 4 }}>
                    <button
                      className="sm"
                      disabled
                      title={genJob.status === 'QUEUED' ? '已排入图片组队列，等待前一个任务完成' : '正在生成，无法取消；跑完会刷新为最新主图'}
                    >{genJob.status === 'QUEUED' ? '已排队…' : '生成中…'}</button>
                    {genJob.status === 'QUEUED' && (
                      <button
                        className="sm ghost"
                        disabled={busy}
                        title="从队列撤销这次生成图（已生成的版本与主图不受影响）"
                        onClick={() => cancelGen(genJob.id)}
                      >取消</button>
                    )}
                  </span>
                ) : (
                  <button
                    className="sm primary"
                    disabled={busy || !!genBlocked}
                    title={genBlocked || `按提示词与参考图生成该镜头新图（尺寸 ${fmtSize(s.gen_size || defaultSize)}，可在「提示词」弹窗修改；生成后自动成为主图）`}
                    onClick={() => genImage(s)}
                  >⟳ 生成图</button>
                )}
                <span className="line2">
                  {s.needs_talking && t && !talkStale && (t.status === 'DONE' || t.status === 'FAILED' || t.status === 'SKIPPED') && (
                    <button
                      className="sm ghost"
                      disabled={busy || !!talkBlocked}
                      title={talkBlocked || (t.status === 'SKIPPED' ? '取消跳过并重新提交说话视频' : '按当前主图与配音重新提交说话视频（同任务号幂等，旧成片保留在历史里）')}
                      onClick={() => talk(s, true)}
                    >重试视频</button>
                  )}
                  {s.needs_talking && t && (t.status === 'PENDING' || t.status === 'RENDERING') && (
                    <button className="sm ghost" disabled={busy} title="该镜头不做说话视频，成片阶段用静帧兜底" onClick={() => skipTalk(s)}>跳过视频</button>
                  )}
                  <button
                    className={s.abandoned ? 'sm' : 'sm ghost'}
                    disabled={busy}
                    title={s.abandoned ? '恢复该镜头的正常制作流程' : '标记该镜头不做：不参与配音 / 说话视频 / 成片，可随时恢复'}
                    onClick={() => abandon(s)}
                  >{s.abandoned ? '恢复制作' : '放弃制作'}</button>
                </span>
              </span>
            </div>
          );
        })}
        {rows.length === 0 && <div className="dim" style={{ padding: 24, textAlign: 'center' }}>没有符合筛选条件的镜头</div>}
      </div>

      {mainShot && (
        <MainPicker
          shot={mainShot}
          onClose={() => setMainId(null)}
          onSaved={reload}
        />
      )}
      {promptShot && (
        <PromptDialog
          shot={promptShot}
          defaultSize={defaultSize}
          onClose={() => setPromptId(null)}
          onSaved={reload}
          onEditRefs={() => setRefId(promptShot.id)}
        />
      )}
      {/* 参考图弹窗放最后：从提示词弹窗内打开时要盖在它上面 */}
      {refShot && (
        <RefPicker
          shot={refShot}
          onClose={() => setRefId(null)}
          onSaved={reload}
        />
      )}
      {sizeGate.node}
      {talkShot && (
        <TalkVideosModal
          shot={talkShot}
          onClose={() => setTalkVid(null)}
          onSaved={reload}
        />
      )}
      {regenTalk && (
        <Confirm
          title="用当前主图重新生成说话视频？"
          lines={[
            `数字人将按主图 v${regenTalk.fusion_asset?.version ?? '?'} 重做该镜头的说话视频，需在工作台确认裁剪后生成`,
            '任务号不变（同任务号幂等）；当前成片保留在历史视频里，新成片完成后自动采用',
            ['PENDING', 'RENDERING'].includes(regenTalk.talk_task?.status || '')
              ? '数字人侧待确认 / 进行中的任务会被覆盖重启'
              : '数字人侧已完成的旧任务会重新回到「待确认」状态',
          ]}
          confirmText="重生成并打开工作台"
          onCancel={() => setRegenTalk(null)}
          onOk={() => { const s = regenTalk; setRegenTalk(null); talk(s, true); }}
        />
      )}
    </section>
  );
}
