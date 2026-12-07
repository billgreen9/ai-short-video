import { useState, type ReactNode } from 'react';
import { api, srcOf, type Asset, type Character, type Scene } from '../api';
import { Chip, Media, Prompt, Regen, ReviewBar, Versions, cn, statusKind } from '../ui';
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

export default function Assets({ data, skeleton, run, reload }: ViewProps) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const active = (t: string) => data.jobs.some((j) => j.kind === t && (j.status === 'RUNNING' || j.status === 'QUEUED'));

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

  const card = (
    key: string,
    title: string,
    sub: string,
    status: string,
    asset: Asset | null,
    versions: Asset[],
    promptText: string,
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
          <Prompt label={`第 ${asset.version} 版提示词`} text={promptText || asset.prompt || ''} />
          {asset.repair_prompt && <Prompt label="修复提示词" text={asset.repair_prompt} />}
        </>
      )}
      {extra}
      <ReviewBar asset={asset} busy={busyId === `r${asset?.id}`} onReview={(p, n) => review(asset!, p, n)} />
      <Regen
        placeholder={regenHint || '重出要求（留空按原提示词重来）'}
        busy={busyId === key || active('CHARACTER') || active('SCENE')}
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
          本机同一时刻只出一张图（{skeleton.sizes.character || '—'} 角色 / {skeleton.sizes.scene || '—'} 场景），多张会按队列顺序串行，别连续猛点重出。
          每张图都必须人工点「通过」才算这一步确认完成，退回时写的备注会进下一次提示词。
        </div>
      </div>

      <div className="panel">
        <h2>角色定妆图（{data.characters.length}）</h2>
        {data.characters.length === 0 && <div className="dim">回 ② 等拆分镜完成。</div>}
        <div className="cards">
          {data.characters.map((c) =>
            card(
              `c${c.id}`,
              c.name || c.char_id,
              c.char_id,
              c.status,
              c.current_asset,
              c.versions,
              c.current_asset?.prompt || '',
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

      <div className="panel">
        <h2>场景背景图（{data.scenes.length}）</h2>
        {data.scenes.length === 0 && <div className="dim">还没有场景图。</div>}
        <div className="cards">
          {data.scenes.map((s) =>
            card(
              `s${s.id}`,
              s.name || s.scene_id,
              s.scene_id,
              s.status,
              s.current_asset,
              s.versions,
              s.current_asset?.prompt || '',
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
          场景图只作背景基准；④ 的融合图会把角色放进场景，同一场景的不同镜头共用同一张背景，保证画面接得上。
          当前版本地址：<span className="mono small">{srcOf(data.scenes[0]?.current_asset || null).slice(0, 60) || '—'}</span>
        </div>
      </div>
    </>
  );
}
