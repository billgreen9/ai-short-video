import { useMemo, useState } from 'react';
import { api, type Asset, type Shot } from '../api';
import { Chip, Media, Prompt, PromptEditor, Regen, ReviewBar, Versions, cn, statusKind, useAutoReload, type ViewProps } from '../ui';

const TALK_DONE = ['DONE', 'FAILED', 'SKIPPED'];

const REF_META = {
  character: { title: '角色定妆图参考', alt: '角色参考' },
  scene: { title: '场景空镜图参考', alt: '场景参考' },
} as const;

function unitTitle(unit: Shot[]): string {
  const rep = unit[0];
  if (unit.length > 1) return `分镜组 ${rep.group_tag}（#${rep.sequence}–#${unit[unit.length - 1].sequence}）`;
  return `镜头 #${rep.sequence}`;
}

/** 融合图 + 口型：每张融合图（分镜组）一张卡，说话镜头在卡内逐个发起/重试口型。 */
export default function Boards({ data, skeleton, run, reload }: ViewProps) {
  const storyId = data.story.id;
  const [busyId, setBusyId] = useState<string | null>(null);
  const speakers = Object.fromEntries(data.characters.map((c) => [c.char_id, c.name || c.char_id]));

  const units = useMemo(() => {
    const map = new Map<string, Shot[]>();
    const order: string[] = [];
    for (const s of data.shots) {
      const key = s.group_tag || `__${s.id}`;
      if (!map.has(key)) { map.set(key, []); order.push(key); }
      map.get(key)!.push(s);
    }
    return order.map((k) => map.get(k)!);
  }, [data.shots]);

  const speaking = data.shots.filter((s) => s.needs_talking);
  const approvedCount = units.filter((u) => u[0].fusion_asset?.review_status === 'APPROVED').length;
  const talkDone = speaking.filter((s) => s.clip_asset).length;
  const live = data.jobs.some((j) => ['QUEUED', 'RUNNING'].includes(j.status) && (j.kind === 'BOARD' || j.kind === 'BOARD_ONE' || j.kind === 'TALK'))
    || speaking.some((s) => s.talk_task && !TALK_DONE.includes(s.talk_task.status));
  useAutoReload(live, 3000, reload);

  async function use(asset: Asset) {
    if (await run(() => api.useAsset(asset.id), `已选为当前版本 v${asset.version}`)) reload();
  }
  async function review(asset: Asset, passed: boolean, note: string) {
    setBusyId(`r${asset.id}`);
    if (await run(() => api.reviewAsset(asset.id, passed, note), passed ? '已确认通过' : '已退回，重出时带上备注')) reload();
    setBusyId(null);
  }
  async function regen(shot: Shot, note: string) {
    setBusyId(`b${shot.id}`);
    if (await run(() => api.regenShot(shot.id, note || undefined), `${unitTitle([shot])} 融合图重出已排队（插队）`)) reload();
    setBusyId(null);
  }
  async function genBoards() {
    if (await run(() => api.generateBoards(storyId), '已排队补齐缺失的融合图（已确认的直接复用）')) reload();
  }
  async function genPrompt(shot: Shot, meta: string) {
    setBusyId(`p${shot.id}`);
    const r = await run(() => api.genPrompt('shot', shot.id, meta), '提示词已重新生成，确认后点「重出」生成融合图');
    setBusyId(null);
    if (r) reload();
  }
  async function translatePrompt(shot: Shot, payload: { meta?: string; zh: string }) {
    setBusyId(`p${shot.id}`);
    const r = await run(() => api.translatePrompt('shot', shot.id, payload), '中文已翻译成英文并保存，确认后点「重出」生成融合图');
    setBusyId(null);
    if (r) reload();
  }
  async function talk(shot: Shot) {
    setBusyId(`t${shot.id}`);
    const t = await run(() => api.submitShotTalk(shot.id), `#${shot.sequence} 口型任务已提交（含自动补配音）`);
    setBusyId(null);
    if (t) reload();
  }
  async function skip(shot: Shot) {
    const task = shot.talk_task;
    if (!task) return;
    if (!window.confirm(`跳过 #${shot.sequence} 的口型？成片阶段会用静帧兜底。`)) return;
    if (await run(() => api.skipTask(task.task_no), '已跳过该镜头的口型')) reload();
  }

  return (
    <>
      <div className="panel">
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <h2 style={{ margin: 0 }}>融合图与口型</h2>
          <Chip kind={units.length > 0 && approvedCount >= units.length ? 'ok' : ''} title="角色放进场景的分镜图，按出图单位（分镜组/单镜头）计">
            融合图 {approvedCount}/{units.length} 已确认
          </Chip>
          <Chip kind={speaking.length > 0 && talkDone >= speaking.length ? 'ok' : ''} title="说话镜头需要数字人回传成片才算完成">
            口型 {talkDone}/{speaking.length} 成片
          </Chip>
          <Chip>{skeleton.sizes.fusion || '—'}</Chip>
          <span className="spacer" />
          <button
            className="ghost"
            title="把没有融合图的出图单位补齐生成；已确认的原图直接复用"
            onClick={genBoards}
          >⟳ 补齐融合图</button>
        </div>
        <div className="dim small" style={{ marginTop: 6 }}>
          融合图 = 角色定妆图 + 场景空镜图 合成；提示词可逐层改：改元提示词让 LLM 重写 → 改中英 → 点「重出」。
          说话镜头在同一张卡里发起口型：自动补配音后推到数字人工作台（在那边确认裁剪、查看进度），成片自动回流。
        </div>
      </div>

      {units.length === 0 ? (
        <div className="panel" style={{ padding: 18 }}>
          <div className="dim">还没有镜头，回上一阶段等拆分镜完成。</div>
        </div>
      ) : (
        <div className="cards">
          {units.map((unit) => {
            const rep = unit[0];
            const asset = rep.fusion_asset;
            const approved = asset?.review_status === 'APPROVED';
            const talking = unit.filter((s) => s.needs_talking);
            return (
              <div key={rep.id} className={`card ${approved ? 'approved' : asset?.review_status === 'REJECTED' ? 'rejected' : ''}`}>
                <div className="head">
                  <b>{unitTitle(unit)}</b>
                  <Chip kind={statusKind(rep.status)}>{cn(rep.status)}</Chip>
                  {asset && <Chip kind={statusKind(asset.review_status)} title="人工确认状态">{cn(asset.review_status)}</Chip>}
                </div>
                <div className="cv-refs">
                  {(Object.keys(REF_META) as (keyof typeof REF_META)[]).map((k) => {
                    const r = rep.refs[k];
                    if (!r) return null;
                    return (
                      <div className="cv-ref" key={k} title={REF_META[k].title}>
                        <img src={r.url || r.media_url || ''} alt={REF_META[k].alt} loading="lazy" />
                        <span>{REF_META[k].alt.replace('参考', '')}</span>
                      </div>
                    );
                  })}
                </div>
                <div className="imgwrap"><Media asset={asset} alt={unitTitle(unit)} /></div>
                {rep.fusion_versions.length > 1 && (
                  <Versions items={rep.fusion_versions} currentId={asset?.id} onUse={use} />
                )}
                {asset && <Prompt label={`第 ${asset.version} 版实际提示词`} text={asset.prompt || ''} />}
                {asset && <Prompt label="修复提示词" text={asset.repair_prompt} />}
                <PromptEditor
                  data={rep.image_prompt || {}}
                  busy={busyId === `p${rep.id}`}
                  onGenerate={(meta) => genPrompt(rep, meta)}
                  onTranslate={(payload) => translatePrompt(rep, payload)}
                  onSave={(patch) => {
                    setBusyId(`p${rep.id}`);
                    run(() => api.savePrompt('shot', rep.id, patch), '提示词已保存，点「重出」按新提示词生成')
                      .then(() => { setBusyId(null); reload(); });
                  }}
                />
                <ReviewBar asset={asset} busy={busyId === `r${asset?.id}`} onReview={(p, n) => review(asset!, p, n)} />
                <Regen
                  placeholder="重出要求（留空按当前提示词重来）"
                  busy={busyId === `b${rep.id}` || data.jobs.some((j) => j.kind === 'BOARD' && (j.status === 'RUNNING' || j.status === 'QUEUED'))}
                  onGo={(note) => regen(rep, note)}
                />

                {talking.map((s) => {
                  const task = s.talk_task;
                  return (
                    <div className="cv-shot-row" key={s.id}>
                      <span className="who">#{s.sequence} {speakers[s.speaker_id || ''] || s.speaker_id || ''}</span>
                      <span className="line" title={s.dialogue}>{s.dialogue}</span>
                      {task ? (
                        <>
                          <Chip kind={statusKind(task.status)}>{cn(task.status)}</Chip>
                          {task.status === 'FAILED' && task.error && (
                            <span className="dim small" title={task.error}>{task.error.slice(0, 24)}…</span>
                          )}
                          {task.workbench_url && (
                            <button
                              className="ghost sm"
                              title="去数字人工作台确认裁剪 / 查看进度"
                              onClick={() => window.open(task.workbench_url, '_blank', 'noopener')}
                            >工作台 ↗</button>
                          )}
                          {s.clip_asset && (
                            <button
                              className="ghost sm"
                              title="查看数字人回来的整帧成片"
                              onClick={() => window.open(s.clip_asset!.url || s.clip_asset!.media_url || '', '_blank', 'noopener')}
                            >看成片 ↗</button>
                          )}
                          <button
                            className="ghost sm"
                            disabled={busyId === `t${s.id}` || !approved}
                            title={approved ? '按当前融合图重新提交口型（同任务号幂等）' : '先确认这张融合图'}
                            onClick={() => talk(s)}
                          >{busyId === `t${s.id}` ? '⏳ 提交中…' : '重试'}</button>
                          {!['DONE', 'SKIPPED'].includes(task.status) && (
                            <button
                              className="ghost sm"
                              title="该镜头不做口型，成片阶段用静帧兜底"
                              onClick={() => skip(s)}
                            >跳过</button>
                          )}
                        </>
                      ) : (
                        <button
                          className="ghost sm"
                          disabled={busyId === `t${s.id}` || !approved}
                          title={approved
                            ? '自动补配音后推给数字人：以这张融合图 + 台词生成开口说话视频'
                            : '先确认这张融合图'}
                          onClick={() => talk(s)}
                        >{busyId === `t${s.id}` ? '⏳ 提交中…' : '＋口型'}</button>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
