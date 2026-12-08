import type { Story } from '../api';

/** 旧应用的节点画布（无限画布），独立进程，开新标签进入 */
const CANVAS_URL = 'http://127.0.0.1:8010/editor/';

export default function Home({ recent, onEnter }: {
  recent: Story | null;
  onEnter: (stage: string | null) => void;
}) {
  return (
    <div className="landing">
      <div className="landing-inner">
        <header className="landing-hero">
          <h1>AI 短视频工作台</h1>
          <p>两条产线：故事视频把一步到位的流程全摆好，每步都能人工确认；无限画布自由连线，适合一个镜头一个镜头慢慢磨。</p>
        </header>
        <div className="landing-cards landing-cards-2">
          <div
            className="lp-card"
            role="button"
            tabIndex={0}
            onClick={() => onEnter(null)}
            onKeyDown={(e) => { if (e.key === 'Enter') onEnter(null); }}
          >
            <div className="lp-ico">🎬</div>
            <h3>故事视频</h3>
            <p>原文 → 分镜 → 角色 → 场景 → 融合图 → 口型 → 合成导出；每一步人工确认，不满意随时改提示词重出。</p>
            {recent && <span className="lp-sub">最近：{recent.title || `故事 #${recent.id}`} · {recent.stage_label}</span>}
            <span className="lp-link">进入故事视频 →</span>
          </div>
          <a className="lp-card" href={CANVAS_URL} target="_blank" rel="noreferrer">
            <div className="lp-ico">🎨</div>
            <h3>无限画布</h3>
            <p>节点式自由创作：flux 出图、火山配音、ffmpeg 合成，节点随意连线，不用按流水线走。</p>
            <span className="lp-link">进入画布 →</span>
          </a>
        </div>
        <footer className="landing-foot">
          <a href="/docs" target="_blank" rel="noreferrer">接口文档 /docs</a>
        </footer>
      </div>
    </div>
  );
}
