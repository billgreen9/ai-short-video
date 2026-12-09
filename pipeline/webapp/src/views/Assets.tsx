import { useState, type ReactNode } from 'react';
import { api, type Asset, type Character, type Job, type PromptKind, type Scene } from '../api';
import { Chip, Media, Prompt, PromptEditor, Regen, ReviewBar, Versions, cn, statusKind } from '../ui';
import type { ViewProps } from '../ui';
import VoicePicker from '../components/VoicePicker';

function AiReview({ asset }: { asset: Asset | null }) {
  const r = asset?.review;
  if (!r) return null;
  return (
    <div className="kv" style={{ gridTemplateColumns: '62px 1fr' }}>
      <b>AI 评分</b>
      <span>
        <Chip kind={r.passed ? 'ok' : 'err'} title={`reviewer=${r.reviewer_model || '-'}`}>{r.score ?? (r.passed ? '通过' : '不通过')}</Chip>
        {r.issues?.slice(0, 3).map((i, k) => <div key={k} className="small muted">· {i.type}：{i.description}</div>)}
        {r.repair_suggestion?.length > 0 && <div className="small muted">建议：{r.repair_suggestion.join('；')}</div>}
      </span>
    </div>
  );
}

/** 角色图 / 场景图两步共用一个视图，按当前阶段只显示对应的那一类。 */
export default function Assets({ data, skeleton, run, reload, viewing }: ViewProps) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const active = (t: string) => data.jobs.some((j) => j.kind === t && (j.status === 'RUNNING' || j.status === 'QUEUED'));
  const stage = viewing && ['ROLES', 'SCENES'].includes(viewing) ? viewing : data.story.stage;
  const showRoles = stage !== 'SCENES';
  const showScenes = stage !== 'ROLES';
  const queuedImg = data.jobs.filter((j) => j.status === 'QUEUED' && ['CHARACTER', 'SCENE', 'CHARACTER_ONE', 'SCENE_ONE'].includes(j.kind));
  const jobWho = (j: Job) => {
    if (j.kind.startsWith('CHARACTER')) {
      const c = data.characters.find((x) => String(x.id) === j.ref_id);
      return c ? c.char_id : j.ref_id ? `#${j.ref_id}` : '全部角色';
    }
    const s = data.scenes.find((x) => String(x.id) === j.ref_id);
    return s ? s.scene_id : j.ref_id ? `#${j.ref_id}` : '全部场景';
  };
  async function cancelQueued(jobId: number) {
    if (await run(() => api.cancelJob(jobId), '已取消排队中的出图任务')) reload();
  }

  async function review(a: Asset, passed: boolean, note: string) {
    setBusyId(`r${a.id}`);
    if (await run(() => api.reviewAsset(a.id, passed, note), passed ? '已确认通过' : '已退回，重生成时带上备注')) reload();
    setBusyId(null);
  }
  async function use(a: Asset) {
    if (await run(() => api.useAsset(a.id), `已选为当前版本 v${a.version}`)) reload();
  }
  async function regenChar(c: Character, note: string) {
    setBusyId(`c${c.id}`);
    if (await run(() => api.regenCharacter(c.id, note || undefined), `${c.char_id} 重出图已排队（插队）`)) reload();
    setBusyId(null);
  }
  async function regenScene(s: Scene, note: string) {
    setBusyId(`s${s.id}`);
    if (await run(() => api.regenScene(s.id, note || undefined), `${s.scene_id} 重出图已排队（插队）`)) reload();
    setBusyId(null);
  }
  async function genPrompt(kind: PromptKind, id: number, meta: string) {
    setBusyId(`p${kind}${id}`);
    const r = await run(() => api.genPrompt(kind, id, meta), '提示词已重新生成，确认后点「重出」生成新图');
    setBusyId(null);
    if (r) reload();
  }
  async function translatePrompt(kind: PromptKind, id: number, payload: { meta?: string; zh: string }) {
    setBusyId(`p${kind}${id}`);
    const r = await run(() => api.translatePrompt(kind, id, payload), '中文已翻译成英文并保存，确认后点「重出」生成新图');
    setBusyId(null);
    if (r) reload();
  }
  async function optimizePrompt(kind: PromptKind, id: number, payload: { meta: string; zh: string; en: string }) {
    setBusyId(`p${kind}${id}`);
    const r = await run(() => api.optimizePrompt(kind, id, payload), '优化稿已填入输入框（未保存，确认后点「保存提示词」）');
    setBusyId(null);
    return r ? { zh: r.zh, en: r.en } : undefined;
  }

  const card = (
    key: string,
    kind: PromptKind,
    id: number,
    title: string,
    sub: string,
    status: string,
    asset: Asset | null,
    versions: Asset[],
    promptData: { meta?: string; zh?: string; en?: string },
    regen: (note: string) => void,
    extra?: ReactNode,
    regenHint?: string,
  ) => (
    <div key={key} className={`card ${asset?.review_status === 'APPROVED' ? 'approved' : asset?.review_status === 'REJECTED' ? 'rejected' : ''}`}>
      <div className="head">
        <b>{title}</b>
        <Chip className="mono" title="业务编号">{sub}</Chip>
        <Chip kind={statusKind(status)}>{cn(status)}</Chip>
        {asset && <Chip kind={statusKind(asset.review_status)} title="人工确认状态">{cn(asset.review_status)}</Chip>}
      </div>
      <div className="imgwrap"><Media asset={asset} alt={title} /></div>
      {versions.length > 1 && <Versions items={versions} currentId={asset?.id} onUse={use} />}
      {asset && (
        <>
          <div className="kv">
            <b>模型</b><span className="mono small">{asset.model_name || '—'}{asset.model_params?.size ? ` · ${String(asset.model_params.size)}` : ''}</span>
          </div>
          <AiReview asset={asset} />
          <Prompt label={`第 ${asset.version} 版实际提示词`} text={asset.prompt || ''} />
          {asset.repair_prompt && <Prompt label="修复提示词" text={asset.repair_prompt} />}
        </>
      )}
      <PromptEditor
        data={promptData}
        busy={busyId === `p${kind}${id}`}
        onGenerate={(meta) => genPrompt(kind, id, meta)}
        onTranslate={(payload) => translatePrompt(kind, id, payload)}
        onOptimize={(payload) => optimizePrompt(kind, id, payload)}
        onSave={(patch) => {
          setBusyId(`p${kind}${id}`);
          run(() => api.savePrompt(kind, id, patch), '提示词已保存，点「重出」按新提示词生成')
            .then(() => { setBusyId(null); reload(); });
        }}
      />
      {extra}
      <ReviewBar asset={asset} busy={busyId === `r${asset?.id}`} onReview={(p, n) => review(asset!, p, n)} />
      <Regen
        placeholder={regenHint || '重出要求（留空按当前提示词重来）'}
        busy={busyId === key || active(kind === 'character' ? 'CHARACTER' : 'SCENE')}
        onGo={regen}
      />
    </div>
  );

  return (
    <>
      <div className="panel">
        <h2>
          出图队列
          {active('CHARACTER') && <Chip kind="run">角色图排队/执行中</Chip>}
          {active('SCENE') && <Chip kind="run">场景图排队/执行中</Chip>}
          {!active('CHARACTER') && !active('SCENE') && <Chip kind="ok">图片组空闲</Chip>}
        </h2>
        <div className="hint">
          本机同一时刻只出一张图（{skeleton.sizes.character || '—'} 角色 / {skeleton.sizes.scene || '—'} 场景），多张会按队列串行。
          每一步都要人工点「通过」：先确认提示词（可改元提示词重新生成、也可直接改中英文），再点「重出」按新提示词生成；
          退回时写的备注会进下一次提示词。排队中的任务可在下方直接取消（执行中/已完成的不受影响）。
        </div>
        {queuedImg.length > 0 && (
          <div className="joblist" style={{ marginTop: 10 }}>
            {queuedImg.map((j) => (
              <div key={j.id} className="job">
                <Chip kind="warn">排队中</Chip>
                <span className="mono">{j.kind.startsWith('CHARACTER') ? '角色图' : '场景图'}</span>
                <span className="who">{jobWho(j)}</span>
                <span style={{ flex: 1 }} />
                <button
                  className="ghost"
                  style={{ fontSize: 11, padding: '2px 8px' }}
                  title="从队列撤销这次出图；已生成的版本不受影响"
                  onClick={() => cancelQueued(j.id)}
                >
                  ✕ 取消
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {showRoles && (
        <div className="panel">
          <h2>角色定妆图（{data.characters.length}）</h2>
          {data.characters.length === 0 && <div className="dim">回 ② 等拆分镜完成。</div>}
          <div className="cards">
            {data.characters.map((c) =>
              card(
                `c${c.id}`,
                'character',
                c.id,
                c.name || c.char_id,
                c.char_id,
                c.status,
                c.current_asset,
                c.versions,
                c.portrait_prompt || {},
                (note) => regenChar(c, note),
                <div className="kv">
                  <b>特征</b><span>{[c.age, c.face, c.hairstyle, c.outfit, c.body].filter(Boolean).join(' / ') || '—'}</span>
                  <b>性格</b><span>{c.personality || '—'}</span>
                  <VoicePicker
                    character={c}
                    onVoiceChange={async (newVoice) => {
                      setBusyId(`c${c.id}`);
                      if (await run(() => api.editCharacter(c.id, { voice: newVoice }), '配音已更新')) reload();
                      setBusyId(null);
                    }}
                  />
                </div>,
                '例如：脸再圆一点 / 围裙换成红色 / 半身构图留出胸部',
              ))}
          </div>
        </div>
      )}

      {showScenes && (
        <div className="panel">
          <h2>场景空镜图（{data.scenes.length}）</h2>
          {data.scenes.length === 0 && <div className="dim">还没有场景图。</div>}
          <div className="cards">
            {data.scenes.map((s) =>
              card(
                `s${s.id}`,
                'scene',
                s.id,
                s.name || s.scene_id,
                s.scene_id,
                s.status,
                s.current_asset,
                s.versions,
                s.background_prompt || {},
                (note) => regenScene(s, note),
                <div className="kv">
                  <b>结构</b><span>{s.structure || '—'}</span>
                  <b>光线</b><span>{s.lighting || '—'}</span>
                  <b>色调</b><span>{s.color || '—'}</span>
                </div>,
                '例如：视角再低一点 / 去掉右侧路人 / 正午硬光改傍晚暖光',
              ))}
          </div>
          <div className="hint" style={{ marginTop: 10 }}>
            场景图必须是无人物空镜，只作背景基准；下一步的融合图才会把角色放进这个场景。同一场景的所有镜头共用这一张底色。
          </div>
        </div>
      )}
    </>
  );
}
