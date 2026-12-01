import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  useReactFlow,
  type EdgeProps,
} from '@xyflow/react';
import { useEffect, useRef, useState } from 'react';

import { useEditorStore } from '../store/editorStore';

export function CanvasEdge({
  id,
  source,
  target,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
}: EdgeProps) {
  const nodes = useEditorStore((state) => state.nodes);
  const specs = useEditorStore((state) => state.specs);
  const selectNodes = useEditorStore((state) => state.selectNodes);
  const { fitView } = useReactFlow();
  const [hovered, setHovered] = useState(false);
  const closeTimer = useRef<number | null>(null);

  const [path, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const labelOf = (nodeId: string) => {
    const node = nodes.find((item) => item.id === nodeId);
    if (!node) return '节点';
    return (
      (node.data.title ?? '').trim() ||
      specs.find((spec) => spec.type === node.data.kind)?.label ||
      node.data.kind
    );
  };

  const keepOpen = () => {
    if (closeTimer.current) {
      window.clearTimeout(closeTimer.current);
      closeTimer.current = null;
    }
    setHovered(true);
  };

  const closeSoon = () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current);
    closeTimer.current = window.setTimeout(() => setHovered(false), 120);
  };

  useEffect(
    () => () => {
      if (closeTimer.current) window.clearTimeout(closeTimer.current);
    },
    [],
  );

  const jumpTo = (nodeId: string) => {
    selectNodes([nodeId]);
    void fitView({ nodes: [{ id: nodeId }], duration: 260, maxZoom: 1.1, padding: 0.35 });
  };

  return (
    <>
      <g onMouseEnter={keepOpen} onMouseLeave={closeSoon}>
        <BaseEdge id={id} path={path} interactionWidth={18} />
      </g>
      {hovered && (
        <EdgeLabelRenderer>
          <div
            className="edge-tip nodrag nopan"
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
            onMouseEnter={keepOpen}
            onMouseLeave={closeSoon}
          >
            <button type="button" title="跳转到源节点" onClick={() => jumpTo(source)}>
              源：{labelOf(source)}
            </button>
            <span className="edge-tip-arrow">→</span>
            <button type="button" title="跳转到目标节点" onClick={() => jumpTo(target)}>
              目标：{labelOf(target)}
            </button>
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
