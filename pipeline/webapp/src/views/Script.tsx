import { useEffect, useState } from 'react';
import { api, type Character, type Scene, type Shot } from '../api';
import { Chip, Confirm, Field, Prompt, cn, statusKind } from '../ui';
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

export default function Script({ data, skeleton, run, reload }: ViewProps) {
  const script = data.script;
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState<'' | 'split' | 'full'>('');
  const jobActive = data.jobs.some((j) => (j.kind === 'EXPAND' || j.kind === 'SPLIT') && (j.status === 'RUNNING' || j.status === 'QUEUED'));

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
    if (r) { reload(); }
  }

  async function expandAgain() {
    setBusy(true);
    await run(() => api.start(data.story.id), '已重新排队扩写 + 拆分镜');
    setBusy(false);
    reload();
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
    [data.shots.filter((s) => s.current_asset).length, '张融合图'],
    [data.shots.filter((s) => s.bust_asset).length, '张胸像'],
    [data.shots.filter((s) => s.talk_asset).length, '段口型视频'],
    [data.shots.filter((s) => s.talk_task).length, '个口型任务包'],
  ];
  const done = genAll.filter(([n]) => n > 0);
  if (done.length) wipe.push(`已生成的 ${done.map(([n, t]) => `${n}${t}`).join('、')} 会变成对不上号的孤儿版本，需要重新出图`);

  return (
    <>
      {ask && (
        <Confirm
          title={ask === 'full' ? '重跑「扩写 + 拆分镜」会覆盖现有结果' : '重跑拆分镜会覆盖现有结果'}
          lines={wipe}
          confirmText={ask === 'full' ? '确认重跑扩写+拆分' : '确认重跑拆分镜'}
          onCancel={() => setAsk('')}
          onOk={() => { const mode = ask; setAsk(''); if (mode === 'full') expandAgain(); else resplit(); }}
        />
      )}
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
          <pre className="mono" style={{ whiteSpace: 'pre-wrap', background: '#0a121f', border: '1px solid var(--line)', borderRadius: 9, padding: '10px 12px', fontSize: 12.5, lineHeight: 1.85, maxHeight: 300, overflowY: 'auto', margin: 0 }}>
            {script.content}
          </pre>
        ) : (
          <div className="dim">还没有剧本：文本任务跑完后自动出现，或到 ① 点「开始任务」。</div>
        )}
        <div className="hint" style={{ marginTop: 8 }}>
          剧本正文不在此页改（改它等于重写故事）；觉得方向不对就回 ① 改原文重跑，只是拆分不合理就逐条订正下面的表。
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
          <div style={{ overflowX: 'auto' }}>
            <table className="shot">
              <thead>
                <tr>
                  <th>序</th><th>编号</th><th>类型</th><th>场景</th><th>说话人</th>
                  <th>台词</th><th>动作</th><th>表情/情绪</th><th>时长</th><th>口型</th><th>画面描述</th>
                </tr>
              </thead>
              <tbody>
                {data.shots.map((sh) => (
                  <tr key={sh.id}>
                    <td className="inp" style={{ width: 46 }}><Cell value={String(sh.sequence)} onSave={(v) => saveShot(sh, { sequence: Number(v) || sh.sequence })} /></td>
                    <td><span className="mono dim">{sh.shot_id}</span></td>
                    <td className="inp" style={{ width: 96 }}>
                      <select value={sh.shot_type} onChange={(e) => saveShot(sh, { shot_type: e.target.value })}>
                        {['SPEAKING', 'ACTION', 'EMPTY', 'TRANSITION'].map((t) => <option key={t} value={t}>{t}</option>)}
                        {!['SPEAKING', 'ACTION', 'EMPTY', 'TRANSITION'].includes(sh.shot_type) && <option value={sh.shot_type}>{sh.shot_type}</option>}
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
        <div className="hint" style={{ marginTop: 10 }}>
          台词改了会自动同步「是否需要口型」；改完全自动保存（失焦即写库），不必点提交。分镜顺序按「序」列排序，改成小数无效。
          {skeleton.review_enabled ? ' AI 自动评审开启时，③ 出图后会带评分，人工确认仍可覆盖。' : ''}
        </div>
      </div>
    </>
  );
}
