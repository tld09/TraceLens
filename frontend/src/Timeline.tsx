import { useState } from "react";
import {
  ChevronsLeft,
  ChevronLeft,
  ChevronRight,
  ChevronsRight,
  SkipBack,
  ZoomIn,
  ZoomOut,
  Terminal,
  Activity,
} from "lucide-react";
import { sides, labels, type Row, type Session, type Meta } from "./model";

export function Timeline({
  session,
  rows,
  index,
  move,
  jump,
}: {
  session: Session;
  rows: Row[];
  index: number;
  move: (i: number) => void;
  jump: (d: number) => void;
}) {
  const [tab, show] = useState("Timeline"),
    [search, query] = useState(""),
    [kind, set] = useState(""),
    [zoom, scale] = useState(1);
  const match = (m?: Meta) =>
    m &&
    (kind === "mutation" ? m.changed.length > 0 : !kind || m.kind === kind) &&
    [m.name, m.file, ...m.changed]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase());
  const filtered = rows.filter(
    (r) =>
      match(r.aMeta) ||
      match(r.bMeta) ||
      (!kind && !search) ||
      (r.checkpoint &&
        (!kind || kind === "checkpoint") &&
        search &&
        r.checkpoint.toLowerCase().includes(search.toLowerCase())),
  );
  const current = rows.find((r) => r.index === index);
  return (
    <div className="h-full flex flex-col min-h-0">
      <nav>
        {[
          "Timeline",
          "Trace",
          "Terminal",
          "Exceptions",
          "Performance",
          "Log",
        ].map((t) => (
          <button key={t} data-active={tab === t} onClick={() => show(t)}>
            {t === "Timeline" ? (
              <Activity size={14} />
            ) : t === "Terminal" ? (
              <Terminal size={14} />
            ) : null}
            {t}
          </button>
        ))}
        <div className="grow" />
        <button title="Previous divergence" onClick={() => jump(-1)}>
          <ChevronsLeft size={16} />
        </button>
        <button title="Previous event" onClick={() => move(index - 1)}>
          <ChevronLeft size={16} />
        </button>
        <code>
          {session.total ? index + 1 : 0} / {session.total}
        </code>
        <button title="Next event" onClick={() => move(index + 1)}>
          <ChevronRight size={16} />
        </button>
        <button title="Next divergence" onClick={() => jump(1)}>
          <ChevronsRight size={16} />
        </button>
        <button
          className="blue"
          disabled={session.first == null}
          onClick={() => move(session.first ?? 0)}
        >
          <SkipBack size={13} /> First divergence
        </button>
      </nav>
      {["Timeline", "Trace", "Exceptions"].includes(tab) && (
        <>
          <div className="toolbar">
            <input
              aria-label="Filter this page by function or variable"
              placeholder="Find function or variable"
              value={search}
              onChange={(e) => query(e.target.value)}
            />
            <select
              aria-label="Filter event type"
              value={kind}
              onChange={(e) => set(e.target.value)}
            >
              <option value="">All events</option>
              {[
                "checkpoint",
                "call",
                "return",
                "exception",
                "line",
                "mutation",
                "yield",
                "unwind",
              ].map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
            <small>
              {rows.length
                ? `Rows ${rows[0].index + 1}–${rows[rows.length - 1].index + 1}`
                : "No events"}
              {session.total > 100 && " · Filters apply to this page"}
            </small>
            <div className="grow" />
            <small className="blue">◆ checkpoint</small>
            <small className="amber">▴ change</small>
            <small className="b">● divergence</small>
            <button
              aria-label="Zoom out"
              onClick={() => scale(Math.max(1, zoom - 1))}
            >
              <ZoomOut size={15} />
            </button>
            <button
              aria-label="Zoom in"
              onClick={() => scale(Math.min(6, zoom + 1))}
            >
              <ZoomIn size={15} />
            </button>
          </div>
          {tab === "Timeline" ? (
            <>
              <div className="scroll px-3 py-1">
                <div style={{ width: zoom * 100 + "%" }}>
                  {sides
                    .filter((s) => session.runs[s])
                    .map((s) => (
                      <div key={s} className="lane">
                        <b className={s}>{labels[s]}</b>
                        {filtered.map((r) => {
                          const m = s === "a" ? r.aMeta : r.bMeta;
                          return (
                            <button
                              key={r.index}
                              aria-current={
                                r.index === index ? "step" : undefined
                              }
                              aria-label={[
                                labels[s],
                                "position " + (r.index + 1),
                                m
                                  ? m.kind + " " + m.name + " line " + m.line
                                  : "unmatched",
                                r.checkpoint,
                                m?.changed.length ? "change" : "",
                                r.violation ? "divergence" : "",
                              ]
                                .filter(Boolean)
                                .join(", ")}
                              className={r.index === index ? "cursor" : ""}
                              title={
                                m
                                  ? "#" +
                                    m.seq +
                                    " " +
                                    m.kind +
                                    " · " +
                                    m.name +
                                    " L" +
                                    m.line
                                  : "Unmatched"
                              }
                              onClick={() => move(r.index)}
                            >
                              <i
                                className={
                                  !m
                                    ? "gap"
                                    : r.violation
                                      ? "bad"
                                      : r.checkpoint
                                        ? "check"
                                        : m.kind === "exception"
                                          ? "bad"
                                          : m.changed.length
                                            ? "change"
                                            : m.kind
                                }
                              />
                            </button>
                          );
                        })}
                      </div>
                    ))}
                </div>
              </div>
              <input
                aria-label="Seek event"
                aria-valuetext={
                  session.total
                    ? "Position " + (index + 1) + " of " + session.total
                    : "No events"
                }
                type="range"
                min={0}
                max={Math.max(0, session.total - 1)}
                value={index}
                onChange={(e) => move(+e.target.value)}
              />
              <div className="flex gap-3 px-4 py-2 items-center">
                <span className="blue">
                  {current?.checkpoint || current?.method}
                </span>
                <small>{current?.confidence}</small>
                {current?.changes.slice(0, 2).map((c, i) => (
                  <code key={i}>
                    {c.path} · {c.kind}{" "}
                    <span className="a">{String(c.before).slice(0, 36)}</span> →{" "}
                    <span className="b">{String(c.after).slice(0, 36)}</span>
                  </code>
                ))}
              </div>
            </>
          ) : (
            <div className="scroll">
              {filtered
                .filter(
                  (r) =>
                    tab !== "Exceptions" ||
                    [r.aMeta?.kind, r.bMeta?.kind].includes("exception"),
                )
                .map((r) => (
                  <button
                    className="list"
                    key={r.index}
                    data-active={index === r.index}
                    onClick={() => move(r.index)}
                  >
                    #{r.index + 1} {r.method} · {r.aMeta?.name} {r.aMeta?.kind}{" "}
                    {r.aMeta?.line} → {r.bMeta?.name} {r.bMeta?.kind}{" "}
                    {r.bMeta?.line} {r.checkpoint}
                  </button>
                ))}
            </div>
          )}
        </>
      )}
      {["Terminal", "Performance", "Log"].includes(tab) && (
        <div className="flex flex-1 min-h-0">
          {sides.map((s) => {
            const r = session.runs[s];
            return (
              r && (
                <div key={s} className="w-1/2 scroll">
                  <h4 className={s}>
                    {labels[s]} · exit {r.code}
                  </h4>
                  <pre>
                    {tab === "Terminal"
                      ? r.stdout + "\n" + r.stderr
                      : tab === "Performance"
                        ? r.count +
                          " events · " +
                          r.duration.toFixed(3) +
                          " s\nPair analysis " +
                          session.analysis_seconds.toFixed(3) +
                          " s"
                        : r.target +
                          "\n" +
                          r.status +
                          " · " +
                          session.config.mode +
                          "\nLimits reached " +
                          (r.limited.join(", ") || "none")}
                  </pre>
                </div>
              )
            );
          })}
        </div>
      )}
    </div>
  );
}
