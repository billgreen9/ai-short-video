import { useCallback, useEffect, useState } from 'react';
import { api, srcOf, type CanvasNode, type CanvasView } from '../api';
import { Chip, Prompt, cn, notify, statusKind, useAutoReload, type ViewProps } from '../ui';

const LIVE = ['QUEUED', 'RUNNING', 'PROMPT_QUEUED'];
const TALK_DONE = ['DONE', 'FAILED', 'SKIPPED'];

function nodeTitle(node: CanvasNode): string {
  if (node.kind === 'VIDEO') return `口型 #${node.talk?.sequence ?? '?'}`;
  if (node.group_tag) return node.group_tag;
  const first = node.shots[0];
  return first ? `镜头 #${first.sequence}（独立）` : `节点 ${node.id}`;
}

/** 画布阶段：图片生成/选版都在原画布（editor）独立窗口完成，这里只做摘要与口型节点。 */
export default function Canvas({ data, run }: ViewProps) {
  const storyId = data.story.id;
  const speakers = Object.fromEntries(data.characters.map((c) => [c.char_id, c.name || c.char_id]));

  const [view, setView] = useState<CanvasView | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const v = await api.canvas(storyId).catch(() => null);
    if (v) setView(v);
  }, [storyId]);
  useEffect(() => { load(); }, [load]);

  const live = !!view && (
    view.nodes.some((n) => LIVE.includes(n.status))
    || view.nodes.some((n) => n.talk && !TALK_DONE.includes(n.talk.status))
  );
  useAutoReload(live, 3000, load);

  function openEditor() {
    if (!view?.editor.url) {
      notify('画布还没创建好，先点「同步画布」', 'err');
      return;
    }
    window.open(view.editor.url, '_blank', 'noopener');
  }

  async function syncCanvas() {
    setBusy(true);
    await run(() => api.syncCanvas(storyId), '已同步：原画布选中的图片已回流');
    setBusy(false);
    load();
  }

  async function makeTalk(node: CanvasNode, shotId: number) {
    await run(
      () => api.createTalkNode(node.id, shotId),
      '口型任务已创建，稍后到数字人工作台确认裁剪',
    );
    load();
  }

  async function retryVideo(node: CanvasNode) {
    await run(() => api.retryNode(node.id), '已重新提交口型任务');
    load();
  }

  async function deleteVideo(node: CanvasNode) {
    if (!window.confirm('删除这个口型视频节点？（已生成的成片文件不会删）')) return;
    await run(() => api.deleteNode(node.id), '已删除口型节点');
    load();
  }

  if (!view) return <div className="dim" style={{ padding: 24 }}>加载画布…</div>;

  const images = view.nodes.filter((n) => n.kind === 'IMAGE');
  const videos = view.nodes.filter((n) => n.kind === 'VIDEO');
  const videoByShot = new Map(
    videos.filter((v) => v.shot_id != null).map((v) => [v.shot_id as number, v]),
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="panel" style={{ padding: '10px 14px' }}>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <b style={{ fontSize: 14 }}>画布</b>
          <Chip
            kind={view.stats.image_nodes > 0 && view.stats.image_adopted >= view.stats.image_nodes ? 'ok' : 'warn'}
            title="原画布里选中（或最新成功）的图片会自动回流为采用图"
          >
            图片 {view.stats.image_adopted}/{view.stats.image_nodes} 已采用
          </Chip>
          <Chip kind={view.stats.video_nodes > 0 && view.stats.video_done >= view.stats.video_nodes ? 'ok' : ''}>
            口型 {view.stats.video_done}/{view.stats.video_nodes} 完成
          </Chip>
          <Chip>{view.size}</Chip>
          <span className="spacer" />
          <button
            className="ghost"
            disabled={busy}
            title="重新对齐分镜组节点，并把原画布选中的图片回流为采用图"
            onClick={syncCanvas}
          >⟳ 同步画布</button>
          <button
            className="primary"
            disabled={!view.editor.url}
            title={view.editor.url
              ? '在新窗口打开这张故事画布：生成图片、挑选版本、删除版本都在那里'
              : '画布还没创建，先点「同步画布」'}
            onClick={openEditor}
          >🖼 打开画布 ↗</button>
        </div>
        <div className="dim small" style={{ marginTop: 6 }}>
          生成、选版本、删版本都在原画布窗口完成；回到这里会自动把选中的图片回流为采用图，口型视频以采用图为原图生成。
        </div>
      </div>

      {images.length === 0 ? (
        <div className="panel" style={{ padding: 18 }}>
          <div className="dim">画布还没初始化：上一阶段确认推进后会自动按分镜组建节点。</div>
        </div>
      ) : (
        <div className="cv-cards">
          {images.map((node) => {
            const adopted = node.status === 'READY' && node.current_asset != null;
            return (
              <div className="cv-card" key={node.id}>
                <div className="cv-card-head">
                  <b title={nodeTitle(node)}>{nodeTitle(node)}</b>
                  <Chip kind={adopted ? 'ok' : statusKind(node.status)}>
                    {adopted ? '已采用' : cn(node.status)}
                  </Chip>
                </div>
                <div
                  className="cv-card-media"
                  onClick={openEditor}
                  title={view.editor.url ? '到原画布生成 / 选版' : undefined}
                >
                  {node.current_asset ? (
                    <img src={srcOf(node.current_asset)} alt={nodeTitle(node)} loading="lazy" />
                  ) : (
                    <div className="cv-card-empty">
                      <div>还没在原画布生成或选中图片</div>
                      <button className="ghost sm" disabled={!view.editor.url} onClick={openEditor}>去画布生成 ↗</button>
                    </div>
                  )}
                </div>
                {node.refs.length > 0 && (
                  <div className="cv-refs">
                    {node.refs.map((r) => (
                      <div className="cv-ref" key={r.asset_id} title={`参考：${r.label}`}>
                        {r.url ? <img src={r.url} alt={r.label} loading="lazy" /> : <div className="cv-ref-missing" />}
                        <span>{r.label}</span>
                      </div>
                    ))}
                  </div>
                )}
                <Prompt label="提示词" text={node.prompt_zh || node.prompt} />
                {node.shots.filter((s) => s.needs_talking).map((s) => {
                  const video = videoByShot.get(s.id);
                  const talk = video?.talk ?? null;
                  return (
                    <div className="cv-shot-row" key={s.id}>
                      <span className="who">#{s.sequence} {speakers[s.speaker_id || ''] || s.speaker_id || ''}</span>
                      <span className="line" title={s.dialogue}>{s.dialogue}</span>
                      {talk ? (
                        <>
                          <Chip kind={statusKind(talk.status)}>{cn(talk.status)}</Chip>
                          {talk.workbench_url && (
                            <button
                              className="ghost sm"
                              title="去数字人工作台确认裁剪 / 查看进度"
                              onClick={() => window.open(talk.workbench_url, '_blank', 'noopener')}
                            >工作台 ↗</button>
                          )}
                          {video?.clip_asset && (
                            <button
                              className="ghost sm"
                              title="查看数字人回来的成片"
                              onClick={() => window.open(srcOf(video.clip_asset), '_blank', 'noopener')}
                            >看成片 ↗</button>
                          )}
                          {video && <button className="ghost sm" title="重新提交口型任务" onClick={() => retryVideo(video)}>重试</button>}
                          {video && <button className="ghost sm" title="删除这个口型节点" onClick={() => deleteVideo(video)}>删除</button>}
                        </>
                      ) : video ? (
                        <>
                          <Chip kind={statusKind(video.status)}>{cn(video.status)}</Chip>
                          <button className="ghost sm" title="重新提交口型任务" onClick={() => retryVideo(video)}>重试</button>
                        </>
                      ) : (
                        <button
                          className="ghost sm"
                          disabled={!adopted}
                          title={adopted ? '以采用的图片 + 这句配音生成口型视频（数字人侧裁剪确认）' : '先在原画布生成并选中这张分镜图'}
                          onClick={() => makeTalk(node, s.id)}
                        >＋口型</button>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
