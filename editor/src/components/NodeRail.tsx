import { useEditorStore } from '../store/editorStore';
import { TypeIcon } from './typeIcons';

/** 图标栏只展示常用几类，其余节点类型仍可从画布双击菜单添加 */
const RAIL_KINDS = new Set(['text', 'image_asset', 'image_gen', 'video_gen', 'audio_asset', 'note']);

export function NodeRail({ onAdd }: { onAdd: (kind: string) => void }) {
  const specs = useEditorStore((state) => state.specs).filter((spec) =>
    RAIL_KINDS.has(spec.type),
  );

  return (
    <div className="node-rail">
      {specs.map((spec) => (
        <button
          key={spec.type}
          className="rail-btn"
          title={spec.label}
          draggable
          onClick={() => onAdd(spec.type)}
          onDragStart={(event) => {
            event.dataTransfer.setData('application/sv-node', spec.type);
            event.dataTransfer.effectAllowed = 'move';
          }}
        >
          <TypeIcon kind={spec.type} size={15} />
        </button>
      ))}
      <div className="rail-sep" />
      <span className="beta">Beta</span>

      {/* 悬停时在右侧展开一列文字标签 */}
      <div className="rail-labels" aria-hidden>
        {specs.map((spec) => (
          <span key={spec.type} className="rail-label">
            {spec.label}
          </span>
        ))}
      </div>
    </div>
  );
}
