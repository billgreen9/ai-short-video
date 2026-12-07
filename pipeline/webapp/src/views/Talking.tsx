import { useEffect, useState } from 'react';
import { api, type TalkTask } from '../api';
import { Chip, Prompt, cn, notify, statusKind } from '../ui';
import type { ViewProps } from '../ui';

function boxText(b?: Partial<{ x: number; y: number; w: number; h: number }>) {
  if (!b || !b.w) return '未框';
  const n = (v?: number) => Math.round(v ?? 0);
  return `${n(b.x)},${n(b.y)} ${n(b.w)}×${n(b.h)}`;
}

function TaskCard({ t, run, reload }: { t: TalkTask; run: ViewProps['run']; reload: () => void }) {
  const bust = t.bust?.url || t.bust?.media_url || '';
  const audio = t.audio?.media_url || t.audio?.url || '';
  const video = t.video?.url || t.video?.path || '';
  return (
    <div className="card">
      <div className="head">
        <b className="mono">{t.task_no}</b>
        <Chip kind={statusKind(t.status)}>{cn(t.status)}</Chip>
        <Chip title="流水线镜头">{t.sequence}. {t.shot_id}</Chip>
        <Chip title="说话人">{t.speaker || '—'}</Chip>
        <span style={{ flex: 1 }} />
        <span className="dim mono">{t.video?.duration_sec ? `${t.video.duration_sec}s` : t.audio?.duration_sec ? `配音 ${t.audio.duration_sec}s` : ''}</span>
      </div>
      <div className="kv">
        <b>台词</b><span>{t.dialogue || '（无）'}</span>
        <b>胸像</b><span className="mono">{t.bust?.size || '—'} · 框 {boxText(t.bust?.box)}</span>
        <b>头/嘴</b><span className="mono">{boxText(t.head_box)} / {boxText(t.mouth_box)}</span>
        {t.dh_task_id && <><b>数字人</b><span className="mono">{t.dh_task_id}{t.viseme_key ? ` · ${t.viseme_key}` : ''}</span></>}
      </div>
      <div className="grid" style={{ gridTemplateColumns: bust ? '150px 1fr' : '1fr', gap: 10, alignItems: 'start' }}>
        {bust && <div className="imgwrap"><img src={bust} alt="胸像" style={{ maxHeight: 210 }} /></div>}
        <div className="row small" style={{ gap: 8, alignItems: 'flex-start' }}>
          {audio && <audio src={audio} controls style={{ height: 28, minWidth: 210 }} />}
          {video && <div style={{ width: 170 }}><video src={video} controls preload="metadata" /></div>}
        </div>
      </div>
      <div className="row" style={{ gap: 7 }}>
        <a
          className="primary"
          style={{ textDecoration: 'none', textAlign: 'center', padding: '7px 12px', borderRadius: 7, background: 'linear-gradient(180deg,#0ea5e9,#0284c7)', color: '#04121f', fontWeight: 600, fontSize: 13 }}
          href={t.workbench_url}
          target="_blank"
          rel="noreferrer"
          title="数字人独立页：载入任务包 → 胸像生成 5 口型图 → 框嘴部 → 生成 → 自动回写"
        >🎤 打开工作台</a>
        <button className="ghost sm" title="复制工作台地址，发给别人也能接着做这个镜头" onClick={() => navigator.clipboard?.writeText(t.workbench_url).then(() => notify('工作台地址已复制'))}>📋 复制链接</button>
        {t.status !== 'DONE' && (
          <button className="ghost sm" title="本镜头改用胸像静帧出片，不再等口型" onClick={async () => {
            if (await run(() => api.skipTask(t.task_no, '人工跳过，改用静帧'), `${t.task_no} 已跳过`)) reload();
          }}>⏭ 跳过</button>
        )}
        {t.status === 'FAILED' && (
          <button className="ghost sm" title="重开一个任务包（换 token，旧链接失效）" onClick={async () => {
            if (await run(() => api.openTalkTask(t.shot_pk), `${t.task_no} 已重开`)) reload();
          }}>🔁 重开任务包</button>
        )}
        <span style={{ flex: 1 }} />
        <span className="hint mono" title="数字人页生成完 POST 回这里">回调 {t.callback_url?.replace(/^https?:\/\//, '') || '—'}</span>
      </div>
      {t.error && <Prompt label="失败原因" text={t.error} />}
    </div>
  );
}

export default function Talking({ data, run, reload }: ViewProps) {
  const tasks = data.talk_tasks;
  const byShot = new Map(tasks.map((t) => [t.shot_pk, t]));
  const missing = data.shots.filter((s) => s.needs_talking && !byShot.has(s.id));
  const rendering = tasks.some((t) => t.status === 'RENDERING' || t.status === 'PENDING');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!rendering) return;
    const t = setInterval(reload, 6000);
    return () => clearInterval(t);
  }, [rendering, reload]);

  return (
    <>
      <div className="panel">
        <h2>
          ⑤ 口型视频交接
          {rendering && <Chip kind="run">有任务未回写，每 6 秒自动刷新</Chip>}
          <Chip kind="ok" title="已回写口型视频">已回写 {tasks.filter((t) => t.status === 'DONE').length}</Chip>
          <Chip title="改用静帧出片">已跳过 {tasks.filter((t) => t.status === 'SKIPPED').length}</Chip>
          <Chip kind="warn" title="待处理 / 生成中 / 已领取">待做 {tasks.filter((t) => ['PENDING', 'RENDERING', 'CLAIMED'].includes(t.status)).length}</Chip>
          <Chip kind="err" title="回写失败，可重开任务包">失败 {tasks.filter((t) => t.status === 'FAILED').length}</Chip>
        </h2>
        <div className="hint">
          这一步是手工交接，流水线不会自己去调数字人：在这里给镜头开任务包 → 打开数字人独立页（按 task_no 绑定）→
          点「📥 载入任务包素材」转存配音，再点「🎨 胸像生成 5 口型图」用胸像跑 FLUX 出 X/B/C/D/E（也可以自己上传横排条图）→
          校正嘴部框、生成 → 完成后自动 POST 回写，回写后本镜头立刻可回贴。
          数字人页地址：<span className="mono">{tasks[0]?.workbench_url.replace(/\?.*/, '') || 'http://127.0.0.1:7860/anime-talk'}</span>
        </div>
      </div>

      {missing.length > 0 && (
        <div className="panel">
          <h2>还差 {missing.length} 个口播镜头没开任务包</h2>
          <div className="row small">
            {missing.map((s) => (
              <button
                key={s.id}
                className="ghost sm"
                disabled={busy}
                title={`为 ${s.shot_id} 生成任务包（需要已有胸像和配音）`}
                onClick={async () => {
                  setBusy(true);
                  const t = await run(() => api.openTalkTask(s.id));
                  setBusy(false);
                  if (t) {
                    notify(`${s.shot_id} 任务包已就绪：${t.task_no}`);
                    reload();
                  }
                }}
              >＋ {s.sequence}. {s.shot_id}</button>
            ))}
          </div>
          <div className="hint" style={{ marginTop: 8 }}>
            开包失败通常是 ④ 还没裁胸像或配音没出：任务包里必须同时有胸像图和配音，数字人页才知道拿什么做口型。
          </div>
        </div>
      )}

      <div className="cards" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(420px, 1fr))' }}>
        {tasks.length === 0 && <div className="dim">还没有任务包。到 ④ 逐个镜头裁好胸像后「开任务包」。</div>}
        {tasks.map((t) => <TaskCard key={t.task_no} t={t} run={run} reload={reload} />)}
      </div>

      <div className="panel">
        <h2>批量出片</h2>
        <div className="row">
          <button
            className="primary"
            disabled={busy}
            title="按镜头顺序回贴合成 CLIP（视频组串行，一次一条）"
            onClick={async () => {
              setBusy(true);
              if (await run(() => api.renderClips(data.story.id), '回贴合成已排队')) reload();
              setBusy(false);
            }}
          >🎞 合成全部镜头视频</button>
          <span className="hint">口型视频回写几个就能先合成几个；没回写的镜头会用胸像静帧代替，想严格些就等 ④ 全部 DONE 再点。</span>
        </div>
      </div>
    </>
  );
}
