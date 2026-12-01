import { useEffect, useRef, useState } from 'react';

import { useEditorStore } from '../store/editorStore';
import {
  IconArrowUp,
  IconAt,
  IconChatPlus,
  IconChevronDown,
  IconCollapse,
  IconCopy,
  IconPlus,
  IconThumbDown,
  IconThumbUp,
  IconTune,
  IconVideoBox,
  IconWand,
} from './icons';

interface Session {
  id: number;
  title: string;
}

const INITIAL_SESSIONS: Session[] = [
  { id: 1, title: '上传视频转译为3D迪士尼风格竖屏动画' },
  { id: 2, title: '分镜脚本整理' },
  { id: 3, title: '角色口吻统一' },
];

const SUGGESTS = [
  '把宝宝疑惑表情再强化，眉头皱得更明显',
  '将该节点视频时长调整到6秒，让台词节奏更从容',
  '给宝宝台词前加两秒歪头思考的停顿动作',
];

export function AiChatDrawer() {
  const aiOpen = useEditorStore((state) => state.aiOpen);
  const setAiOpen = useEditorStore((state) => state.setAiOpen);

  const [sessions, setSessions] = useState<Session[]>(INITIAL_SESSIONS);
  const [activeId, setActiveId] = useState(INITIAL_SESSIONS[0].id);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const active = sessions.find((session) => session.id === activeId) ?? sessions[0];

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [menuOpen]);

  const newSession = () => {
    const session = { id: Date.now(), title: `新对话 ${sessions.length + 1}` };
    setSessions((list) => [session, ...list]);
    setActiveId(session.id);
    setMenuOpen(false);
  };

  return (
    <aside className={`ai-drawer ${aiOpen ? 'is-open' : ''}`}>
      <header className="ai-head">
        <div className="ai-head-title" ref={menuRef}>
          <button className="ai-title" title="切换会话" onClick={() => setMenuOpen((v) => !v)}>
            <span>{active.title}</span>
            <IconChevronDown size={12} className="chip-chev" />
          </button>
          {menuOpen && (
            <div className="ai-session-menu">
              {sessions.map((session) => (
                <button
                  key={session.id}
                  className={session.id === activeId ? 'active' : ''}
                  onClick={() => {
                    setActiveId(session.id);
                    setMenuOpen(false);
                  }}
                >
                  {session.title}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="ai-head-actions">
          <button title="新建会话" onClick={newSession}>
            <IconChatPlus size={15} />
          </button>
          <button title="收起对话" onClick={() => setAiOpen(false)}>
            <IconCollapse size={14} />
          </button>
        </div>
      </header>

      <div className="ai-messages">
        {active.id === INITIAL_SESSIONS[0].id ? (
          <div className="ai-msg">
            <ul>
              <li>
                <strong>表演：</strong>
                宝宝盯着电视、眉头微皱、小脑袋歪向一侧，一脸想不通的疑惑不解（按你这次的要求，没用剧本里原来的“一脸不屑”）
              </li>
              <li>
                <strong>台词：</strong>
                「又不是被人抢了糖果，有什么好哭的。」3 岁奶音、带着疑惑语气、嘴型同步
              </li>
              <li>
                <strong>收尾：</strong>
                说完后宝宝仍困惑地眨眨眼，爸妈保持微笑坐两侧不动
              </li>
              <li>
                <strong>规格：</strong>
                Seedance 2.5、竖版 9:16、5 秒
              </li>
            </ul>
            <p>
              节点已就绪，点击生成即可。这条和“特写爸妈大笑”正好一问一答接上：宝宝糖果论 →
              爸妈笑翻。
            </p>
            <div className="ai-node-chip">
              <IconVideoBox size={12} />
              宝宝疑惑·糖果论
            </div>
            <div className="ai-feedback">
              <button title="复制">
                <IconCopy size={13} />
              </button>
              <button title="有帮助">
                <IconThumbUp size={13} />
              </button>
              <button title="没帮助">
                <IconThumbDown size={13} />
              </button>
              <span className="ai-fb-sep" />
              <span className="ai-fb-note">本次消耗 0 积分</span>
            </div>
            <div className="ai-suggests">
              {SUGGESTS.map((text) => (
                <button key={text}>
                  {text}
                  <span className="ai-suggest-arrow">→</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="ai-empty">描述你的想法，和 Agent 一起开始创作</div>
        )}
      </div>

      <footer className="ai-composer">
        <div className="ai-input-wrap">
          <textarea
            rows={3}
            placeholder='输入想法、剧本或上传参考，支持“/”使用技能，@ 添加主体，和 Agent 一起创作'
          />
          <div className="ai-bar">
            <button className="ai-tool" title="上传附件">
              <IconPlus size={15} />
            </button>
            <button className="ai-tool" title="生成设置">
              <IconTune size={15} />
            </button>
            <button className="ai-tool" title="使用技能">
              <IconWand size={15} />
            </button>
            <button className="ai-tool" title="添加主体">
              <IconAt size={15} />
            </button>
            <button className="ai-mode" title="切换生成模式">
              自动模式
              <IconChevronDown size={12} />
            </button>
            <button className="ai-send" title="发送">
              <IconArrowUp size={15} />
            </button>
          </div>
        </div>
      </footer>
    </aside>
  );
}
