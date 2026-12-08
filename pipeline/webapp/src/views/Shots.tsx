import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import {
  api, srcOf,
  type MainCandidates, type PromptMode, type RefCandidateCell, type RefCandidates, type Shot,
} from '../api';
import { Chip, Confirm, notify, useAutoReload, type ViewProps } from '../ui';

const KIND_CN: Record<string, string> = { character: '角色', scene: '场景', shot: '分镜' };
const KIND_EMOJI: Record<string, string> = { character: '🧑', scene: '🏛', shot: '🖼' };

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

/* ================= 参考图选择弹窗 ================= */
function RefPicker({ shot, onClose, onSaved }: { shot: Shot; onClose: () => void; onSaved: () => void }) {
  const [cand, setCand] = useState<RefCandidates | null>(null);
  const [tab, setTab] = useState<'all' | 'character' | 'scene' | 'shot'>('all');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    let alive = true;
    api.refCandidates(shot.id)
      .then((r) => { if (alive) { setCand(r); setSel(r.selected); } })
      .catch((e) => { if (alive) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, [shot.id]);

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

  async function save(reset = false) {
    setBusy(true);
    setErr('');
    try {
      await api.saveShotRefs(shot.id, reset ? { reset: true } : { asset_ids: sel });
      notify(reset ? '已恢复默认参考图（角色图 + 场景图）' : `参考图已保存（${sel.length} 张）`);
      onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Modal
      width={1000}
      title={`镜头 #${shot.sequence} 的参考图`}
      sub={<span>宫格多选，顺序即融合顺序 · 已选 {sel.length} 张</span>}
      onClose={onClose}
      footer={(
        <>
          <span className="dim small" title="参考图是生成主图与写融合提示词的依据；顺序会按图1/图2…传给模型">
            参考图按添加顺序排列；融合提示词会按该顺序描述每张图的作用。
          </span>
          <span style={{ flex: 1 }} />
          {cand?.customized && (
            <button className="ghost sm" disabled={busy} title="丢弃人工选择，回到默认的角色定妆图 + 场景空镜图" onClick={() => save(true)}>恢复默认</button>
          )}
          <button className="sm" onClick={onClose}>取消</button>
          <button className="primary sm" disabled={busy || !cand} title="把勾选的图按顺序保存为本镜头的参考图" onClick={() => save(false)}>确认添加</button>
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
              className={`ref-cell ${c.kind} ${on ? 'sel' : ''}`}
              title={`${KIND_CN[c.kind]}：${c.label}${c.kind === 'shot' ? `（分镜 #${c.sequence}${c.is_main ? ' · 主图' : ''}）` : ''}\n点击${on ? '取消勾选' : '勾选'}`}
              onClick={() => toggle(c.asset_id)}
            >
              <div className="graphic">
                {srcOf(c) ? <img src={srcOf(c)} alt={c.label} loading="lazy" /> : <span>{KIND_EMOJI[c.kind]}</span>}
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
  );
}

/* ================= 主图选择弹窗（唯一主图，可共享） ================= */
function MainPicker({ shot, onClose, onSaved }: { shot: Shot; onClose: () => void; onSaved: () => void }) {
  const [cand, setCand] = useState<MainCandidates | null>(null);
  const [picked, setPicked] = useState<number | null>(shot.fusion_asset?.id ?? null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    let alive = true;
    api.mainCandidates(shot.id)
      .then((r) => { if (alive) setCand(r); })
      .catch((e) => { if (alive) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, [shot.id]);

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

  const cell = (
    item: { asset_id: number; version: number; caption: string; is_current: boolean; url?: string | null; media_url?: string | null; shared?: boolean; sequence?: number },
    extra?: ReactNode,
  ) => {
    const on = picked === item.asset_id;
    return (
      <div
        key={item.asset_id}
        className={`main-cell ${on ? 'sel' : ''}`}
        title={`${item.caption || `v${item.version}`}\n点击${on ? '保持' : '选为'}该镜头主图`}
        onClick={() => setPicked(item.asset_id)}
      >
        <div className="graphic">
          {srcOf(item) ? <img src={srcOf(item)} alt={`v${item.version}`} loading="lazy" /> : <span>🖼</span>}
          <span className="vtag">{extra || `v${item.version}`}</span>
          {item.shared && <span className="sharetag" title="该图同时被多个镜头用作主图">已共享</span>}
          {item.is_current && <span className="curtag">当前</span>}
        </div>
        <div className="cap">{item.caption || `v${item.version}`}</div>
      </div>
    );
  };

  return (
    <Modal
      width={980}
      title={`镜头 #${shot.sequence} 的主图`}
      sub={<span>主图唯一；可以复用其他分镜已生成的主图（共享）</span>}
      onClose={onClose}
      footer={(
        <>
          <span className="dim small" title="主图决定说话视频与成片的画面；参考图只用于生成新图">
            主图 = 该镜头最终画面（说话视频、成片用）；切换只动指针，不删任何版本。
          </span>
          <span style={{ flex: 1 }} />
          <button className="sm" onClick={onClose}>取消</button>
          <button className="primary sm" disabled={busy || !picked} title={picked ? '把选中图设为该镜头主图' : '先点选一张图'} onClick={save}>设为主图</button>
        </>
      )}
    >
      {err && <div className="err-text small">{err}</div>}
      <div className="main-sec">
        <div className="sec-t"><b>本镜头已生成的图</b><span className="dim small">按版本倒序，点选一张</span></div>
        {cand && cand.own.length === 0 && (
          <div className="dim small" style={{ padding: 8 }}>
            本镜头还没有生成过图：先写提示词点「生成图」，或直接用下方其他分镜的主图。
          </div>
        )}
        <div className="main-grid">{cand?.own.map((it) => cell(it))}</div>
      </div>
      <div className="main-sec">
        <div className="sec-t"><b>复用其他分镜的主图</b><span className="dim small">已共享 = 正被多个镜头使用</span></div>
        {cand && cand.others.length === 0 && <div className="dim small" style={{ padding: 8 }}>其他分镜还没有主图</div>}
        <div className="main-grid">
          {cand?.others.map((it) => cell({ ...it, caption: it.caption || `分镜 #${it.sequence}`, shared: it.shared }, `#${it.sequence}`))}
        </div>
      </div>
    </Modal>
  );
}

/* ================= 提示词弹窗（单图 / 多图融合） ================= */
function PromptDialog({
  shot, initialMode, onClose, onSaved, onEditRefs,
}: { shot: Shot; initialMode: PromptMode; onClose: () => void; onSaved: () => void; onEditRefs: () => void }) {
  const p = shot.image_prompt || {};
  const [mode, setMode] = useState<PromptMode>(initialMode);
  const [meta, setMeta] = useState(p.meta || '');
  const [zh, setZh] = useState(p.zh || '');
  const [en, setEn] = useState(p.en || '');
  const [busy, setBusy] = useState(false);
  const [aiBusy, setAiBusy] = useState<'' | 'write' | 'fusion'>('');
  const [err, setErr] = useState('');

  const refs = shot.refs_effective || [];

  async function ai(kind: 'write' | 'fusion') {
    setAiBusy(kind);
    setErr('');
    try {
      const d = await api.promptDraft(shot.id, { mode: kind === 'fusion' ? 'fusion' : mode, meta, zh: kind === 'fusion' ? zh : undefined });
      if (d.meta) setMeta((cur) => (cur.trim() ? cur : d.meta || ''));
      if (d.zh) setZh(d.zh);
      if (d.en) setEn(d.en);
      if (kind === 'fusion') setMode('fusion');
      notify('草稿已填入输入框（未保存、不会自动生成图）');
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
    setAiBusy('');
  }

  async function save(next: 'save' | 'translate' | 'gen') {
    if (next === 'translate' && !zh.trim()) { setErr('中文提示词为空，无法翻译'); return; }
    if (next === 'gen' && !en.trim()) { setErr('英文提示词为空：先「保存并翻译」或手写英文'); return; }
    setBusy(true);
    setErr('');
    try {
      if (next === 'translate') {
        const r = await api.translatePrompt('shot', shot.id, { meta, zh, mode });
        if (r.en) setEn(r.en);
        notify('已翻译并保存（英文提示词已回填）');
        onSaved();
        setBusy(false);
      } else {
        await api.savePrompt('shot', shot.id, { meta, zh, en, mode });
        if (next === 'gen') {
          await api.regenShot(shot.id);
          notify('提示词已保存，生成图已排队');
        } else {
          notify('提示词已保存');
        }
        onSaved();
        onClose();
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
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
          <button className="sm" disabled={busy} title="只保存三层提示词与当前 tab 模式" onClick={() => save('save')}>💾 保存提示词</button>
          <button className="sm" disabled={busy || !zh.trim()} title={zh.trim() ? '把中文翻译成英文并保存中英两层' : '中文提示词为空，无法翻译'} onClick={() => save('translate')}>🌐 保存并翻译</button>
          <button className="primary sm" disabled={busy || !en.trim()} title={en.trim() ? '保存提示词并排队生成一版新图' : '英文提示词为空：先翻译或手写'} onClick={() => save('gen')}>🖼 保存并生成图</button>
        </>
      )}
    >
      <div className="vm-tabs">
        <button className={`sm ${mode === 'single' ? 'on' : ''}`} title="基于一张参考图（通常为角色定妆图）写提示词" onClick={() => setMode('single')}>单图提示词</button>
        <button className={`sm ${mode === 'fusion' ? 'on' : ''}`} title="按参考图顺序融合多张图（角色 + 场景 + 其他分镜）" onClick={() => setMode('fusion')}>多图融合提示词</button>
        <span style={{ flex: 1 }} />
        <button className="ghost sm" title="打开参考图弹窗，选择本镜头用作生成依据的图" onClick={onEditRefs}>编辑参考图…</button>
      </div>
      {mode === 'fusion' && (
        <div className="refseq" title="融合顺序 = 参考图顺序；提示词里按图1/图2…描述每张图的作用">
          <span className="dim small">参考图顺序</span>
          {refs.map((it, i) => (
            <span key={it.asset_id} className="refseq-item" title={`${KIND_CN[it.kind]}：${it.label}`}>
              <Thumb url={srcOf(it)} kind={it.kind} alt={it.label} badge={String(i + 1)} />
              <em>{it.label}</em>
            </span>
          ))}
          {refs.length === 0 && <span className="dim small">还没有参考图，先「编辑参考图…」</span>}
        </div>
      )}
      <div className="ai-row">
        <button className="sm" disabled={!!aiBusy || busy} title="让 AI 按角色/场景/参考图写一版草稿，只填输入框，不保存不生成图" onClick={() => ai('write')}>
          {aiBusy === 'write' ? '⏳ 正在写…' : '🪄 AI 写提示词'}
        </button>
        <button className="sm" disabled={!!aiBusy || busy} title="让 AI 按参考图顺序融合重写一版草稿（只填输入框，不保存不生成图）" onClick={() => ai('fusion')}>
          {aiBusy === 'fusion' ? '⏳ 正在融合…' : '🧩 AI 融合重写'}
        </button>
        <span className="dim small">AI 辅助只填输入框，需人工确认后保存</span>
      </div>
      {err && <div className="err-text small">{err}</div>}
      {field('元提示词', '写提示词的补充要求（AI 生成时参考，不直接喂图）', meta, setMeta, 2, '例如：背景更简洁 / 人物再靠近镜头一点', 54)}
      {field('中文提示词', '人工审阅版；「保存并翻译」会把它翻成英文', zh, setZh, 3, '中文画面描述', 76)}
      {field('英文提示词（实际生图）', '真正喂给 flux 的英文提示词', en, setEn, 4, 'English prompt used by flux', 96)}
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

export default function Shots({ data, run, reload }: ViewProps) {
  const story = data.story;
  const shots = data.shots;
  const [filter, setFilter] = useState<FilterKey>('all');
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [refId, setRefId] = useState<number | null>(null);
  const [mainId, setMainId] = useState<number | null>(null);
  const [promptId, setPromptId] = useState<number | null>(null);
  const [promptMode, setPromptMode] = useState<PromptMode>('single');
  const [composeBusy, setComposeBusy] = useState(false);
  const [composeGate, setComposeGate] = useState<string[] | null>(null);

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

  async function act(fn: () => Promise<unknown>, ok: string) {
    if (busy) return;
    setBusy(true);
    const r = await run(fn, ok);
    setBusy(false);
    if (r !== undefined) reload();
  }

  const genImage = (s: Shot) => act(() => api.regenShot(s.id), '生成图已排队（worker 串行执行）');
  const dub = (s: Shot) => act(() => api.regenAudio(s.id), '配音合成已排队');
  const talk = async (s: Shot) => {
    if (busy) return;
    const t0 = s.talk_task;
    // 已有任务数据（待确认/进行中/已出片）：直接跳到工作台，不重复提交
    if (t0 && ['PENDING', 'RENDERING', 'DONE'].includes(t0.status)) {
      window.open(t0.workbench_url, '_blank');
      return;
    }
    // 无数据：先补充（缺配音后端自动补），完成就跳工作台 —— 一步到位，不用再点第二次
    const w = window.open('', '_blank');           // 点击当下先占窗口，异步完成后导航，避免被拦截
    setBusy(true);
    const r = await run(() => api.submitShotTalk(s.id), '已推送数字人，正在打开工作台…');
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
  const openPrompt = (s: Shot, mode: PromptMode) => { setPromptId(s.id); setPromptMode(mode); };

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
    if (st === 'DONE') return <Chip kind="ok" title="数字人说话视频已回流成片">说话视频·成片</Chip>;
    if (st === 'RENDERING') return <Chip kind="run" title="数字人正在制作">说话视频·进行中</Chip>;
    if (st === 'PENDING') return <Chip kind="warn" title="已推送数字人，等待工作台确认裁剪">说话视频·待确认</Chip>;
    if (st === 'FAILED') return <Chip kind="err" title={t?.error || '数字人侧失败'}>说话视频·失败</Chip>;
    if (st === 'SKIPPED') return <Chip kind="warn" title="已人工跳过，成片用静帧兜底">说话视频·已跳过</Chip>;
    if (s.clip_asset) return <Chip kind="ok" title="已有成片">说话视频·成片</Chip>;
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
                          || (talkHasData ? '打开数字人工作台：查看进度 / 重新生成'
                                          : '按当前主图与配音推数字人合成说话视频（缺配音自动补），提交后直接打开工作台')}
                        onClick={() => talk(s)}
                      >合成说话视频{talkHasData ? ' ↗' : ''}</button>
                      {talkBlocked && <span className="tiny dim" title={talkBlocked}>{talkBlocked.split('，')[0]}</span>}
                    </div>
                  </>
                )}
              </span>

              <span className="c-refs">
                {s.refs_effective.slice(0, 3).map((it) => (
                  <Thumb
                    key={it.asset_id}
                    url={srcOf(it)}
                    kind={it.kind}
                    alt={`${KIND_CN[it.kind]}：${it.label}`}
                    badge={it.kind === 'shot' ? (it.label.match(/#(\d+)/) || [])[0] : undefined}
                  />
                ))}
                <span className="cnt" title={`参考图共 ${s.refs_effective.length} 张`}>共{s.refs_effective.length}</span>
                <button className="addref" title="添加参考图：角色图 / 场景图 / 其他分镜图（多选，顺序即融合顺序）" onClick={() => setRefId(s.id)}>＋添加</button>
              </span>

              <span className="c-main">
                {s.fusion_asset ? (
                  <>
                    <span className="mainimgwrap" title={`主图 v${s.fusion_asset.version}（点击打开主图选择）`} onClick={() => setMainId(s.id)}>
                      {srcOf(s.fusion_asset) ? <img src={srcOf(s.fusion_asset)} alt="主图" loading="lazy" /> : '🖼'}
                    </span>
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
                  title={en ? `已写${s.prompt_mode === 'fusion' ? '多图融合' : '单图'}英文提示词` : '还没有英文提示词；生成图前必须先写'}
                >{(s.prompt_mode === 'fusion' ? '融合' : '单图')}·{en ? '已写' : '未写'}</Chip>
                <span className="btns">
                  <button className="sm" title="编写单图提示词（基于一张参考图）" onClick={() => openPrompt(s, 'single')}>单图</button>
                  <button className="sm" title="编写多图融合提示词（按参考图顺序融合）" onClick={() => openPrompt(s, 'fusion')}>融合</button>
                </span>
              </span>

              <span className="c-ops">
                <button
                  className="sm primary"
                  disabled={busy || !!genBlocked}
                  title={genBlocked || '按提示词与参考图生成该镜头新图（人工触发，生成后自动成为主图）'}
                  onClick={() => genImage(s)}
                >⟳ 生成图</button>
                <span className="line2">
                  {s.needs_talking && t && (t.status === 'DONE' || t.status === 'FAILED' || t.status === 'SKIPPED') && (
                    <button
                      className="sm ghost"
                      disabled={busy || !!talkBlocked}
                      title={talkBlocked || (t.status === 'SKIPPED' ? '取消跳过并重新提交说话视频' : '按当前主图与配音重新提交说话视频（同任务号幂等）')}
                      onClick={() => talk(s)}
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
          initialMode={promptMode}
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
    </section>
  );
}
