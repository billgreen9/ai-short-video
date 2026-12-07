import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as RPointerEvent } from 'react';
import { api, srcOf, type Box, type Shot, type TalkTask } from '../api';
import { Chip, Media, Prompt, Regen, ReviewBar, Versions, cn, notify, statusKind } from '../ui';
import type { RunFn, ViewProps } from '../ui';

const EMPTY: Box = { x: 0, y: 0, w: 0, h: 0 };
const key = (b?: Partial<Box> | null): Box => ({ x: b?.x ?? 0, y: b?.y ?? 0, w: b?.w ?? 0, h: b?.h ?? 0 });
const has = (b: Box) => b.w > 4 && b.h > 4;

type Kind = 'bust' | 'head' | 'mouth';
const KIND_CN: Record<Kind, string> = { bust: '胸像区', head: '头部区', mouth: '嘴部区' };

/** 单张图上的框选：空白拖拽=新框，框内拖拽=移动，数字框精确微调（坐标都是这张图的像素） */
function Roi({ src, alt, box, kind, onBox }: { src: string; alt: string; box: Box; kind: Kind; onBox: (b: Box) => void }) {
  const imgRef = useRef<HTMLImageElement>(null);
  const drag = useRef<{ mode: 'draw' | 'move'; start: { x: number; y: number }; base: Box; cur: Box } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [nat, setNat] = useState({ w: 0, h: 0 });
  const [draft, setDraft] = useState<Box | null>(null);

  const measure = () => {
    const im = imgRef.current;
    if (im && im.naturalWidth) setNat({ w: im.naturalWidth, h: im.naturalHeight });
  };
  useEffect(() => {
    measure();
    const im = imgRef.current;
    // 缓存图可能在 React 挂上 onLoad 之前就 complete 了，补一个 load 监听
    if (im && !im.naturalWidth) {
      im.addEventListener('load', measure);
      return () => im.removeEventListener('load', measure);
    }
  }, [src]);

  /** 每次直接读 img 元素，避免 state 滞后导致拖框没反应 */
  const dims = () => {
    const im = imgRef.current;
    return { w: im?.naturalWidth || nat.w, h: im?.naturalHeight || nat.h };
  };

  const style = (b: Box): CSSProperties => (nat.w && nat.h
    ? {
      left: `${(b.x / nat.w) * 100}%`, top: `${(b.y / nat.h) * 100}%`,
      width: `${(b.w / nat.w) * 100}%`, height: `${(b.h / nat.h) * 100}%`,
    }
    : { display: 'none' });

  const toImg = (pt: { clientX: number; clientY: number }) => {
    const im = imgRef.current!;
    const { w, h } = dims();
    const r = im.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(w, ((pt.clientX - r.left) / (r.width || 1)) * w)),
      y: Math.max(0, Math.min(h, ((pt.clientY - r.top) / (r.height || 1)) * h)),
    };
  };

  function down(e: RPointerEvent) {
    if (!dims().w) return;
    const p = toImg(e);
    const inside = has(box) && p.x >= box.x && p.x <= box.x + box.w && p.y >= box.y && p.y <= box.y + box.h;
    const base = inside ? box : { x: p.x, y: p.y, w: 0, h: 0 };
    drag.current = { mode: inside ? 'move' : 'draw', start: p, base, cur: base };
    setDraft(base);
    setDragging(true);
  }

  // 拖出图外也要继续跟手，所以监听 window 而不是元素本身
  useEffect(() => {
    if (!dragging) return;
    const mv = (pt: { clientX: number; clientY: number }) => {
      const d = drag.current;
      if (!d) return;
      const p = toImg(pt);
      const { w, h } = dims();
      const next = d.mode === 'move'
        ? {
          x: Math.max(0, Math.min(w - d.base.w, d.base.x + p.x - d.start.x)),
          y: Math.max(0, Math.min(h - d.base.h, d.base.y + p.y - d.start.y)),
          w: d.base.w, h: d.base.h,
        }
        : { x: Math.min(d.start.x, p.x), y: Math.min(d.start.y, p.y), w: Math.abs(p.x - d.start.x), h: Math.abs(p.y - d.start.y) };
      d.cur = next;
      setDraft(next);
    };
    const onMove = (e: PointerEvent) => mv(e);
    const end = () => {
      const d = drag.current;
      if (d?.mode === 'draw' && d.cur.w > 6 && d.cur.h > 6) onBox(d.cur);
      if (d?.mode === 'move') onBox(d.cur);
      drag.current = null;
      setDraft(null);
      setDragging(false);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
    };
  }, [dragging, onBox]);

  const shown = draft && draft.w > 2 ? draft : box;
  return (
    <div>
      <div className="roi">
        <img ref={imgRef} src={src} alt={alt} onLoad={measure} />
        <div className={`lay ${nat.w ? '' : 'idle'}`} onPointerDown={down} />
        {has(shown) && <div className={`box ${kind} active`} style={style(shown)}><span className="cap">{KIND_CN[kind]} {Math.round(shown.w)}×{Math.round(shown.h)}</span></div>}
        {!has(box) && <div className="hintbar">按住拖出一个{KIND_CN[kind]}；已有框在框内拖动可移动</div>}
      </div>
      <div className="row small" style={{ gap: 5, marginTop: 7 }}>
        <span className="dim">{KIND_CN[kind]}</span>
        {(['x', 'y', 'w', 'h'] as const).map((f) => (
          <input
            key={f}
            className="mono"
            style={{ width: 58 }}
            type="number"
            value={Math.round(box[f])}
            title={`${f}：本图像素坐标（原图 ${nat.w || '?'}×${nat.h || '?'}）`}
            onChange={(e) => onBox({ ...box, [f]: Number(e.target.value) || 0 })}
          />
        ))}
        <button className="ghost sm" title="清空这个框，重新拖一个" onClick={() => onBox(EMPTY)}>清空</button>
        <span className="dim mono">{nat.w ? `${nat.w}×${nat.h}` : '读取尺寸…'}</span>
      </div>
    </div>
  );
}

function ShotCard({ shot, run, reload }: { shot: Shot; run: RunFn; reload: () => void }) {
  const fusion = shot.current_asset;
  const fusionUrl = srcOf(fusion);
  const bustSrc = srcOf(shot.bust_asset);
  const [kind, setKind] = useState<Kind>('bust');
  const [boxes, setBoxes] = useState({ bust: key(shot.bust_box), head: key(shot.head_box), mouth: key(shot.mouth_box) });
  const [task, setTask] = useState<TalkTask | null>(shot.talk_task);
  const [busy, setBusy] = useState('');

  useEffect(() => {
    setBoxes({ bust: key(shot.bust_box), head: key(shot.head_box), mouth: key(shot.mouth_box) });
    setTask(shot.talk_task);
  }, [shot.id, shot.bust_box, shot.head_box, shot.mouth_box, shot.talk_task]);

  const setBox = (k: Kind, b: Box) => setBoxes((c) => ({ ...c, [k]: b }));

  async function save(silent = false) {
    setBusy('save');
    const ok = await run(() => api.setBoxes(shot.id, { bust_box: boxes.bust, head_box: boxes.head, mouth_box: boxes.mouth }), silent ? undefined : `${shot.shot_id} 框选已保存`);
    setBusy('');
    return ok !== undefined;
  }

  async function buildBust() {
    if (!has(boxes.bust)) { notify('先在融合图上拖一个胸像框', 'err'); return; }
    if (!(await save(true))) return;
    setBusy('bust');
    if (await run(() => api.buildBust(shot.id, boxes.bust), `${shot.shot_id} 胸像已裁出`)) {
      reload();
      setKind('head');
    }
    setBusy('');
  }

  async function openTask() {
    if (!has(boxes.bust)) { notify('胸像框还没框，任务包需要胸像和配音', 'err'); return; }
    if (!(await save(true))) return;
    setBusy('task');
    const t = await run(() => api.openTalkTask(shot.id), `${shot.shot_id} 任务包已就绪`);
    setBusy('');
    if (t) {
      setTask(t);
      reload();
      notify(`数字人页：${t.workbench_url}`);
    }
  }

  const taskOpen = !task || task.status === 'FAILED';
  return (
    <div className="card">
      <div className="head">
        <b>{shot.sequence}. {shot.shot_id}</b>
        <Chip title="镜头类型">{shot.shot_type}</Chip>
        <Chip className="mono" title="所属场景">{shot.scene_id || '无场景'}</Chip>
        {shot.needs_talking ? <Chip kind="warn" title="有台词，需要口型视频">口播</Chip> : <Chip>静帧</Chip>}
        {fusion && <Chip kind={statusKind(fusion.review_status)} title="融合图人工确认">{cn(fusion.review_status)}</Chip>}
        {task && <Chip kind={statusKind(task.status)} title={`task_no=${task.task_no}`}>任务包 {cn(task.status)}</Chip>}
        {shot.talk_asset && <Chip kind="ok" title="数字人已回写口型视频">有口型视频</Chip>}
        {shot.clip_asset && <Chip kind="ok" title="回贴合成已完成">已出片</Chip>}
        <span className="dim mono">{shot.duration_sec ? `${shot.duration_sec}s` : ''}</span>
      </div>
      <div className="kv">
        <b>台词</b><span>{shot.dialogue || '（无台词）'}</span>
        <b>动作</b><span>{[shot.action, shot.expression, shot.emotion].filter(Boolean).join(' · ') || '—'}</span>
        <b>画面</b><span>{shot.visual_description || '—'}</span>
      </div>

      <div className="grid cols-2" style={{ alignItems: 'start' }}>
        <div>
          <div className="small muted" style={{ marginBottom: 5 }}>① 融合图（单帧只放一个角色）</div>
          {shot.needs_talking && (
            <div className="hint" style={{ marginBottom: 6 }}>
              口播镜头过一眼：<b>嘴必须是闭合的</b>（张着嘴会和口型模型的闭嘴基准帧打架，表情靠眉眼），
              脸居中且头肩完整，方便 ② 直接裁胸像。嘴已张开就退回重出，别硬裁。
            </div>
          )}
          {fusionUrl ? <img src={fusionUrl} alt={`${shot.shot_id} 融合图`} style={{ maxHeight: 340, maxWidth: '100%', borderRadius: 8, background: '#05090f', display: 'block' }} />
            : <div className="dim" style={{ padding: 22, textAlign: 'center', background: '#0a121f', borderRadius: 9 }}>还没有融合图，等 COMPOSITION 任务跑完</div>}
          {shot.versions.length > 1 && (
            <Versions items={shot.versions} currentId={fusion?.id} onUse={async (a) => { if (await run(() => api.useAsset(a.id), `已切到 v${a.version}`)) reload(); }} />
          )}
          {fusion && <Prompt label={`融合图 v${fusion.version} 提示词`} text={fusion.prompt || ''} />}
          {fusion && (
            <>
              <ReviewBar asset={fusion} busy={false} onReview={async (p, n) => { if (await run(() => api.reviewAsset(fusion.id, p, n), p ? '融合图已确认' : '已退回')) reload(); }} />
              <Regen placeholder="重出要求，例如：手别穿模 / 胸像再完整些" busy={busy !== ''} onGo={async (note) => {
                setBusy('r');
                if (await run(() => api.regenShot(shot.id, note || undefined), `${shot.shot_id} 重出融合图已排队`)) reload();
                setBusy('');
              }} />
            </>
          )}
        </div>

        <div>
          <div className="small muted" style={{ marginBottom: 5 }}>② 口型区（胸像框在融合图上，头/嘴框在胸像上）</div>
          <div className="row" style={{ gap: 6, marginBottom: 8 }}>
            {(['bust', 'head', 'mouth'] as const).map((k) => (
              <button
                key={k}
                className={kind === k ? 'primary sm' : 'ghost sm'}
                disabled={k !== 'bust' && !bustSrc}
                title={k !== 'bust' && !bustSrc ? '先「裁胸像」才能框头部/嘴部' : `编辑${KIND_CN[k]}`}
                onClick={() => setKind(k)}
              >{KIND_CN[k]}</button>
            ))}
            <span style={{ flex: 1 }} />
            <button className="ghost sm" disabled={busy !== '' || !fusionUrl} title="保存三组坐标（胸像框属融合图像素，头/嘴框属胸像像素）" onClick={() => save()}>💾 保存</button>
            <button className="sm" disabled={busy !== '' || !fusionUrl} title="按胸像框裁一张胸像，作为数字人口型素材的底图" onClick={buildBust}>✂ 裁胸像</button>
          </div>
          {kind === 'bust' ? (
            fusionUrl
              ? <Roi src={fusionUrl} alt="胸像框选" box={boxes.bust} kind="bust" onBox={(b) => setBox('bust', b)} />
              : <div className="dim">无融合图，无法框胸像</div>
          ) : bustSrc ? (
            <Roi src={bustSrc} alt={`${KIND_CN[kind]}框选`} box={boxes[kind]} kind={kind} onBox={(b) => setBox(kind, b)} />
          ) : (
            <div className="dim">先裁出胸像，再在胸像图上框头部 / 嘴部</div>
          )}
          {bustSrc && (
            <div className="hint">
              胸像尺寸 <span className="mono">{String(shot.bust_asset?.model_params?.size || '—')}</span> · 头 {Math.round(boxes.head.w)}×{Math.round(boxes.head.h)} · 嘴 {Math.round(boxes.mouth.w)}×{Math.round(boxes.mouth.h)}
              {shot.head_box?.w ? '' : '（头部区留空也可，数字人页会自动按嘴框外扩）'}
            </div>
          )}
        </div>
      </div>

      <div className="row" style={{ borderTop: '1px solid var(--line)', paddingTop: 9 }}>
        <button
          className="primary sm"
          disabled={!taskOpen || busy !== ''}
          title={taskOpen ? '生成任务包（含胸像、配音、框选、一次性回调 token）并给出数字人页链接' : '已有任务包在进行中；重做请先跳过或等回写'}
          onClick={openTask}
        >🎬 开任务包 → 数字人页</button>
        {task?.workbench_url && <a href={task.workbench_url} target="_blank" rel="noreferrer" title="数字人独立页：上传 5 口型图 → 生成 → 自动回写">↗ {task.task_no}</a>}
        {task && !['DONE', 'SKIPPED'].includes(task.status) && (
          <button className="ghost sm" title="本镜头不做口型动画，pipeline 用胸像静帧出片" onClick={async () => {
            if (await run(() => api.skipTask(task.task_no, '人工判定不适合做口型，改用静帧'), `${shot.shot_id} 已跳过口型`)) reload();
          }}>⏭ 跳过口型</button>
        )}
        {task && (
          <span className="hint mono" title="数字人页生成完会 POST 回这里">
            回调 {task.callback_url?.replace(/^https?:\/\//, '') || '—'} · token {task.token ? `${task.token.slice(0, 6)}…` : '未签发'}
          </span>
        )}
        <span style={{ flex: 1 }} />
        {shot.talk_asset && <div style={{ width: 150 }}><Media asset={shot.talk_asset} alt="口型视频" /></div>}
        {shot.clip_asset && <div style={{ width: 150 }}><Media asset={shot.clip_asset} alt="回贴成片" /></div>}
      </div>
      {task?.error && <Prompt label="任务包错误" text={task.error} />}
      {shot.audio_url && (
        <div className="row small" style={{ gap: 8 }}>
          <span className="dim">配音 {shot.audio_duration_sec ? `${shot.audio_duration_sec}s` : ''}</span>
          <audio src={shot.audio_url} controls style={{ height: 26, flex: 1 }} />
          <button className="ghost sm" disabled={busy !== ''} title="台词改过或音色不对时重配（插队）" onClick={async () => {
            setBusy('a');
            if (await run(() => api.regenAudio(shot.id), `${shot.shot_id} 重配已排队`)) reload();
            setBusy('');
          }}>🔊 重配</button>
        </div>
      )}
    </div>
  );
}

export default function Compose({ data, skeleton, run, reload }: ViewProps) {
  const [onlyTalk, setOnlyTalk] = useState(false);
  const talkCount = data.shots.filter((s) => s.needs_talking).length;
  const shots = data.shots.filter((s) => !onlyTalk || s.needs_talking);
  const composing = data.jobs.some((j) => j.kind === 'COMPOSITION' && (j.status === 'RUNNING' || j.status === 'QUEUED'));
  const audioing = data.jobs.some((j) => j.kind === 'AUDIO' && (j.status === 'RUNNING' || j.status === 'QUEUED'));
  const busting = data.jobs.some((j) => j.kind === 'BUST' && (j.status === 'RUNNING' || j.status === 'QUEUED'));

  return (
    <>
      <div className="panel">
        <h2>
          融合图与口型区
          {composing && <Chip kind="run">融合图排队/执行中</Chip>}
          {audioing && <Chip kind="run">配音排队/执行中</Chip>}
          {busting && <Chip kind="run">胸像裁切中</Chip>}
          <span style={{ flex: 1 }} />
          <label className="row small" style={{ gap: 6 }} title={`空镜（无台词镜头）也要逐张确认才能推进：本故事 ${data.shots.length} 个镜头里 ${talkCount} 个有台词`}>
            <input type="checkbox" style={{ width: 16 }} checked={onlyTalk} onChange={(e) => setOnlyTalk(e.target.checked)} />
            只看有台词的镜头（{talkCount}/{data.shots.length}）
          </label>
        </h2>
        <div className="hint">
          每一步都停在这里人工过一遍：确认融合图 → 框胸像 → 裁胸像 → 在胸像上框头部/嘴部 → 开任务包 → 到数字人独立页用胸像生成（或自己上传）5 口型图并生成 → 自动回写。
          无台词的空镜只要确认融合图就行（不用框胸像、不用开任务包），但它同样卡在推进条件里。
          目标成片 {data.story.video_target}，胸像 {skeleton.sizes.bust || '—'}，口型视频 {skeleton.sizes.talking || '—'}。
          胸像框坐标属于融合图，头/嘴框坐标属于胸像图，回贴时 pipeline 只做一次缩放裁切。
        </div>
      </div>
      <div className="cards" style={{ gridTemplateColumns: '1fr' }}>
        {shots.length === 0 && <div className="dim">{data.shots.length ? '没有带台词的镜头，取消勾选可看全部' : '还没有镜头，回 ② 完成拆分镜'}</div>}
        {shots.map((s) => <ShotCard key={s.id} shot={s} run={run} reload={reload} />)}
      </div>
    </>
  );
}
