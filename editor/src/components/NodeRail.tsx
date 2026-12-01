import { useEditorStore } from '../store/editorStore';
import { TypeIcon } from './typeIcons';

export function NodeRail({ onAdd }: { onAdd: (kind: string) => void }) {
  const specs = useEditorStore((state) => state.specs);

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
    </div>
  );
}
