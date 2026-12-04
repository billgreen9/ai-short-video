interface IconProps {
  size?: number;
  className?: string;
}

const base = (size: number) => ({
  width: size,
  height: size,
  viewBox: '0 0 16 16',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.4,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
});

export function IconText({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M3.5 3.5h9M8 3.5v9" />
    </svg>
  );
}

export function IconImage({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.5" y="3" width="11" height="10" rx="2" />
      <circle cx="6" cy="6.5" r="1.1" />
      <path d="M3 11l3.2-3.2 2.3 2.3 1.7-1.7L13.5 12" />
    </svg>
  );
}

export function IconVideo({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.5" y="4" width="8" height="8" rx="1.6" />
      <path d="M10.5 7l3-1.7v5.4l-3-1.7z" />
    </svg>
  );
}

export function IconLayers({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M8 2.6l5.2 2.6L8 7.8 2.8 5.2 8 2.6z" />
      <path d="M2.8 8.2L8 10.8l5.2-2.6" />
      <path d="M2.8 11.2L8 13.8l5.2-2.6" />
    </svg>
  );
}

export function IconSettings({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <circle cx="8" cy="8" r="2.2" />
      <path d="M8 2.2v1.6M8 12.2v1.6M2.2 8h1.6M12.2 8h1.6M3.9 3.9l1.1 1.1M11 11l1.1 1.1M12.1 3.9L11 5M5 11l-1.1 1.1" />
    </svg>
  );
}

/** 扳手：全局生成设置 */
export function IconWrench({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M9.6 2.8a3.4 3.4 0 00-3.2 4.6L3 10.8a1.5 1.5 0 102.1 2.1l3.4-3.4a3.4 3.4 0 004.6-3.2c0-.4 0-.8-.1-1.2L11.4 6.7l-1.7-.4-.4-1.7 1.6-1.6c-.4-.1-.8-.2-1.3-.2z" />
    </svg>
  );
}

/** 停止：实心方块 */
export function IconStop({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="4.2" y="4.2" width="7.6" height="7.6" rx="1.4" fill="currentColor" stroke="none" />
    </svg>
  );
}

/** 重试：循环箭头 */
export function IconRetry({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M13 8a5 5 0 11-1.5-3.6" />
      <path d="M13.2 2.6v2.6h-2.6" />
    </svg>
  );
}

/** 收起：对角双箭头向内 */
export function IconCollapse({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M12.8 3.2L9.4 6.6" />
      <path d="M11.6 6.6H9.4V4.4" />
      <path d="M3.2 12.8l3.4-3.4" />
      <path d="M4.4 9.4H6.6V11.6" />
    </svg>
  );
}

/** 新建会话：气泡 + 加号 */
export function IconChatPlus({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M13.4 8.2a5.4 5.4 0 01-5.4 5.4H4.4L2.6 14.6V7.2a5.4 5.4 0 015.4-5.4c1 0 1.9.2 2.7.7" />
      <path d="M12.2 2.2v4.2M10.1 4.3h4.2" />
    </svg>
  );
}

export function IconThumbUp({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M5.4 7.2l2.4-4.5c1 0 1.7.7 1.7 1.7v2.1h2.9c.9 0 1.5.8 1.3 1.6l-.8 3.9a1.6 1.6 0 01-1.6 1.3H5.4M5.4 7.2v6.1M5.4 7.2H2.8v6.1h2.6" />
    </svg>
  );
}

export function IconThumbDown({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <g transform="rotate(180 8 8)">
        <path d="M5.4 7.2l2.4-4.5c1 0 1.7.7 1.7 1.7v2.1h2.9c.9 0 1.5.8 1.3 1.6l-.8 3.9a1.6 1.6 0 01-1.6 1.3H5.4M5.4 7.2v6.1M5.4 7.2H2.8v6.1h2.6" />
      </g>
    </svg>
  );
}

/** 参数设置：滑杆 */
export function IconTune({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M2.8 4.6h4M10.6 4.6h2.6" />
      <circle cx="8.6" cy="4.6" r="1.5" />
      <path d="M2.8 11.4h1.4M7 11.4h6.2" />
      <circle cx="5.8" cy="11.4" r="1.5" />
    </svg>
  );
}

/** 技能：魔法棒 + 星光 */
export function IconWand({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M3 13l7-7" />
      <path d="M11.2 3l.5 1.3 1.3.5-1.3.5-.5 1.3-.5-1.3-1.3-.5 1.3-.5.5-1.3z" />
      <path d="M12.9 8.8l.3.8.8.3-.8.3-.3.8-.3-.8-.8-.3.8-.3.3-.8z" />
    </svg>
  );
}

/** 添加主体：@ */
export function IconAt({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <circle cx="8" cy="8" r="2.1" />
      <path d="M10.1 8v1.1a1.6 1.6 0 003.2 0V8a5.3 5.3 0 10-2 4.2" />
    </svg>
  );
}

/** 多选：三行对勾 + 横线清单 */
export function IconChecks({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M2.6 4l1.1 1.2L6 2.8" />
      <path d="M2.6 8l1.1 1.2L6 6.8" />
      <path d="M2.6 12l1.1 1.2L6 10.8" />
      <path d="M8.2 4h5.2M8.2 8h5.2M8.2 12h5.2" />
    </svg>
  );
}

export function IconDownload({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M8 3v7.5M4.9 7.4L8 10.5l3.1-3.1" />
      <path d="M2.8 11.4v1.1a1.2 1.2 0 001.2 1.2h8a1.2 1.2 0 001.2-1.2v-1.1" />
    </svg>
  );
}

export function IconUpload({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M8 10.5V3.5M5.2 6.2L8 3.4l2.8 2.8" />
      <path d="M2.8 10.5v1.4a1.2 1.2 0 001.2 1.2h8a1.2 1.2 0 001.2-1.2v-1.4" />
    </svg>
  );
}

export function IconSearch({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <circle cx="7" cy="7" r="4" />
      <path d="M10.2 10.2L13 13" />
    </svg>
  );
}

export function IconHistory({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M2.6 8a5.4 5.4 0 105.4-5.4A5.4 5.4 0 003.4 5" />
      <path d="M2.4 2.6V5h2.4" />
      <path d="M8 5.4V8l1.9 1.2" />
    </svg>
  );
}

export function IconChevronDown({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M4.5 6.5L8 10l3.5-3.5" />
    </svg>
  );
}

export function IconPlus({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M8 3.5v9M3.5 8h9" />
    </svg>
  );
}

export function IconArrowUp({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M8 13V3.5" />
      <path d="M4.6 6.4L8 3l3.4 3.4" />
    </svg>
  );
}

export function IconMinus({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M3.5 8h9" />
    </svg>
  );
}

export function IconExpand({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M6 3H3v3M10 3h3v3M6 13H3v-3M10 13h3v-3" />
    </svg>
  );
}

export function IconSpark({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M8 2.5l1.2 3.1L12.3 6.8 9.2 8 8 11.1 6.8 8 3.7 6.8l3.1-1.2L8 2.5z" />
      <path d="M12.4 11.2l.5 1.3 1.3.5-1.3.5-.5 1.3-.5-1.3-1.3-.5 1.3-.5.5-1.3z" />
    </svg>
  );
}

export function IconFilter({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M2.8 4h10.4M4.8 8h6.4M6.6 12h2.8" />
    </svg>
  );
}

export function IconGrid({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.6" y="2.6" width="4.4" height="4.4" rx="1" />
      <rect x="9" y="2.6" width="4.4" height="4.4" rx="1" />
      <rect x="2.6" y="9" width="4.4" height="4.4" rx="1" />
      <rect x="9" y="9" width="4.4" height="4.4" rx="1" />
    </svg>
  );
}

export function IconSort({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M4.5 3v10M4.5 13L2.8 11.2M4.5 13l1.7-1.8" />
      <path d="M9 4h4.2M9 8h3.2M9 12h2.2" />
    </svg>
  );
}

export function IconPlay({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M5.2 3.8l6.6 4.2-6.6 4.2z" />
    </svg>
  );
}

export function IconX({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" />
    </svg>
  );
}

export function IconShare({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <circle cx="11.6" cy="4.2" r="1.9" />
      <circle cx="4.4" cy="8" r="1.9" />
      <circle cx="11.6" cy="11.8" r="1.9" />
      <path d="M6.2 7.1l3.6-2M6.2 8.9l3.6 2" />
    </svg>
  );
}

export function IconMore({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <circle cx="3.6" cy="8" r="0.9" fill="currentColor" stroke="none" />
      <circle cx="8" cy="8" r="0.9" fill="currentColor" stroke="none" />
      <circle cx="12.4" cy="8" r="0.9" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function IconFolder({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M2.6 5.2a1.4 1.4 0 011.4-1.4h2l1.2 1.4h4.8a1.4 1.4 0 011.4 1.4v4.4a1.4 1.4 0 01-1.4 1.4H4a1.4 1.4 0 01-1.4-1.4V5.2z" />
    </svg>
  );
}

export function IconCursor({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M4.4 3.2l8 4.1-3.4.9-1.3 3.2-3.3-8.2z" />
    </svg>
  );
}

export function IconTrash({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M3.4 4.6h9.2M6.2 4.6V3.4h3.6v1.2" />
      <path d="M4.6 4.6l.6 8a1 1 0 001 .9h3.6a1 1 0 001-.9l.6-8" />
      <path d="M6.9 7v4M9.1 7v4" />
    </svg>
  );
}

export function IconCopy({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="5.4" y="5.4" width="7.2" height="7.2" rx="1.4" />
      <path d="M10.6 5.4V4.2a1.4 1.4 0 00-1.4-1.4H4.2a1.4 1.4 0 00-1.4 1.4v5a1.4 1.4 0 001.4 1.4h1.2" />
    </svg>
  );
}

export function IconHand({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M5.2 8.2V4.9a.9.9 0 011.8 0v2.6M7 7.5V3.4a.9.9 0 011.8 0v4.1M8.8 7.5V4.3a.9.9 0 011.8 0v3.9M10.6 8.2V6.1a.9.9 0 011.8 0v4c0 2.1-1.5 3.3-3.4 3.3-1.8 0-2.9-.8-4-2.6L3.4 8.9a.85.85 0 011.4-1l1.2 1.4" />
    </svg>
  );
}

export function IconMap({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M2.6 4.4L6 3.2l4 1.4 3.4-1.2v8.4L10 13l-4-1.4-3.4 1.2V4.4z" />
      <path d="M6 3.2v8.8M10 4.6v8.4" />
    </svg>
  );
}

/** 侧边栏开关（参考图右上角按钮） */
export function IconPanel({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.6" y="3.4" width="10.8" height="9.2" rx="1.8" />
      <path d="M6.4 3.4v9.2" />
      <path d="M4.2 6.6h.6M4.2 8.4h.6" />
    </svg>
  );
}

/** 视频：圆角框 + 播放三角 */
export function IconVideoBox({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.6" y="2.6" width="10.8" height="10.8" rx="2.4" />
      <path d="M7 6.1l3.2 1.9-3.2 1.9V6.1z" fill="currentColor" stroke="none" />
    </svg>
  );
}

/** 音频：声波竖条 */
export function IconAudio({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <path d="M3.4 6.4v3.2M6 4.6v6.8M8.6 6v4M11.2 5v6M13.4 7v2" />
    </svg>
  );
}

/** 时间线：顶部带刻度的圆角框 */
export function IconTimeline({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.6" y="3.4" width="10.8" height="10" rx="2" />
      <path d="M2.6 6.6h10.8M5.4 3.4v2M10.6 3.4v2" />
    </svg>
  );
}

/** 主体：证件/人像卡 */
export function IconSubject({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.6" y="2.6" width="10.8" height="10.8" rx="2.4" />
      <circle cx="8" cy="6.6" r="1.5" />
      <path d="M5.2 11.4c.4-1.6 1.4-2.4 2.8-2.4s2.4.8 2.8 2.4" />
    </svg>
  );
}

/** 便签：双层便签纸 */
export function IconNote({ size = 16, className }: IconProps) {
  return (
    <svg {...base(size)} className={className}>
      <rect x="2.8" y="5" width="8.6" height="8.4" rx="1.8" />
      <path d="M6.4 5V4.4A1.8 1.8 0 018.2 2.6h3.2a1.8 1.8 0 011.8 1.8v4.8a1.8 1.8 0 01-1.8 1.8h-.4" />
    </svg>
  );
}
