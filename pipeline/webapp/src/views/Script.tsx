import { useEffect, useMemo, useState } from 'react';
import { api, type Character, type Scene, type Shot } from '../api';
import { Chip, Confirm, Field, Prompt, cn, notify, statusKind } from '../ui';
import type { ViewProps } from '../ui';

/* 表格里用的无标签版行内编辑 */
function Cell({ value, onSave, wide, mono }: { value: string; onSave: (v: string) => void; wide?: boolean; mono?: boolean }) {
  const [draft, setDraft] = useState(value);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { setDraft(value); setDirty(false); }, [value]);
  return (
    <input
      className={mono ? 'mono' : undefined}
      style={wide ? { minWidth: 150 } : { minWidth: 62 }}
      value={draft}
      spellCheck={false}
      title={dirty ? '按回车保存' : value}
      onChange={(e) => { setDraft(e.target.value); setDirty(true); }}
      onBlur={() => { if (dirty) { onSave(draft); setDirty(false); } }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
        if (e.key === 'Escape') { setDraft(value); setDirty(false); }
      }}
    />
  );
}

/* ---------- 剧本正文友好渲染：场景标题 / 角色台词 / 动作提示分块 ---------- */

const CHAR_PALETTE = ['#5ad0a0', '#6cb6ff', '#f2b25c', '#e07a9a', '#b18cf0', '#57c7d4'];
function charColor(name: string): string {
  let h = 0;
  for (const ch of name) h = (h * 31 + (ch.codePointAt(0) || 0)) % 9973;
  return CHAR_PALETTE[h % CHAR_PALETTE.length];
}

type Block =
  | { kind: 'scene'; title: string; rest: string }
  | { kind: 'cue'; text: string }
  | { kind: 'say'; who: string; tone: string; text: string }
  | { kind: 'note'; text: string };

type Say = Extract<Block, { kind: 'say' }>;

const SAY_RE = /^([^：:（(]{1,16}?)(?:[（(]([^）)]*)[）)])?\s*[：:]\s*(.+)$/;

/** 一行若形如「名字（语气）：台词」且名字是已知角色（或旁白），识别为台词 */
function matchSay(line: string, alias: Map<string, string>): Say | null {
  const m = line.match(SAY_RE);
  if (!m) return null;
  const who = m[1].trim();
  const disp = alias.get(who);
  if (!disp && who !== '旁白') return null;
  return { kind: 'say', who: disp || who, tone: (m[2] || '').trim(), text: m[3].trim() };
}

function parseScript(content: string, alias: Map<string, string>): Block[] {
  const blocks: Block[] = [];
  for (const raw of content.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const bracketed = line.match(/^【(.+?)】\s*(.*)$/);
    if (bracketed) {
      const inner = bracketed[1].trim();
      const rest = bracketed[2].trim();
      if (/^(场景|地点|时间|SCENE)/i.test(inner)) {
        blocks.push({
          kind: 'scene',
          title: inner.replace(/^(场景|地点|时间|SCENE)\s*[:：]?\s*/i, '') || inner,
          rest,
        });
        continue;
      }
      const said = matchSay(inner, alias);
      if (said) { blocks.push({ ...said, text: rest || said.text }); continue; }
      blocks.push({ kind: 'cue', text: rest ? `${inner} · ${rest}` : inner });
      continue;
    }
    const said = matchSay(line, alias);
    if (said) { blocks.push(said); continue; }
    if (/^[（(].*[）)]$/.test(line)) { blocks.push({ kind: 'note', text: line.replace(/^[（(]|[）)]$/g, '') }); continue; }
    blocks.push({ kind: 'note', text: line });
  }
  return blocks;
}

function ScriptView({ content, chars, scenes }: { content: string; chars: Character[]; scenes: Scene[] }) {
  const [focus, setFocus] = useState('');
  const alias = useMemo(() => {
    const m = new Map<string, string>();
    for (const c of chars) {
      const disp = c.name || c.char_id;
      if (c.name) m.set(c.name, disp);
      m.set(c.char_id, disp);
    }
    return m;
  }, [chars]);
  const blocks = useMemo(() => parseScript(content, alias), [content, alias]);
  const speakers = useMemo(
    () => [...new Set(blocks.filter((b): b is Say => b.kind === 'say').map((b) => b.who))],
    [blocks],
  );
  const cast = useMemo(() => {
    const list = chars.map((c) => c.name || c.char_id);
    for (const s of speakers) if (!list.includes(s)) list.push(s);
    return list;
  }, [chars, speakers]);

  return (
    <div>
      {(cast.length > 0 || scenes.length > 0) && (
        <div className="row small" style={{ gap: 6, marginBottom: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {cast.map((name) => {
            const active = focus === name;
            const color = charColor(name);
            return (
              <button
                key={name}
                className="ghost sm"
                title={active ? '取消只看这个角色' : `只看 ${name} 的台词`}
                style={{ borderColor: color, color, padding: '1px 8px' }}
                onClick={() => setFocus(active ? '' : name)}
              >{name}{active ? ' ✓' : ''}</button>
            );
          })}
          {scenes.length > 0 && <span className="dim" style={{ margin: '0 2px' }}>|</span>}
          {scenes.map((s) => <Chip key={s.id} title="剧本里的场景">{s.name || s.scene_id}</Chip>)}
        </div>
      )}
      <div style={{ background: '#0a121f', border: '1px solid var(--line)', borderRadius: 9, padding: '12px 16px', fontSize: 12.5, lineHeight: 1.8, maxHeight: 360, overflowY: 'auto' }}>
        {blocks.length === 0 && <div className="dim">正文为空</div>}
        {blocks.map((b, i) => {
          if (b.kind === 'scene') {
            return (
              <div key={i} style={{ display: 'flex', alignItems: 'baseline', gap: 8, margin: i === 0 ? '0 0 6px' : '14px 0 6px', padding: '4px 10px', borderLeft: '3px solid #6cb6ff', background: 'linear-gradient(90deg, rgba(108,182,255,.10), transparent)', borderRadius: 4, opacity: focus ? 0.45 : 1 }}>
                <b style={{ color: '#8fc7ff', fontSize: 12.5, flexShrink: 0 }}>场景</b>
                <span style={{ color: '#dfe9f5' }}>{b.title}</span>
                {b.rest && <span className="dim small">{b.rest}</span>}
              </div>
            );
          }
          if (b.kind === 'say') {
            const color = charColor(b.who);
            return (
              <div key={i} style={{ display: 'flex', gap: 8, margin: '5px 0', opacity: focus && focus !== b.who ? 0.25 : 1 }}>
                <span style={{ flexShrink: 0, minWidth: 52, textAlign: 'right', color, fontWeight: 600, fontSize: 12.5 }}>
                  {b.who}
                  {b.tone && <span className="dim" style={{ fontWeight: 400 }}>（{b.tone}）</span>}
                </span>
                <span style={{ color: '#e8eef6', background: 'rgba(255,255,255,.045)', border: '1px solid var(--line)', borderRadius: '2px 10px 10px 10px', padding: '2px 10px' }}>{b.text}</span>
              </div>
            );
          }
          if (b.kind === 'cue') {
            return <div key={i} style={{ margin: '6px 0', color: '#9fb3c8', fontSize: 12, opacity: focus ? 0.45 : 1 }}>▸ {b.text}</div>;
          }
          return <div key={i} style={{ margin: '4px 0', color: '#8a9bb0', fontStyle: 'italic', opacity: focus ? 0.45 : 1 }}>{b.text}</div>;
        })}
      </div>
    </div>
  );
}

/* ---------- 主视图 ---------- */

export default function Script({ data, skeleton, run, reload }: ViewProps) {
  const script = data.script;
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState<'' | 'split' | 'full' | 'merge'>('');
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [fScene, setFScene] = useState('');
  const [fType, setFType] = useState('');
  const [fSpeaker, setFSpeaker] = useState('');
  const jobActive = data.jobs.some((j) => (j.kind === 'EXPAND' || j.kind === 'SPLIT') && (j.status === 'RUNNING' || j.status === 'QUEUED'));

  // 重跑拆分镜会删掉全部镜头行，旧勾选 id 必须清掉，否则合并会 404
  useEffect(() => {
    setSel((prev) => {
      const ids = new Set(data.shots.map((s) => s.id));
      const next = new Set([...prev].filter((i) => ids.has(i)));
      return next.size === prev.size ? prev : next;
    });
  }, [data.shots]);

  async function saveChar(c: Character, patch: Record<string, unknown>) {
    if (await run(() => api.editCharacter(c.id, patch), `${c.char_id} 已更新`)) reload();
  }
  async function saveScene(s: Scene, patch: Record<string, unknown>) {
    if (await run(() => api.editScene(s.id, patch), `${s.scene_id} 已更新`)) reload();
  }
  async function saveShot(sh: Shot, patch: Record<string, unknown>) {
    if (await run(() => api.editShot(sh.id, patch))) reload();
  }

  async function resplit() {
    setBusy(true);
    const r = await run(() => api.resplit(data.story.id));
    setBusy(false);
    if (r) reload();
  }

  async function expandAgain() {
    setBusy(true);
    await run(() => api.start(data.story.id), '已重新排队扩写 + 拆分镜');
    setBusy(false);
    reload();
  }

  const selShots = data.shots.filter((s) => sel.has(s.id));
  const sceneName = (id?: string | null) => data.scenes.find((x) => x.scene_id === id)?.name || id || '无场景';
  const speakerName = (id: string) => {
    const c = data.characters.find((x) => x.char_id === id);
    return c ? c.name || c.char_id : id;
  };

  const sceneOptions = useMemo(
    () => [...new Set(data.shots.map((s) => s.scene_id).filter(Boolean) as string[])]
      .map((id) => ({ id, label: sceneName(id) })),
    [data.shots, data.scenes],
  );
  const typeOptions = useMemo(
    () => [...new Set(data.shots.map((s) => s.shot_type).filter(Boolean))],
    [data.shots],
  );
  const speakerOptions = useMemo(
    () => [...new Set(data.shots.map((s) => s.speaker_id).filter(Boolean) as string[])],
    [data.shots],
  );
  const hasNoScene = data.shots.some((s) => !s.scene_id);
  const hasNoSpeaker = data.shots.some((s) => !s.speaker_id);

  const visibleShots = useMemo(
    () => data.shots.filter((s) =>
      (!fScene || (fScene === '__none' ? !s.scene_id : s.scene_id === fScene))
      && (!fType || s.shot_type === fType)
      && (!fSpeaker || (fSpeaker === '__none' ? !s.speaker_id : s.speaker_id === fSpeaker))),
    [data.shots, fScene, fType, fSpeaker],
  );

  /** 换筛选时清空勾选，避免把看不见的镜头带进合并 */
  function setFilter(setter: (v: string) => void, v: string) {
    setter(v);
    setSel(new Set());
  }

  /** 合并前软提示：说话人/场景不一致是常见误合并，但只提示不硬拦 */
  function mergeWarnings(list: Shot[]): string[] {
    const w: string[] = [];
    const speakers = [...new Set(list.map((s) => s.speaker_id).filter(Boolean))] as string[];
    if (speakers.length > 1) w.push(`勾选里有 ${speakers.length} 个不同说话人（${speakers.join('、')}）：同组共用一张融合图，别人的台词会被贴到这张脸的口型上`);
    const scenes = [...new Set(list.map((s) => s.scene_id).filter(Boolean))] as string[];
    if (scenes.length > 1) w.push(`勾选里有 ${scenes.length} 个不同场景（${scenes.join('、')}）：共用一张融合图，背景只能保留其中一个场景`);
    const regrouped = list.filter((s) => s.group_tag);
    if (regrouped.length) w.push(`所选里 ${regrouped.length} 镜已属于分镜组（${[...new Set(regrouped.map((s) => s.group_tag))].join('、')}），会被拆出来并入新分镜，原组只剩 1 人时自动解散`);
    return w;
  }

  function toggle(id: number) {
    setSel((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  async function doMerge() {
    const r = await run(() => api.mergeShots([...sel]));
    if (r) { notify(`已合并为 ${r.group_tag}（${r.shot_ids.length} 镜）`); setSel(new Set()); reload(); }
  }

  async function doUnmerge() {
    const ids = selShots.filter((s) => s.group_tag).map((s) => s.id);
    if (!ids.length) return;
    const r = await run(() => api.unmergeShots(ids));
    if (r) { notify(`已取消合并 ${r.changed} 镜`); setSel(new Set()); reload(); }
  }

  /** 重跑会删掉全部角色/场景/镜头行，这里先算清「会丢什么」，让人确认后再执行 */
  const wipe = [
    `剧本正文会被新版覆盖（${script?.content ? `${script.content.length} 字` : '暂无'}）`,
    `${data.characters.length} 个角色 / ${data.scenes.length} 个场景 / ${data.shots.length} 个镜头会被删除重建（数据库主键会变）`,
    `已改过的台词、动作、镜头描述、角色外貌等订正全部丢失`,
  ];
  const genAll: [number, string][] = [
    [data.characters.filter((c) => c.current_asset).length, '张角色图'],
    [data.scenes.filter((s) => s.current_asset).length, '张场景图'],
    [data.shots.filter((s) => s.clip_asset).length, '段分镜成片'],
    [data.shots.filter((s) => s.talk_task).length, '个口型任务包'],
  ];
  const done = genAll.filter(([n]) => n > 0);
  if (done.length) wipe.push(`已生成的 ${done.map(([n, t]) => `${n}${t}`).join('、')} 会变成对不上号的孤儿版本，需要重新出图`);

  const allChecked = visibleShots.length > 0 && visibleShots.every((s) => sel.has(s.id));
  const filtered = visibleShots.length !== data.shots.length;

  return (
    <>
      {ask === 'split' || ask === 'full' ? (
        <Confirm
          title={ask === 'full' ? '重跑「扩写 + 拆分镜」会覆盖现有结果' : '重跑拆分镜会覆盖现有结果'}
          lines={wipe}
          confirmText={ask === 'full' ? '确认重跑扩写+拆分' : '确认重跑拆分镜'}
          onCancel={() => setAsk('')}
          onOk={() => { const mode = ask; setAsk(''); if (mode === 'full') expandAgain(); else resplit(); }}
        />
      ) : ask === 'merge' ? (
        <Confirm
          title={`把 ${sel.size} 个镜头合并为分镜组？`}
          lines={[
            `共 ${sel.size} 镜：${selShots.map((s) => `#${s.sequence}`).join('、')}`,
            '同组镜头共用一张融合图与一套口型框选：③ 只出一张图、框一次选，组内逐镜开任务包',
            ...mergeWarnings(selShots),
          ]}
          confirmText="确认合并"
          onCancel={() => setAsk('')}
          onOk={() => { setAsk(''); doMerge(); }}
        />
      ) : null}

      <div className="panel">
        <h2>
          剧本（扩写结果）
          {script?.outline?.degraded && <Chip kind="err" title="模型没返回结构化结果，正文按原文透传，建议重跑">降级：原文透传</Chip>}
          {jobActive && <Chip kind="run">文本任务执行中</Chip>}
          <span className="spacer" style={{ flex: 1 }} />
          {script?.model && <Chip title="扩写模型">{script.model}</Chip>}
          <button className="ghost sm" disabled={busy || jobActive} title="保留这份剧本，只重新拆分镜（插队）。会删除重建角色/场景/镜头，点它会先弹确认" onClick={() => setAsk('split')}>🔀 只重跑拆分镜</button>
          <button className="ghost sm" disabled={busy || jobActive} title="回 ① 改过原文后用这个：重跑扩写 + 拆分，剧本和拆分结果都会被覆盖" onClick={() => setAsk('full')}>🔁 重跑扩写+拆分</button>
        </h2>
        <div className="row small" style={{ gap: 6, marginBottom: 8 }}>
          {script?.outline?.genre && <Chip>题材 {script.outline.genre}</Chip>}
          {script?.outline?.global_style && <Chip>全局风格 {script.outline.global_style}</Chip>}
          {script?.updated_at && <span className="dim">更新于 {script.updated_at.slice(0, 19).replace('T', ' ')}</span>}
        </div>
        {script?.content ? (
          <ScriptView content={script.content} chars={data.characters} scenes={data.scenes} />
        ) : (
          <div className="dim">还没有剧本：文本任务跑完后自动出现，或到 ① 点「开始任务」。</div>
        )}
        <div className="hint" style={{ marginTop: 8 }}>
          点角色名可只看他的台词；剧本正文不在此页改（改它等于重写故事）；觉得方向不对就回 ① 改原文重跑，只是拆分不合理就逐条订正下面的表。
        </div>
      </div>

      <div className="panel">
        <h2>角色（{data.characters.length}）· 定妆提示词会在 ③ 出图时用到</h2>
        {data.characters.length === 0 && <div className="dim">拆分镜还没产出角色，先等文本任务跑完。</div>}
        <div className="cards">
          {data.characters.map((c) => (
            <div key={c.id} className="card">
              <div className="head">
                <b>{c.name || c.char_id}</b>
                <Chip className="mono" title="业务编号">{c.char_id}</Chip>
                <Chip kind={statusKind(c.status)}>{cn(c.status)}</Chip>
              </div>
              <div className="kv">
                <b>音色</b><span className="mono">{Object.entries(c.voice || {}).map(([k, v]) => `${k}=${v}`).join(' · ') || '未指定'}</span>
              </div>
              <Field label="名字" value={c.name} onSave={(v) => saveChar(c, { name: v })} />
              <Field label="年龄" value={c.age} onSave={(v) => saveChar(c, { age: v })} />
              <Field label="长相" value={c.appearance} area onSave={(v) => saveChar(c, { appearance: v })} />
              <Field label="脸型" value={c.face} onSave={(v) => saveChar(c, { face: v })} />
              <Field label="发型" value={c.hairstyle} onSave={(v) => saveChar(c, { hairstyle: v })} />
              <Field label="服装" value={c.outfit} onSave={(v) => saveChar(c, { outfit: v })} />
              <Field label="体型" value={c.body} onSave={(v) => saveChar(c, { body: v })} />
              <Field label="性格" value={c.personality} area onSave={(v) => saveChar(c, { personality: v })} />
              <Field label="说话方式" value={c.speaking_style} onSave={(v) => saveChar(c, { speaking_style: v })} />
              <Prompt label="定妆提示词" text={c.portrait_prompt ? JSON.stringify(c.portrait_prompt, null, 1) : ''} />
            </div>
          ))}
        </div>
      </div>

      <div className="panel">
        <h2>场景（{data.scenes.length}）· 每个融合画面只出现一个角色</h2>
        {data.scenes.length === 0 && <div className="dim">还没有场景。</div>}
        <div className="cards">
          {data.scenes.map((s) => (
            <div key={s.id} className="card">
              <div className="head">
                <b>{s.name || s.scene_id}</b>
                <Chip className="mono">{s.scene_id}</Chip>
                <Chip kind={statusKind(s.status)}>{cn(s.status)}</Chip>
              </div>
              <Field label="结构" value={s.structure} area onSave={(v) => saveScene(s, { structure: v })} />
              <Field label="物件" value={s.objects} area onSave={(v) => saveScene(s, { objects: v })} />
              <Field label="光线" value={s.lighting} onSave={(v) => saveScene(s, { lighting: v })} />
              <Field label="色调" value={s.color} onSave={(v) => saveScene(s, { color: v })} />
              <Field label="活动区" value={s.activity_area} onSave={(v) => saveScene(s, { activity_area: v })} />
              <Prompt label="背景提示词" text={s.background_prompt ? JSON.stringify(s.background_prompt, null, 1) : ''} />
            </div>
          ))}
        </div>
      </div>

      <div className="panel">
        <h2>
          镜头（{data.shots.length}）
          <Chip title="有台词的镜头才需要口型视频">{data.story.counts.speaking} 个口播镜头</Chip>
          {data.story.gate.detail?.shots && <Chip kind="warn">阶段统计 {JSON.stringify(data.story.gate.detail)}</Chip>}
        </h2>
        {data.shots.length === 0 ? (
          <div className="dim">还没有分镜。</div>
        ) : (
          <>
            <div className="row small" style={{ gap: 8, marginBottom: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <span className="dim">已选 {sel.size}/{visibleShots.length} 镜{filtered ? `（筛自 ${data.shots.length}）` : ''}</span>
              <label className="row small" style={{ gap: 4 }} title="按场景筛选表格；筛选后表头全选，即可把该场景的多镜一次合并">
                <span className="dim">场景</span>
                <select value={fScene} onChange={(e) => setFilter(setFScene, e.target.value)} style={{ minWidth: 96 }}>
                  <option value="">全部</option>
                  {sceneOptions.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
                  {hasNoScene && <option value="__none">无场景</option>}
                </select>
              </label>
              <label className="row small" style={{ gap: 4 }} title="按镜头类型筛选表格">
                <span className="dim">类型</span>
                <select value={fType} onChange={(e) => setFilter(setFType, e.target.value)} style={{ minWidth: 96 }}>
                  <option value="">全部</option>
                  {typeOptions.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </label>
              <label className="row small" style={{ gap: 4 }} title="按说话人筛选表格；静帧镜头没有说话人">
                <span className="dim">说话人</span>
                <select value={fSpeaker} onChange={(e) => setFilter(setFSpeaker, e.target.value)} style={{ minWidth: 96 }}>
                  <option value="">全部</option>
                  {speakerOptions.map((id) => <option key={id} value={id}>{speakerName(id)}</option>)}
                  {hasNoSpeaker && <option value="__none">无说话人</option>}
                </select>
              </label>
              <span style={{ flex: 1 }} />
              <button
                className="ghost sm"
                disabled={sel.size < 2}
                title={sel.size < 2 ? '先在表里勾选至少两个镜头' : '把勾选的镜头合并成一个分镜组：同组共用一张融合图与一套口型框选'}
                onClick={() => setAsk('merge')}
              >🔗 合并为分镜</button>
              <button
                className="ghost sm"
                disabled={!selShots.some((s) => s.group_tag)}
                title="把勾选的镜头从分镜组里拆出来，各自独立出图"
                onClick={doUnmerge}
              >✂ 取消合并</button>
              {sel.size > 0 && <button className="ghost sm" title="清除表格里的勾选" onClick={() => setSel(new Set())}>清空选择</button>}
            </div>
            {visibleShots.length === 0 ? (
              <div className="dim">没有符合筛选条件的镜头。</div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="shot">
                  <thead>
                    <tr>
                      <th style={{ width: 30 }}>
                        <input
                          type="checkbox"
                          style={{ width: 15 }}
                          checked={allChecked}
                          title={allChecked ? '取消全选' : filtered ? '全选当前筛选结果' : '全选'}
                          onChange={() => setSel(allChecked ? new Set() : new Set(visibleShots.map((s) => s.id)))}
                        />
                      </th>
                      <th>序</th><th>编号</th><th>所属分镜</th><th>类型</th><th>场景</th><th>说话人</th>
                      <th>台词</th><th>动作</th><th>表情/情绪</th><th>时长</th><th>口型</th><th>画面描述</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleShots.map((sh) => (
                    <tr key={sh.id} style={{ background: sel.has(sh.id) ? 'rgba(108,182,255,.07)' : undefined }}>
                      <td>
                        <input
                          type="checkbox"
                          style={{ width: 15 }}
                          checked={sel.has(sh.id)}
                          title="勾选后可合并 / 取消合并"
                          onChange={() => toggle(sh.id)}
                        />
                      </td>
                      <td className="inp" style={{ width: 46 }}><Cell value={String(sh.sequence)} onSave={(v) => saveShot(sh, { sequence: Number(v) || sh.sequence })} /></td>
                      <td><span className="mono dim">{sh.shot_id}</span></td>
                      <td>
                        {sh.group_tag
                          ? <Chip
                            className="mono"
                            title={`同组镜头共用一张融合图（共 ${data.shots.filter((x) => x.group_tag === sh.group_tag).length} 镜）`}
                          >{sh.group_tag}</Chip>
                          : <span className="dim small" title="未合并：这一镜自己出一张融合图">独立</span>}
                      </td>
                      <td className="inp" style={{ width: 96 }}>
                        <select value={sh.shot_type} onChange={(e) => saveShot(sh, { shot_type: e.target.value })}>
                          {['SPEAKING', 'ACTION', 'REACTION'].map((t) => <option key={t} value={t}>{t}</option>)}
                          {!['SPEAKING', 'ACTION', 'REACTION'].includes(sh.shot_type) && <option value={sh.shot_type}>{sh.shot_type}</option>}
                        </select>
                      </td>
                      <td className="inp" style={{ width: 74 }}>
                        <select value={sh.scene_id || ''} onChange={(e) => saveShot(sh, { scene_id: e.target.value })}>
                          <option value="">—</option>
                          {data.scenes.map((s) => <option key={s.scene_id} value={s.scene_id}>{s.scene_id}</option>)}
                        </select>
                      </td>
                      <td className="inp" style={{ width: 78 }}>
                        <select value={sh.speaker_id || ''} onChange={(e) => saveShot(sh, { speaker_id: e.target.value })}>
                          <option value="">—</option>
                          {data.characters.map((c) => <option key={c.char_id} value={c.char_id}>{c.char_id}</option>)}
                        </select>
                      </td>
                      <td className="inp"><Cell wide value={sh.dialogue} onSave={(v) => saveShot(sh, { dialogue: v })} /></td>
                      <td className="inp"><Cell value={sh.action} onSave={(v) => saveShot(sh, { action: v })} /></td>
                      <td className="inp">
                        <div style={{ display: 'grid', gap: 4 }}>
                          <Cell value={sh.expression} onSave={(v) => saveShot(sh, { expression: v })} />
                          <Cell value={sh.emotion} onSave={(v) => saveShot(sh, { emotion: v })} />
                        </div>
                      </td>
                      <td>
                        <span className="mono dim" title="成片时长以配音实测为准；「约」是拆分镜时的估算">
                          {sh.duration_sec != null
                            ? `${sh.duration_sec}s`
                            : sh.audio_duration_sec != null
                              ? `${sh.audio_duration_sec}s`
                              : sh.estimated_duration != null ? `约${sh.estimated_duration}s` : '—'}
                        </span>
                      </td>
                      <td>{sh.needs_talking ? <Chip kind="warn">需要</Chip> : <Chip>静帧</Chip>}</td>
                      <td className="inp"><Cell wide value={sh.visual_description} onSave={(v) => saveShot(sh, { visual_description: v })} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </>
        )}
        <div className="hint" style={{ marginTop: 10 }}>
          台词改了会自动同步「是否需要口型」；改完全自动保存（失焦即写库），不必点提交。分镜顺序按「序」列排序，改成小数无效。
          「所属分镜」列是融合图复用分组：勾选 ≥2 镜后合并，或用「场景」筛选后表头全选，即可把该场景的多镜一次归组；合并不改台词、顺序与口型任务。
          {skeleton.review_enabled ? ' AI 自动评审开启时，③ 出图后会带评分，人工确认仍可覆盖。' : ''}
        </div>
      </div>
    </>
  );
}
