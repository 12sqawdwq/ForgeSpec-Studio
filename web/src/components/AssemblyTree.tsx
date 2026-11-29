import { Boxes, Layers } from "lucide-react";
import type { DesignSpec } from "@contract/api";
import { usePrefs } from "../prefs";
import { treeOf, type TreeNode } from "../tree";
import { Empty, KindBadge, PanelHeader } from "./ui";

export const ASSEMBLY = "__assembly__";

export function AssemblyTree({
  design,
  selected,
  hovered,
  onSelect,
  onHover,
  missingByPart,
}: {
  design: DesignSpec | null;
  selected: string;
  hovered: string | null;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  missingByPart: Record<string, number>;
}) {
  const { t } = usePrefs();
  return (
    <div className="panel tree-panel">
      <PanelHeader icon={<Layers size={15} aria-hidden />} title={t.assembly} />
      {!design ? (
        <div className="tree-skeleton">
          <div className="skeleton-line w60" />
          <div className="skeleton-line w80 indent" />
          <div className="skeleton-line w70 indent" />
          <Empty>{t.assemblyEmpty}</Empty>
        </div>
      ) : (
        <ul className="tree" role="tree" aria-label={t.assembly}>
          <li role="none">
            <button
              type="button"
              role="treeitem"
              aria-selected={selected === ASSEMBLY}
              aria-expanded
              className="node node-root"
              onClick={() => onSelect(ASSEMBLY)}
            >
              <Boxes size={15} aria-hidden />
              <span className="node-name">{design.assembly.name}</span>
              <KindBadge kind="assembly" />
            </button>
            <ul role="group">
              {treeOf(design).map((n) => (
                <TreeItem key={n.id} node={n} design={design} selected={selected} hovered={hovered} onSelect={onSelect} onHover={onHover} missingByPart={missingByPart} />
              ))}
            </ul>
          </li>
        </ul>
      )}
    </div>
  );
}

function TreeItem({
  node,
  design,
  selected,
  hovered,
  onSelect,
  onHover,
  missingByPart,
}: {
  node: TreeNode;
  design: DesignSpec;
  selected: string;
  hovered: string | null;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  missingByPart: Record<string, number>;
}) {
  const { t } = usePrefs();
  if (node.children) {
    return (
      <li role="none" className="node-enter">
        <div role="treeitem" aria-expanded aria-selected={false} className="node node-sub-asm">
          <Boxes size={13} aria-hidden />
          <span className="node-name">{node.name}</span>
          <span className="node-qty num">×{node.qty}</span>
          <KindBadge kind="assembly" />
        </div>
        <ul role="group">
          {node.children.map((c) => (
            <TreeItem key={c.id} node={c} design={design} selected={selected} hovered={hovered} onSelect={onSelect} onHover={onHover} missingByPart={missingByPart} />
          ))}
        </ul>
      </li>
    );
  }
  const part = design.parts.find((p) => p.id === node.partId);
  const missing = node.partId ? (missingByPart[node.partId] ?? 0) : 0;
  return (
    <li role="none" className="node-enter">
      <button
        type="button"
        role="treeitem"
        aria-selected={selected === node.id}
        data-instance={node.id}
        className={`node ${hovered === node.id ? "is-hover" : ""}`}
        onClick={() => onSelect(node.id)}
        onMouseEnter={() => onHover(node.id)}
        onMouseLeave={() => onHover(null)}
        onFocus={() => onHover(node.id)}
        onBlur={() => onHover(null)}
      >
        <span className={`node-dot ${part?.kind ?? "custom"}`} aria-hidden />
        <span className="node-name">
          {part?.name ?? node.partId}
          {part?.standard && <span className="node-sub mono">{`${part.standard.standard} ${part.standard.designation}`}</span>}
        </span>
        {missing > 0 && (
          <span className="node-missing" title={t.buildBlocked(missing)}>
            {missing}
          </span>
        )}
        <span className="node-qty num">×{node.qty}</span>
        {part && <KindBadge kind={part.kind} />}
      </button>
    </li>
  );
}
