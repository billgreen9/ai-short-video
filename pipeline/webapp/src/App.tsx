import { useCallback, useEffect, useState, type ComponentType } from 'react';
import { api, ApiError, type QueueView, type Skeleton, type StageView, type Story } from './api';
import { Chip, Confirm, Toaster, cn, notify, statusKind, useAutoReload, type RunFn, type ViewProps } from './ui';
import Entry from './views/Entry';
import Script from './views/Script';
import Assets from './views/Assets';
import Canvas from './views/Canvas';
import Deliver from './views/Deliver';

const VIEW_BY_STAGE: Record<string, ComponentType<ViewProps>> = {
  DRAFT: Entry,
  SCRIPT: Script,
  ASSETS: Assets,
  CANVAS: Canvas,
  // 旧故事可能还停在已废弃阶段，统一落到画布
  COMPOSITION: Canvas,
  TALKING: Canvas,
  MATERIALS: Deliver,
  DONE: Deliver,
};

const GROUP_CN: Record<string, string> = { text: '文本', image: '图片', audio: '配音', video: '视频' };

export default function App() {
  const qs = new URLSearchParams(window.location.search);
  const qStory = Number(qs.get('story') || 0) || null;
  const qStage = qs.get('stage');

  const run = useCallback<RunFn>(async (fn, ok) => {
    try {
      const r = await fn();
      if (ok) notify(ok);
      return r;
    } catch (e) {
      notify(e instanceof ApiError ? e.message : String(e), 'err');
      return undefined;
    }
  }, []);

  const [skeleton, setSkeleton] = useState<Skeleton | null>(null);
  const [stories, setStories] = useState<Story[]>([]);
  const [queue, setQueue] = useState<QueueView['by_group']>({});
  const [storyId, setStoryId] = useState<number | null>(qStory);
  const [data, setData] = useState<StageView | null>(null);
  const [viewStage, setViewStage] = useState(qStage || 'DRAFT');
  const [forced, setForced] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.skeleton().then(setSkeleton).catch((e) => notify(String(e?.message || e), 'err'));
  }, []);

  const reloadStories = useCallback(async () => {
    const r = await api.stories().catch(() => null);
    if (r) {
      setStories(r.stories);
      setQueue(r.queue);
      setStoryId((cur) => cur ?? r.stories[0]?.id ?? null);
    }
  }, []);
  useEffect(() => { reloadStories(); }, [reloadStories]);

  const reloadStage = useCallback(async () => {
    if (!storyId) { setData(null); return; }
    const r = await api.stage(storyId).catch(() => null);
    if (r) {
      setData(r);
      setViewStage((cur) => (cur === 'DRAFT' || !cur ? r.story.stage : cur));
    }
  }, [storyId]);
  useEffect(() => { reloadStage(); }, [reloadStage]);

  const story = data?.story;
  const hasWork = !!data?.jobs.some((j) => j.status === 'RUNNING' || j.status === 'QUEUED');
  useAutoReload(hasWork, 3500, reloadStage);
  useAutoReload(true, 9000, reloadStories);

  const View = VIEW_BY_STAGE[viewStage] ?? Entry;
  const label = (st: string) => skeleton?.labels?.[st] || st;

  const refreshAll = useCallback(() => { reloadStage(); reloadStories(); }, [reloadStage, reloadStories]);

  async function advance(force: boolean) {
    if (!story) return;
    setBusy(true);
    const res = await run(() => api.advance(story.id, force));
    setBusy(false);
    if (res) {
      notify(`已进入「${label(res.stage)}」阶段` + (res.jobs.length ? `，${res.jobs.length} 个任务已排队` : '（产物已齐，未重复排队）'));
      refreshAll();
    }
  }

  function clickAdvance() {
    if (!story || !story.next_stage) return;
    if (!story.gate.ok) { setForced(story.gate.blockers); return; }
    advance(false);
  }

  const currentIdx = skeleton?.order.indexOf(story?.stage || '') ?? -1;
  const viewingIdx = skeleton?.order.indexOf(viewStage) ?? 0;
  const queueIdle = !Object.values(queue).some((st) => Object.values(st).some((n) => n > 0));

  return (
    <div className="shell">
      <Toaster />
      {forced && story?.next_stage && (
        <Confirm
          title="闸门还没过，确认要强行推进？"
          lines={forced}
          confirmText={`带着问题推进到「${label(story.next_stage)}」`}
          onCancel={() => setForced(null)}
          onOk={() => { setForced(null); advance(true); }}
        />
      )}
      <header className="topbar">
        <h1>故事视频工作台</h1>
        {story && (
          <>
            <span className="mono dim">#{story.id}</span>
            <b style={{ maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{story.title || '未命名'}</b>
            <Chip kind={statusKind(story.status)} title={`status=${story.status}`}>{cn(story.status)}</Chip>
            <Chip>{story.stage_label}</Chip>
            <Chip title="唯一尺寸旋钮：成片目标尺寸，其余阶段尺寸由它反推">{story.video_target}</Chip>
            <Chip title="characters / scenes / shots / 有台词镜头">
              角色 {story.counts.characters} · 场景 {story.counts.scenes} · 镜头 {story.counts.shots} · 口播 {story.counts.speaking}
            </Chip>
          </>
        )}
        <span className="spacer" />
        {story && (
          <>
            <button className="ghost" title="回到上一阶段重做，已通过的素材不会被删" onClick={() => run(() => api.regress(story.id), '已回退一个阶段').then(refreshAll)}>↩ 回退</button>
            <button className="ghost danger" title="取消本故事所有排队/执行中的任务" disabled={busy} onClick={() => run(() => api.cancel(story.id), '已取消排队中的任务').then(refreshAll)}>✕ 取消任务</button>
            <button
              className="primary"
              disabled={!story.next_stage || busy}
              title={story.gate.ok ? '人工确认本阶段完成，进入下一阶段并入队其任务' : `还差：${story.gate.blockers.join('；')}`}
              onClick={clickAdvance}
            >
              {story.next_stage ? `确认推进 → ${label(story.next_stage)}` : '已到最终阶段'}
            </button>
          </>
        )}
      </header>

      <div className="body">
        <aside className="side">
          <button className="primary" style={{ width: '100%', marginBottom: 10 }} onClick={() => { setStoryId(null); setData(null); setViewStage('DRAFT'); }}>＋ 新建故事</button>
          {stories.map((s) => (
            <div key={s.id} className={`story-item ${s.id === storyId ? 'active' : ''}`} onClick={() => setStoryId(s.id)}>
              <div className="t">{s.title || `故事 #${s.id}`}</div>
              <div className="m">
                <Chip kind={statusKind(s.status)}>{cn(s.status)}</Chip>
                <span>{s.stage_label}</span>
                <span className="mono">{s.video_target}</span>
              </div>
            </div>
          ))}
          <div className="panel" style={{ marginTop: 14 }}>
            <h2>串行队列</h2>
            <div className="row small" style={{ gap: 6 }}>
              {queueIdle && <span className="dim">队列空闲</span>}
              {Object.entries(queue).map(([g, st]) => (
                <Chip key={g} kind={st.RUNNING ? 'run' : st.QUEUED ? 'warn' : ''} title={JSON.stringify(st)}>
                  {GROUP_CN[g] || g} {Object.values(st).reduce((a, b) => a + b, 0)}
                </Chip>
              ))}
            </div>
            {data && (
              <div className="joblist" style={{ marginTop: 10 }}>
                {data.jobs.length === 0 && <div className="dim small">本阶段暂无任务</div>}
                {data.jobs.slice(0, 40).map((j) => (
                  <div key={j.id} className="job" title={j.error || JSON.stringify(j.result)}>
                    <Chip kind={statusKind(j.status)}>{cn(j.status)}</Chip>
                    <span className="mono">{j.kind}</span>
                    <span className="who">{j.ref_id ? `#${j.ref_id}` : ''}</span>
                    <span style={{ flex: 1 }} />
                    {j.priority === 0 && <Chip kind="warn" title="人工重生成，插队优先执行">插队</Chip>}
                    <span className="dim mono">{j.attempts}/{j.max_attempts}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>

        <main className="main">
          <div className="steps">
            {(skeleton?.order || ['DRAFT', 'SCRIPT', 'ASSETS', 'CANVAS', 'MATERIALS', 'DONE']).map((st, i) => (
              <div
                key={st}
                className={`step ${i < currentIdx ? 'done' : ''} ${i === currentIdx ? 'current' : ''} ${viewStage === st ? 'viewing' : ''}`}
                title={i === currentIdx ? '当前阶段' : i < currentIdx ? '已确认过的阶段，可回看订正' : '还没到达的阶段（可先看要做的事）'}
                onClick={() => setViewStage(st)}
              >
                <span className="n">{i < currentIdx ? '✓ 已完成' : i === currentIdx ? '● 进行中' : `${i + 1} 待做`}</span>
                <span className="l">{label(st)}</span>
              </div>
            ))}
          </div>

          {story && !story.gate.ok && viewingIdx === currentIdx && story.next_stage && (
            <div className="blockers" style={{ marginBottom: 14 }}>
              <b className="muted">本阶段还差这些才能推进：</b>
              <ul>{story.gate.blockers.map((b, i) => <li key={i}>{b}</li>)}</ul>
              <div className="hint">校验只提示不硬拦：仍可用「确认推进」在弹窗里强制带上问题进入下一阶段，但下游会照这些缺口继续跑。</div>
            </div>
          )}

          {!data || !story ? (
            <Entry
              data={{ story: EMPTY_STORY, jobs: [], characters: [], scenes: [], shots: [], talk_tasks: [] }}
              skeleton={skeleton ?? EMPTY_SKELETON}
              run={run}
              reload={refreshAll}
              created={setStoryId}
            />
          ) : (
            <View data={data} skeleton={skeleton ?? EMPTY_SKELETON} run={run} reload={refreshAll} created={setStoryId} />
          )}
        </main>
      </div>
    </div>
  );
}

const EMPTY_STORY: Story = {
  id: 0, title: '', raw_text: '', status: 'DRAFT', stage: 'DRAFT', stage_label: '录入原文', next_stage: 'SCRIPT',
  video_target: '360x640', final_video_url: null, error: null, config: {},
  gate: { stage: 'DRAFT', ok: false, blockers: ['还没有录入故事原文'], detail: {} },
  counts: { characters: 0, scenes: 0, shots: 0, speaking: 0 },
};
const EMPTY_SKELETON: Skeleton = {
  order: ['DRAFT', 'SCRIPT', 'ASSETS', 'CANVAS', 'MATERIALS', 'DONE'],
  labels: { DRAFT: '录入原文', SCRIPT: '分镜确认', ASSETS: '角色/场景图', CANVAS: '画布', MATERIALS: '素材交付', DONE: '已完成' },
  groups: ['text', 'image', 'audio', 'video'], job_kinds: [], sizes: {},
  video_target: '360x640', review_enabled: true,
};
