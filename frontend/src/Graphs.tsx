import {
  ReactFlow,
  Background,
  Controls,
  ReactFlowProvider,
  type Node,
  type Edge,
  MarkerType,
  Position,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  api,
  sides,
  labels,
  type Side,
  type Observation,
  type Call,
  render,
  flatten,
} from "./model";

function Graph({
  side,
  event,
  peerEvent,
  calls,
  other,
  filter,
  go,
  tree,
}: {
  side: Side;
  event?: Observation;
  peerEvent?: Observation;
  calls?: Call[];
  other?: Call[];
  filter: string;
  go: (s: Side, n: number) => void;
  tree: boolean;
}) {
  const [selected, select] = useState("");
  const nodes: Node[] = [],
    edges: Edge[] = [];
  const details: Record<string, string> = Object.create(null);
  const levels: Record<number, number> = {};
  const add = (
    id: string,
    label: string,
    depth: number,
    detail: unknown,
    changed = false,
  ) => {
    if (nodes.length >= 100 || details[id]) return;
    levels[depth] = (levels[depth] || 0) + 1;
    details[id] = JSON.stringify(detail, null, 2);
    nodes.push({
      id,
      data: { label },
      position: { x: depth * 215, y: levels[depth] * 96 },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      style: {
        background: changed ? "#382730" : "#222933",
        color: "#e5ebf5",
        border: "1px solid " + (changed ? "#fc7b88" : "#52637a"),
        fontFamily: "monospace",
        fontSize: 13,
        width: 166,
      },
    });
  };
  function edge(from: string, to: string, label: string) {
    edges.push({
      id: String(edges.length),
      source: from,
      target: to,
      label,
      markerEnd: { type: MarkerType.ArrowClosed },
      labelStyle: { fill: "#bdc8da" },
      labelBgStyle: { fill: "#161a21" },
      style: { stroke: "#7caaff" },
    });
  }
  if (calls) {
    for (const c of calls.filter((c) => c.id.toLowerCase().includes(filter))) {
      const peer = other?.find((x) => x.id === c.id);
      add(
        c.id,
        c.name + " ×" + c.count + " · " + (c.ns / 1e6).toFixed(2) + " ms",
        c.id.split(" → ").length - 1,
        c,
        !peer ||
          peer.count !== c.count ||
          !!c.exceptions ||
          JSON.stringify(peer.result) !== JSON.stringify(c.result),
      );
      if (c.parent) edge(c.parent, c.id, "");
    }
  } else if (event) {
    const objects = event.snapshot.objects;
    const here = flatten(event.snapshot),
      there = flatten(peerEvent?.snapshot);
    const paths = Object.keys(here).filter((k) => here[k].ref && there[k]?.ref);
    const changed = new Set(
      paths
        .filter((k) =>
          paths.some(
            (p) =>
              (here[k].ref === here[p].ref) !== (there[k].ref === there[p].ref),
          ),
        )
        .map((k) => here[k].ref),
    );

    function link(from: string, to: string, depth: number, label: string) {
      const obj = objects[to];
      if (!obj || nodes.length >= 100) return;
      edge(from, to, label);
      if (details[to]) return;
      add(
        to,
        render(obj) + " · " + to,
        depth,
        obj,
        changed.has(to) ||
          Object.values(event!.delta).some(
            (d) => d.after.ref === to && d.kind === "mutated",
          ),
      );
      Object.entries(obj.fields ?? {}).forEach(([k, v]) => {
        if (v.ref) link(to, v.ref, depth + 1, k);
      });
    }
    Object.entries(event.snapshot.roots)
      .filter(([k, v]) => v.ref && k.toLowerCase().includes(filter))
      .forEach(([k, v]) => {
        add("var:" + k, k, 0, v);
        link("var:" + k, v.ref!, 1, "");
      });
  }
  const drawTree = (parent: string): React.ReactNode =>
    calls
      ?.filter((c) => c.parent === parent)
      .map((c) => (
        <details open key={c.id}>
          <summary>
            {c.name} ×{c.count}
          </summary>
          <button onClick={() => go(side, c.seq)}>
            {(c.ns / 1e6).toFixed(2)} ms · {c.exceptions} exceptions ·{" "}
            {render(c.returned)}
          </button>
          <div className="pl-3">{drawTree(c.id)}</div>
        </details>
      ));
  return (
    <section className="graph">
      <h4 className={side}>
        {labels[side]} {nodes.length >= 100 ? "· first 100" : ""}
      </h4>
      {tree && calls ? (
        <div className="overflow-auto p-3">{drawTree("")}</div>
      ) : !nodes.length ? (
        <p>No matching references</p>
      ) : (
        <div className="flex-1 min-h-0">
          <ReactFlowProvider>
            <ReactFlow
              key={event?.seq + "-" + filter + "-" + nodes.length}
              nodes={nodes}
              edges={edges.filter(
                (e) => details[e.target] && details[e.source],
              )}
              onNodeClick={(_, n) => {
                select(n.id);
                const c = calls?.find((c) => c.id === n.id);
                if (c) go(side, c.seq);
              }}
              fitView
              minZoom={0.1}
              colorMode="dark"
              nodesDraggable={false}
            >
              <Controls showInteractive={false} />
              <Background color="#333c4b" gap={18} />
            </ReactFlow>
          </ReactFlowProvider>
        </div>
      )}
      {details[selected] && <pre className="h-32">{details[selected]}</pre>}
    </section>
  );
}
export function Graphs({
  single,
  url,
  events,
  mode,
  go,
}: {
  single: boolean;
  url: string;
  events: Partial<Record<Side, Observation>>;
  mode: string;
  go: (s: Side, n: number) => void;
}) {
  const [side, set] = useState("both"),
    [filter, search] = useState(""),
    [tree, toggle] = useState(false);
  const useCalls = (s: Side) =>
    useQuery({
      queryKey: [url, "calls", s],
      queryFn: () => api<Call[]>(url + "/calls/" + s),
      enabled: mode === "Calls" && (!single || s === "a"),
    });
  const a = useCalls("a"),
    b = useCalls("b");
  return (
    <div className="flex flex-col h-full">
      <div className="toolbar">
        {!single && (
          <select
            aria-label="Graph runs"
            value={side}
            onChange={(e) => set(e.target.value)}
          >
            <option value="both">Both runs</option>
            <option value="a">Baseline</option>
            <option value="b">Candidate</option>
          </select>
        )}
        <input
          aria-label="Filter graph names"
          placeholder="Filter names"
          value={filter}
          onChange={(e) => search(e.target.value.toLowerCase())}
        />
        {mode === "Calls" && (
          <button onClick={() => toggle(!tree)}>
            {tree ? "Graph" : "Call tree"}
          </button>
        )}
      </div>
      <div className="flex flex-1 min-h-0">
        {sides
          .filter((s) => (single ? s === "a" : side === "both" || side === s))
          .map((s) => (
            <Graph
              key={s}
              side={s}
              event={events[s]}
              peerEvent={events[s === "a" ? "b" : "a"]}
              calls={mode === "Calls" ? (s === "a" ? a : b).data : undefined}
              other={(s === "a" ? b : a).data}
              filter={filter}
              go={go}
              tree={tree}
            />
          ))}
      </div>
    </div>
  );
}
