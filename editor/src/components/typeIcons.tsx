import type { ReactNode } from 'react';

import {
  IconAudio,
  IconImage,
  IconNote,
  IconSubject,
  IconText,
  IconTimeline,
  IconVideo,
  IconVideoBox,
} from './icons';

/** 节点类型 → 小图标（文本/图片/视频/音频/时间线/主体/便签） */
const TYPE_ICONS: Record<string, (size: number) => ReactNode> = {
  text: (size) => <IconText size={size} />,
  image_gen: (size) => <IconImage size={size} />,
  video_gen: (size) => <IconVideoBox size={size} />,
  video_asset: (size) => <IconVideo size={size} />,
  image_asset: (size) => <IconSubject size={size} />,
  audio_asset: (size) => <IconAudio size={size} />,
  timeline: (size) => <IconTimeline size={size} />,
  note: (size) => <IconNote size={size} />,
};

export function TypeIcon({ kind, size = 13 }: { kind: string; size?: number }) {
  const render = TYPE_ICONS[kind] ?? ((value: number) => <IconImage size={value} />);
  return <span className="type-icon">{render(size)}</span>;
}
