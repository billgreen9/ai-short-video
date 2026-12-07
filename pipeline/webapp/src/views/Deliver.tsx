import { useCallback, useEffect, useState } from 'react';
import { api, srcOf, type Materials } from '../api';
import { Chip, Media, Prompt, cn } from '../ui';
import type { ViewProps } from '../ui';

export default function Deliver({ data, skeleton, run, reload }: ViewProps) {
  const [mat, setMat] = useState<Materials | null>(null);
  const [busy, setBusy] = useState(false);

  const fetchMat = useCallback(async () => {
    const r = await api.materials(data.story.id).catch(() => null);
    if (r) setMat(r);
  }, [data.story.id]);
  useEffect(() => { fetchMat(); }, [fetchMat, data.story.stage, data.shots.length]);

  const ex = (mat?.export || {}) as Record<string, string | number | null | undefined>;
  const zip = (ex.zip_url || ex.zip_media_url || '') as string;
  const manifest = (ex.manifest_url || '') as string;
  const srt = manifest ? manifest.replace(/manifest\.json$/, 'subtitles.srt') : '';
  const exporting = data.jobs.some((j) => j.kind === 'CLIP' && (j.status === 'RUNNING' || j.status === 'QUEUED'));

  async function render() {
    setBusy(true);
    if (await run(() => api.renderClips(data.story.id), '回贴合成已排队')) { reload(); setTimeout(fetchMat, 1500); }
    setBusy(false);
  }
  async function exportPack() {
    setBusy(true);
    if (await run(() => api.exportStory(data.story.id), '素材包已导出')) { reload(); fetchMat(); }
    setBusy(false);
  }

  const total = mat?.total ?? data.shots.length;
  const ready = mat?.ready ?? 0;

  return (
    <>
      <div className="panel">
        <h2>
          ⑥ 素材交付
          <Chip kind={ready === total && total > 0 ? 'ok' : 'warn'}>{ready}/{total} 镜头已出片</Chip>
          {exporting && <Chip kind="run">合成任务排队/执行中</Chip>}
          {ex.version ? <Chip title="重复导出会递增版本，历史包留档">素材包 v{String(ex.version)} · {String(ex.total_sec ?? '—')}s</Chip> : <Chip>未导出</Chip>}
          <span style={{ flex: 1 }} />
          <button className="primary sm" disabled={busy || exporting} title="把所有镜头回贴合成 CLIP（视频组串行）" onClick={render}>🎞 合成全部</button>
          <button className="sm" disabled={busy || ready === 0} title="按镜头顺序复制成片 + 生成 subtitles.srt / manifest.json / zip" onClick={exportPack}>📦 导出素材包</button>
        </h2>
        <div className="hint">
          目标是把可直接丢进剪映的素材交齐：每个镜头一条 {data.story.video_target} 的 mp4、一条整片字幕、一份顺序清单。
          尺寸由 {skeleton.video_target} 旋钮反推：融合 {skeleton.sizes.fusion || '—'} → 胸像 {skeleton.sizes.bust || '—'} → 口型 {skeleton.sizes.talking || '—'} → 成片 {mat?.video_target || data.story.video_target}。
        </div>
        {mat && !mat.gate.ok && (
          <div className="blockers" style={{ marginTop: 10 }}>
            <b className="muted">交付前还差：</b>
            <ul>{mat.gate.blockers.map((b, i) => <li key={i}>{b}</li>)}</ul>
          </div>
        )}
        {(zip || manifest || ex.folder) && (
          <div className="row small" style={{ gap: 12, marginTop: 10 }}>
            {zip && <a href={zip} target="_blank" rel="noreferrer" title="打包好的素材 zip">⬇ materials.zip</a>}
            {manifest && <a href={manifest} target="_blank" rel="noreferrer">manifest.json</a>}
            {srt && <a href={srt} target="_blank" rel="noreferrer" title="整片字幕，剪映直接导入">subtitles.srt</a>}
            {ex.folder && <span className="dim mono">本地目录 {String(ex.folder)}</span>}
          </div>
        )}
      </div>

      <div className="panel">
        <h2>逐镜头素材（按剪辑顺序）</h2>
        {mat && mat.clips.length === 0 && <div className="dim">还没有任何镜头成片。</div>}
        <div className="cards" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))' }}>
          {(mat?.clips || []).map((c) => (
            <div key={c.shot_id} className={`card ${c.clip ? '' : 'rejected'}`}>
              <div className="head">
                <b>{String(c.index).padStart(2, '0')} · {c.shot_id}</b>
                {c.duration_sec ? <Chip title="实际时长">{c.duration_sec}s</Chip> : <Chip kind="warn">无时长</Chip>}
              </div>
              {c.clip ? <Media asset={c.clip} alt={`${c.shot_id} 成片`} /> : <div className="dim" style={{ padding: 26, textAlign: 'center', background: '#0a121f', borderRadius: 8 }}>未出片</div>}
              <div className="small muted" style={{ overflowWrap: 'anywhere' }}>{c.dialogue || '（无台词）'}</div>
              {c.clip && <span className="hint mono">{srcOf(c.clip).slice(0, 46)}…</span>}
            </div>
          ))}
        </div>
      </div>

      {data.story.final_video_url && (
        <div className="panel">
          <h2>整片</h2>
          <div style={{ maxWidth: 420 }}>
            <video src={data.story.final_video_url} controls style={{ width: '100%', borderRadius: 10, background: '#05090f' }} />
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <a href={data.story.final_video_url} target="_blank" rel="noreferrer">↗ 打开整片</a>
            <span className="hint">整片是快速预览用的拼接版，正式剪辑请用上面逐镜头素材在剪映里做。</span>
          </div>
        </div>
      )}

      {data.story.error && <Prompt label="最后一次错误" text={data.story.error} />}

      <div className="panel">
        <h2>状态</h2>
        <div className="kv">
          <b>阶段</b><span>{data.story.stage}（{cn(data.story.status)}）</span>
          <b>镜头</b><span>{data.shots.length} 个，其中 {data.story.counts.speaking} 个口播</span>
          <b>任务包</b><span>{data.talk_tasks.length} 个 · DONE {data.talk_tasks.filter((t) => t.status === 'DONE').length} · SKIPPED {data.talk_tasks.filter((t) => t.status === 'SKIPPED').length}</span>
        </div>
      </div>
    </>
  );
}
