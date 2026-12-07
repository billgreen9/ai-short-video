import { useEffect, useState } from 'react';
import { api } from '../api';
import { Chip, Confirm, Prompt, type ViewProps } from '../ui';

const TARGETS = ['360x640', '480x854'];
const SAMPLE = `菜市场瓜摊前，老板吆喝得响亮。小伙挑了个西瓜问："老板，你这瓜甜不甜？"
老板拍着胸脯："不甜不要钱！"
小伙说："那给我来个不甜的。"`;

export default function Entry({ data, skeleton, run, reload, created }: ViewProps) {
  const existing = data.story.id > 0;
  const [raw, setRaw] = useState(data.story.raw_text || '');
  const [title, setTitle] = useState(data.story.title || '');
  const [target, setTarget] = useState(data.story.video_target || skeleton.video_target);
  const [askRun, setAskRun] = useState(false);

  useEffect(() => {
    setRaw(data.story.raw_text || '');
    setTitle(data.story.title || '');
    setTarget(data.story.video_target || skeleton.video_target);
  }, [data.story.id, data.story.raw_text, data.story.title, data.story.video_target, skeleton.video_target]);

  // sizes 里还混着 long_side / cost 这类非尺寸项，只渲染真正的尺寸
  const allSizes = skeleton.sizes as Record<string, unknown>;
  const sizeRows = Object.entries(allSizes).filter(([, v]) => typeof v === 'string') as [string, string][];
  const cost = (allSizes.cost || {}) as Record<string, number>;
  const longSide = allSizes.long_side;

  async function save() {
    if (!existing) return;
    if (await run(() => api.editRaw(data.story.id, { raw_text: raw, title }), '原文已保存')) reload();
  }

  async function start() {
    if (!raw.trim()) return;
    if (existing) {
      if (await run(() => api.editRaw(data.story.id, { raw_text: raw, title }))) {
        if (await run(() => api.start(data.story.id))) reload();
      }
      return;
    }
    const r = await run(() => api.createStory(raw, title, target));
    if (r) {
      reload();
      created?.(r.id);
    }
  }

  /** 已有拆分结果时，重跑会删掉角色/场景/镜头行，先确认 */
  function startClick() {
    if (!raw.trim()) return;
    if (existing && (data.shots.length || data.characters.length || data.scenes.length)) {
      setAskRun(true);
      return;
    }
    void start();
  }

  const genAll: [number, string][] = [
    [data.characters.filter((c) => c.current_asset).length, '角色图'],
    [data.scenes.filter((s) => s.current_asset).length, '场景图'],
    [data.shots.filter((s) => s.current_asset).length, '融合图'],
    [data.shots.filter((s) => s.bust_asset).length, '胸像'],
    [data.shots.filter((s) => s.talk_asset).length, '口型视频'],
  ];
  const gen = genAll.filter(([n]) => n > 0);

  return (
    <>
      {askRun && (
        <Confirm
          title="重跑扩写 + 拆分镜会覆盖现有结果"
          lines={[
            `当前已有 ${data.characters.length} 个角色 / ${data.scenes.length} 个场景 / ${data.shots.length} 个镜头`,
            '这些行会被删除重建，你在 ② 做的台词/动作订正会全部丢失',
            ...(gen.length
              ? [`已出的 ${gen.map(([n, t]) => `${n} 张${t}`).join('、')} 会变成对不上号的孤儿版本，需要重新出图`]
              : []),
            '只想改个别台词/动作的话，去 ② 直接编辑，不用重跑',
          ]}
          confirmText="确认覆盖并重跑"
          onCancel={() => setAskRun(false)}
          onOk={() => { setAskRun(false); void start(); }}
        />
      )}
      <div className="panel">
        <h2>
          ① 故事原文
          {!existing && <Chip kind="warn">尚未创建任务</Chip>}
          <span className="spacer" style={{ flex: 1 }} />
          {data.story.next_stage && <Chip title="下一阶段">下一步：{skeleton.labels[data.story.next_stage] || data.story.next_stage}</Chip>}
        </h2>
        <div className="fields" style={{ gridTemplateColumns: '78px 1fr' }}>
          <span>标题</span>
          <input value={title} placeholder="留空则由扩写模型取名" onChange={(e) => setTitle(e.target.value)} />
          <span>目标尺寸</span>
          <span className="row" style={{ gap: 8 }}>
            <select value={target} style={{ width: 150 }} disabled={existing} title={existing ? '已创建的任务改尺寸会让已生成的素材比例不一致，请新建故事' : '成片目标尺寸，宽高都取 16 的倍数'} onChange={(e) => setTarget(e.target.value)}>
              {Array.from(new Set([...TARGETS, target])).map((t) => <option key={t} value={t}>{t} {t === '360x640' ? '（竖屏 9:16）' : '（竖屏 16:9 近似）'}</option>)}
            </select>
            {existing && <span className="hint">任务创建后尺寸锁定，改尺寸请新建故事</span>}
          </span>
        </div>
        <textarea
          value={raw}
          placeholder="把故事原文粘在这里（口语化、有对话最好，方便拆口播镜头）"
          style={{ marginTop: 10 }}
          onChange={(e) => setRaw(e.target.value)}
        />
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" disabled={!raw.trim()} title={existing ? '保存原文后重新排队扩写 + 拆分镜（已有结果会弹确认）' : '创建任务并排队扩写 + 拆分镜'} onClick={startClick}>
            {existing ? '💾 保存并重跑扩写/拆分' : '🚀 开始任务（进入队列）'}
          </button>
          {existing && <button className="ghost" title="只保存原文，不重跑模型" onClick={save}>仅保存</button>}
          {!raw.trim() && <button className="ghost sm" onClick={() => setRaw(SAMPLE)}>填一段示例原文</button>}
          <span className="hint">{raw.trim().length} 字</span>
        </div>
      </div>

      <div className="panel">
        <h2>尺寸反推表（只改上面一个旋钮）</h2>
        <div className="row small" style={{ gap: 6 }}>
          {sizeRows.length === 0 && <span className="dim">读不到配置</span>}
          {sizeRows.map(([k, v]) => (
            <Chip key={k} title={`${k} = ${v}`}>{cnSize(k)} {v}</Chip>
          ))}
        </div>
        <div className="hint" style={{ marginTop: 8 }}>
          本机出图很慢也很吃显存，所有阶段尺寸都按成片目标反推（最大边 {String(longSide ?? '—')}px，短边向上取 16 的倍数），
          胸像、口型视频沿用同一比例，回贴时只做一次缩放裁切。
          {Object.keys(cost).length > 0 && (
            <> 相对出图成本：{Object.entries(cost).map(([k, v]) => `${cnSize(k)}×${v}`).join(' · ')}（1.0 = 满幅）。</>
          )}
        </div>
      </div>

      <div className="panel">
        <h2>这个阶段会发生什么</h2>
        <ol className="muted small" style={{ paddingLeft: 20, lineHeight: 2, margin: 0 }}>
          <li>文本组串行跑「扩写」→「拆分镜」，多故事按入队顺序排队，不会并发挤爆本地模型。</li>
          <li>扩写结果落在剧本里；拆分镜产出角色、场景、镜头三张表。</li>
          <li>跑完后到「② 拆分镜确认」逐条订正——改字段比重跑 LLM 快得多。</li>
        </ol>
        {data.story.error && <Prompt label="上次错误" text={data.story.error} />}
      </div>
    </>
  );
}

function cnSize(k: string) {
  return ({ video: '成片', fusion: '融合图', scene: '场景图', character: '角色图', bust: '胸像', talking: '口型视频' } as Record<string, string>)[k] || k;
}
