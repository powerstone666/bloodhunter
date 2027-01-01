import { Pagination, usePage } from "@/components/Pagination";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationNodeDatum,
} from "d3-force";
import { Maximize2, Minus, Plus, RotateCw } from "lucide-react";
import { fetchKnowledgeGraph, type GraphNode, type KnowledgeGraphData } from "@/data/serverSource";
import { EmptyState, Spinner } from "@/components/ui";

const GROUPS = [
  { id: "target", label: "Target", fill: "fill-primary", dot: "bg-primary", radius: 11 },
  { id: "finding", label: "Finding", fill: "fill-critical", dot: "bg-critical", radius: 8 },
  { id: "host", label: "Subdomain", fill: "fill-low", dot: "bg-low", radius: 5 },
  { id: "surface", label: "Tested surface", fill: "fill-high", dot: "bg-high", radius: 4.5 },
  { id: "fact", label: "Recorded fact", fill: "fill-medium", dot: "bg-medium", radius: 5 },
  { id: "technology", label: "Technology", fill: "fill-success", dot: "bg-success", radius: 5 },
  { id: "agent", label: "Agent", fill: "fill-fg", dot: "bg-fg", radius: 6 },
] as const;

type Group = (typeof GROUPS)[number];
/** Liveness filters. A node's state comes from the server. */
const LIVENESS = [
  { id: "active", label: "Active now", states: ["active", "in_progress"] },
  { id: "unchecked", label: "Not checked", states: ["unchecked"] },
  { id: "dead", label: "Dead or stopped", states: ["unreachable", "stopped"] },
] as const;
const livenessOf = (state: string) => LIVENESS.find((l) => (l.states as readonly string[]).includes(state))?.id;

/** Hollow means never looked at, dashed means it did not answer or stopped. */
function paint(node: GraphNode, fill: string) {
  if (node.state === "unchecked") return { className: "fill-canvas stroke-low", dash: undefined, width: 1.5 };
  if (node.state === "unreachable" || node.state === "stopped") {
    return { className: "fill-canvas stroke-subtle", dash: "2 2", width: 1.5 };
  }
  return { className: `${fill} stroke-canvas`, dash: undefined, width: 1 };
}
const groupOf = (kind: string): Group => GROUPS.find((g) => g.id === kind) ?? GROUPS.find((g) => g.id === "fact")!;

type Placed = GraphNode & SimulationNodeDatum;
type View = { k: number; x: number; y: number };
const HOME: View = { k: 1, x: 0, y: 0 };
const REFRESH_MS = 5000;

/** Run the simulation to rest up front, so the picture is still and repeatable. */
function layout(data: KnowledgeGraphData, spread: number) {
  const nodes: Placed[] = data.nodes.map((n) => ({ ...n }));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const links = data.links.map((l) => ({ source: l.source, target: l.target }));
  forceSimulation(nodes)
    .force("link", forceLink<Placed, (typeof links)[number]>(links).id((n) => n.id).distance(45 * spread))
    .force("charge", forceManyBody().strength(-70 * spread).distanceMax(320 * spread))
    .force("collide", forceCollide<Placed>((n) => groupOf(n.kind).radius + 2))
    .force("x", forceX(0).strength(0.05))
    .force("y", forceY(0).strength(0.07))
    .stop()
    .tick(260);
  const xs = nodes.map((n) => n.x ?? 0);
  const ys = nodes.map((n) => n.y ?? 0);
  const pad = 30;
  const minX = Math.min(0, ...xs) - pad;
  const minY = Math.min(0, ...ys) - pad;
  const box = [minX, minY, Math.max(0, ...xs) + pad - minX, Math.max(0, ...ys) + pad - minY].join(" ");
  return { nodes, byId, box };
}

function Connections({
  links,
  byId,
  onSelect,
}: {
  links: { id: string; relation: string }[];
  byId: Map<string, Placed>;
  onSelect: (id: string) => void;
}) {
  const { items, pager } = usePage(links, 24);
  return (
    <>
      <ul className="mt-3 grid gap-x-6 sm:grid-cols-2">
              {items.map(({ id, relation }) => {
                const other = byId.get(id)!;
                return (
                  <li key={`${id}:${relation}`} className="min-w-0 border-b border-line">
                    <button type="button" onClick={() => onSelect(id)} className="flex min-h-12 w-full items-center gap-2 text-left text-sm hover:text-primary">
                      <span className={`h-2 w-2 shrink-0 rounded-full ${groupOf(other.kind).dot}`} aria-hidden="true" />
                      <span className="truncate">{other.label}</span>
                      <span className="ml-auto shrink-0 text-xs text-subtle">{relation}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
      <Pagination label="Connections" {...pager} />
    </>
  );
}

export default function KnowledgeGraph({
  runName,
  live,
  full = false,
  onOpenAgent,
}: {
  runName: string | null;
  live: boolean;
  /** Fill the window and space the nodes further apart. */
  full?: boolean;
  onOpenAgent: (agentId: string) => void;
}) {
  const [data, setData] = useState<KnowledgeGraphData | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<View>(HOME);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const signature = useRef("");

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const next = await fetchKnowledgeGraph(runName);
        if (cancelled) return;
        // Only lay out again when something was actually added or removed.
        const key = `${runName}:${next.nodes.length}:${next.links.length}:${next.nodes.map((n) => n.state).join()}`;
        if (key !== signature.current) {
          signature.current = key;
          setData(next);
        }
        setFailed(false);
      } catch {
        if (!cancelled) setFailed(true);
      }
      if (!cancelled && live) timer = setTimeout(load, REFRESH_MS);
    };
    void load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [runName, live, attempt]);

  const placed = useMemo(() => (data ? layout(data, full ? 1.5 : 1) : null), [data, full]);

  const neighbours = useMemo(() => {
    const map = new Map<string, Array<{ id: string; relation: string }>>();
    for (const l of data?.links ?? []) {
      if (!map.has(l.source)) map.set(l.source, []);
      if (!map.has(l.target)) map.set(l.target, []);
      map.get(l.source)!.push({ id: l.target, relation: l.relation });
      map.get(l.target)!.push({ id: l.source, relation: l.relation });
    }
    return map;
  }, [data]);

  // A native listener, because React's wheel handler cannot stop the page scrolling.
  const ready = Boolean(placed?.nodes.length);
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoom(Math.exp(-e.deltaY * 0.0015), { x: e.clientX, y: e.clientY });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [ready]);

  /** Screen point to viewBox units. */
  function toBox(x: number, y: number) {
    const matrix = svg.current?.getScreenCTM()?.inverse();
    return matrix ? new DOMPoint(x, y).matrixTransform(matrix) : new DOMPoint(0, 0);
  }

  function zoom(factor: number, at?: { x: number; y: number }) {
    const rect = svg.current?.getBoundingClientRect();
    if (!rect) return;
    const point = toBox(at?.x ?? rect.x + rect.width / 2, at?.y ?? rect.y + rect.height / 2);
    setView((v) => {
      const k = Math.min(12, Math.max(0.4, v.k * factor));
      const ratio = k / v.k;
      return { k, x: point.x - (point.x - v.x) * ratio, y: point.y - (point.y - v.y) * ratio };
    });
  }

  if (!placed) {
    return failed ? (
      <EmptyState
        title="Could not load the graph"
        action={
          <button type="button" className="btn btn-secondary" onClick={() => setAttempt((n) => n + 1)}>
            <RotateCw className="h-4 w-4" aria-hidden="true" />
            Try again
          </button>
        }
      />
    ) : (
      <div role="status" className="flex h-96 items-center justify-center gap-3 text-muted">
        <Spinner className="h-5 w-5" />
        Building the graph
      </div>
    );
  }
  if (placed.nodes.length === 0) {
    return <EmptyState title="Nothing to map yet" body="Targets, facts and findings appear here as the scan records them." />;
  }

  const visible = (n: Placed) => !hidden.has(groupOf(n.kind).id) && !hidden.has(livenessOf(n.state) ?? "");
  const focus = selected ? placed.byId.get(selected) : undefined;
  const near = new Set(focus ? [focus.id, ...(neighbours.get(focus.id) ?? []).map((n) => n.id)] : []);
  const labelled = (n: Placed) =>
    focus ? near.has(n.id) && near.size < 60 : n.kind === "target" || (full && n.state === "finding") || view.k > 3;
  const toggle = (id: string) =>
    setHidden((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <div>
      <div className="flex flex-col gap-3 border-b border-line p-3 lg:flex-row lg:items-center">
        <input
          type="search"
          list="graph-nodes"
          className="field lg:max-w-xs"
          placeholder="Find a node"
          aria-label="Find a node in the graph"
          onChange={(e) => {
            const hit = placed.nodes.find((n) => n.label === e.target.value);
            setSelected(hit?.id ?? null);
          }}
        />
        <datalist id="graph-nodes">
          {placed.nodes.map((n) => (
            <option key={n.id} value={n.label} />
          ))}
        </datalist>
        <div className="flex flex-wrap gap-x-1" role="group" aria-label="Show or hide node types">
          {GROUPS.map((g) => {
            const count = placed.nodes.filter((n) => groupOf(n.kind).id === g.id).length;
            if (!count) return null;
            const on = !hidden.has(g.id);
            return (
              <button
                key={g.id}
                type="button"
                aria-pressed={on}
                onClick={() => toggle(g.id)}
                className={`btn btn-ghost px-2 ${on ? "" : "line-through opacity-55"}`}
              >
                <span className={`h-2.5 w-2.5 rounded-full ${g.dot}`} aria-hidden="true" />
                {g.label}
                <span className="text-subtle tabular-nums">{count}</span>
              </button>
            );
          })}
        </div>
        <div className="flex flex-wrap gap-x-1 lg:ml-auto" role="group" aria-label="Show or hide by state">
          {LIVENESS.map((l) => {
            const count = placed.nodes.filter((n) => livenessOf(n.state) === l.id).length;
            if (!count) return null;
            const on = !hidden.has(l.id);
            return (
              <button
                key={l.id}
                type="button"
                aria-pressed={on}
                onClick={() => toggle(l.id)}
                className={`btn btn-ghost px-2 ${on ? "" : "line-through opacity-55"}`}
              >
                <span
                  className={`h-2.5 w-2.5 rounded-full border-2 ${
                    l.id === "active" ? "border-primary bg-primary" : l.id === "dead" ? "border-dashed border-subtle" : "border-low"
                  }`}
                  aria-hidden="true"
                />
                {l.label}
                <span className="text-subtle tabular-nums">{count}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="relative bg-canvas">
        <svg
          ref={svg}
          viewBox={placed.box}
          className={`${full ? "h-[calc(100dvh-12rem)]" : "h-[calc(100dvh-18rem)]"} min-h-96 w-full cursor-grab touch-none select-none active:cursor-grabbing`}
          role="img"
          aria-label={`Knowledge graph with ${placed.nodes.length} nodes. Use the search box to pick one.`}
          onPointerDown={(e) => {
            drag.current = { x: e.clientX, y: e.clientY, moved: false };
          }}
          onPointerMove={(e) => {
            const from = drag.current;
            if (!from || (!from.moved && Math.hypot(e.clientX - from.x, e.clientY - from.y) < 4)) return;
            if (!from.moved) e.currentTarget.setPointerCapture(e.pointerId);
            const a = toBox(from.x, from.y);
            const b = toBox(e.clientX, e.clientY);
            drag.current = { x: e.clientX, y: e.clientY, moved: true };
            setView((v) => ({ ...v, x: v.x + b.x - a.x, y: v.y + b.y - a.y }));
          }}
          onPointerUp={(e) => {
            if (drag.current && !drag.current.moved) {
              setSelected((e.target as Element).getAttribute("data-id"));
            }
            drag.current = null;
          }}
          onPointerCancel={() => {
            drag.current = null;
          }}
        >
          <defs>
            <marker id="arrow" viewBox="0 0 8 8" refX="15" refY="4" markerWidth="5" markerHeight="5" orient="auto">
              <path d="M0 0L8 4L0 8z" className="fill-line-strong" />
            </marker>
          </defs>
          <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
            {data!.links.map((l) => {
              const a = placed.byId.get(l.source);
              const b = placed.byId.get(l.target);
              if (!a || !b || !visible(a) || !visible(b)) return null;
              const lit = focus && (l.source === focus.id || l.target === focus.id);
              return (
                <line
                  key={`${l.source}>${l.target}>${l.relation}`}
                  x1={a.x}
                  y1={a.y}
                  x2={b.x}
                  y2={b.y}
                  markerEnd="url(#arrow)"
                  className={lit ? "stroke-primary" : "stroke-line-strong"}
                  strokeWidth={lit ? 1.4 : 0.6}
                  opacity={focus && !lit ? 0.12 : 0.7}
                />
              );
            })}
            {placed.nodes.filter(visible).map((n) => {
              const group = groupOf(n.kind);
              return (
                <g key={n.id} opacity={focus && !near.has(n.id) ? 0.2 : n.state === "earlier" ? 0.55 : 1}>
                  {livenessOf(n.state) === "active" && (
                    <circle cx={n.x} cy={n.y} r={group.radius + 5} className="pointer-events-none animate-pulse fill-none stroke-primary" strokeWidth={2} />
                  )}
                  <circle
                    data-id={n.id}
                    cx={n.x}
                    cy={n.y}
                    r={group.radius}
                    className={`cursor-pointer ${paint(n, group.fill).className} ${n.id === selected ? "stroke-fg" : ""}`}
                    strokeDasharray={paint(n, group.fill).dash}
                    strokeWidth={n.id === selected ? 2 : paint(n, group.fill).width}
                  >
                    <title>{n.label}</title>
                  </circle>
                  {labelled(n) && (
                    <text
                      x={n.x}
                      y={(n.y ?? 0) - group.radius - 3}
                      textAnchor="middle"
                      className="pointer-events-none fill-fg stroke-canvas font-sans"
                      strokeWidth={3}
                      paintOrder="stroke"
                      fontSize={12 / Math.sqrt(view.k)}
                    >
                      {n.label.length > 42 ? `${n.label.slice(0, 40)}…` : n.label}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        </svg>

        <div className="absolute top-3 right-3 flex flex-col gap-2">
          {[
            { label: "Zoom in", icon: Plus, run: () => zoom(1.4) },
            { label: "Zoom out", icon: Minus, run: () => zoom(1 / 1.4) },
            { label: "Fit the whole graph", icon: Maximize2, run: () => setView(HOME) },
          ].map(({ label, icon: Icon, run }) => (
            <button key={label} type="button" onClick={run} className="btn btn-secondary btn-icon" aria-label={label} title={label}>
              <Icon className="h-4 w-4" aria-hidden="true" />
            </button>
          ))}
        </div>
      </div>

      <div className="border-t border-line p-4" aria-live="polite">
        {focus ? (
          <>
            <p className="flex items-center gap-2 text-sm text-muted">
              <span className={`h-2.5 w-2.5 rounded-full ${groupOf(focus.kind).dot}`} aria-hidden="true" />
              {groupOf(focus.kind).label}
              <span className="text-subtle">{neighbours.get(focus.id)?.length ?? 0} links</span>
              {focus.state && <span className="text-subtle">· {focus.state.replace("_", " ")}</span>}
            </p>
            <h3 className="mt-1 text-base font-semibold break-words">{focus.label}</h3>
            {focus.detail && <p className="mt-1 max-w-3xl text-sm break-words text-muted">{focus.detail}</p>}
            {focus.kind === "agent" && (
              <button type="button" className="btn btn-primary mt-3" onClick={() => onOpenAgent(focus.id.slice("agent:".length))}>
                Read trace
              </button>
            )}
            <Connections
              key={focus.id}
              links={neighbours.get(focus.id) ?? []}
              byId={placed.byId}
              onSelect={setSelected}
            />
          </>
        ) : (
          <p className="text-sm text-muted">
            Select a dot to see what it connects to. Scroll to zoom, drag to move. Facts and subdomains include what earlier
            scans learnt about these targets.
            {data!.truncated ? " This graph is very large, so some nodes are left out." : ""}
            {failed ? " Could not refresh just now." : ""}
          </p>
        )}
      </div>
    </div>
  );
}
