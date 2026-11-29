import { Boxes, Layers } from "lucide-react";
import type { DesignSpec } from "@contract/api";
import { usePrefs } from "../prefs";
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
              {design.assembly.instances.map((inst) => {
                const part = design.parts.find((p) => p.id === inst.partId);
                const missing = missingByPart[inst.partId] ?? 0;
                return (
                  <li role="none" key={inst.id} className="node-enter">
                    <button
                      type="button"
                      role="treeitem"
                      aria-selected={selected === inst.id}
                      data-instance={inst.id}
                      className={`node ${hovered === inst.id ? "is-hover" : ""}`}
                      onClick={() => onSelect(inst.id)}
                      onMouseEnter={() => onHover(inst.id)}
                      onMouseLeave={() => onHover(null)}
                      onFocus={() => onHover(inst.id)}
                      onBlur={() => onHover(null)}
                    >
                      <span className={`node-dot ${part?.kind ?? "custom"}`} aria-hidden />
                      <span className="node-name">
                        {part?.name ?? inst.partId}
                        {part?.standard && <span className="node-sub mono">{`${part.standard.standard} ${part.standard.designation}`}</span>}
                      </span>
                      {missing > 0 && (
                        <span className="node-missing" title={t.buildBlocked(missing)}>
                          {missing}
                        </span>
                      )}
                      <span className="node-qty num">×{inst.qty}</span>
                      {part && <KindBadge kind={part.kind} />}
                    </button>
                  </li>
                );
              })}
            </ul>
          </li>
        </ul>
      )}
    </div>
  );
}
