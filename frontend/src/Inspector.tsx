import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronRight,
  ChevronDown,
  Pin,
  ArrowUpRight,
  ScanSearch,
} from "lucide-react";
import {
  api,
  labels,
  render,
  flatten,
  useWorkspace,
  type Side,
  type Session,
  type Observation,
  type Delta,
} from "./model";

type History = { file: string; line: number; seq: number; change: Delta };
export function Inspector({
  session,
  events,
  go,
  locate,
}: {
  session: Session;
  events: Partial<Record<Side, Observation>>;
  go: (s: Side, n: number) => void;
  locate: (n: number, seq?: number) => void;
}) {
  const { pins, pin } = useWorkspace();
  const sides: Side[] = session.runs.b ? ["a", "b"] : ["a"];
  const [fold, setFold] = useState<string[]>([]),
    [selected, select] = useState(""),
    [tab, setTab] = useState("Variables");
  const d = session.diagnosis;
  const x = flatten(events.a?.snapshot),
    y = flatten(events.b?.snapshot);
  const names = [...new Set([...pins, ...Object.keys(y), ...Object.keys(x)])];
  const useHistory = (s: Side) =>
    useQuery({
      queryKey: [session.id, s, selected],
      queryFn: () =>
        api<History[]>(
          "sessions/" +
            session.id +
            "/history/" +
            s +
            "?name=" +
            encodeURIComponent(selected),
        ),
      enabled: !!selected,
    });
  const histories = { a: useHistory("a"), b: useHistory("b") };
  return (
    <div className="scroll h-full" data-single={!session.runs.b}>
      <h4>
        <ScanSearch size={15} /> Investigation
      </h4>
      {session.incomplete && (
        <div className="outcome amber" role="status">
          <strong>Incomplete trace</strong>
          <p>Some evidence is missing. Check Log for limits and run status.</p>
        </div>
      )}
      {d.category ? (
        <div className="diagnosis">
          <div className="flex items-center justify-between">
            <strong>{d.category}</strong>
            <span className="amber">{d.confidence} confidence</span>
          </div>
          <p>{d.explanation}</p>
          {d.evidence.map(
            (e, i) =>
              e.line && (
                <button key={i} onClick={() => locate(e.line!, e.event)}>
                  <ArrowUpRight size={14} /> Earlier evidence · {e.file}:
                  {e.line}
                </button>
              ),
          )}
          {d.line && (
            <button onClick={() => locate(d.line!, d.event)}>
              <ArrowUpRight size={14} /> Possible writer · {d.file}:{d.line}
            </button>
          )}
          <small>{d.limitation}</small>
        </div>
      ) : (
        !session.incomplete && (
          <div className="outcome" role="status">
            <strong
              className={
                session.runs.a?.code || session.runs.b?.code ? "amber" : "a"
              }
            >
              {session.runs.b
                ? "No recorded contract differences"
                : "Recording complete"}
            </strong>
            <p>
              Baseline exit {session.runs.a?.code}
              {session.runs.b && <> · Candidate exit {session.runs.b.code}</>}
            </p>
            {session.runs.a?.code || session.runs.b?.code
              ? "A run failed. Check Terminal for details."
              : session.runs.b
                ? "Only the selected checks and recorded values were compared."
                : "Select an event to inspect its variables."}
          </div>
        )
      )}
      <nav>
        {["Variables", "History", "Stack", "Dependencies"].map((t) => (
          <button key={t} data-active={tab === t} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </nav>
      {tab === "Variables" && (
        <>
          <div className="var head">
            <span>Name</span>
            <span className="a">Baseline</span>
            {session.runs.b && <span className="b">Candidate</span>}
          </div>
          {names.map((k) => {
            if (
              fold.some((p) => k.startsWith(p + ".") || k.startsWith(p + "["))
            )
              return null;
            const v = y[k] ?? x[k],
              expand = !!v?.ref,
              open = !fold.includes(k);
            const diff = !!session.runs.b && render(x[k]) !== render(y[k]);
            return (
              <div
                key={k}
                className={
                  "var " +
                  (diff ? "changed " : "") +
                  (k === selected ? "selected" : "")
                }
              >
                <span
                  style={{
                    paddingLeft: Math.min(4, k.split(/[.[]/).length - 1) * 10,
                  }}
                >
                  <button
                    aria-label={"Pin " + k}
                    onClick={() => pin(k)}
                    className={pins.includes(k) ? "blue" : "dim"}
                  >
                    <Pin size={11} />
                  </button>
                  {expand && (
                    <button
                      aria-label={(open ? "Collapse " : "Expand ") + k}
                      aria-expanded={open}
                      onClick={() =>
                        setFold(
                          open ? [...fold, k] : fold.filter((p) => p !== k),
                        )
                      }
                    >
                      {open ? (
                        <ChevronDown size={12} />
                      ) : (
                        <ChevronRight size={12} />
                      )}
                    </button>
                  )}
                  <button title={k} onClick={() => select(k)}>
                    {k.split(".").pop()}
                  </button>
                </span>
                {sides.map((s) => {
                  const val = (s === "a" ? x : y)[k];
                  return (
                    <button
                      title={k + " · " + render(val)}
                      onClick={() => select(k)}
                      key={s}
                    >
                      {render(val)}
                      {val?.ref && <small>#{val.ref}</small>}
                    </button>
                  );
                })}
              </div>
            );
          })}
          {sides.map(
            (s) =>
              events[s]?.snapshot.unknown && (
                <p key={s} className="amber">
                  {events[s]?.snapshot.unknown}
                </p>
              ),
          )}
          {selected && (
            <div className="details">
              <h4>{selected}</h4>
              {sides.map((s) => {
                const map = s === "a" ? x : y,
                  val = map[selected],
                  delta = events[s]?.delta[selected];
                const aliases = Object.keys(map).filter(
                  (k) => val?.ref && map[k].ref === val.ref && k !== selected,
                );
                return (
                  <div key={s}>
                    <b className={s}>
                      {labels[s]} · {val?.type ?? "absent"}
                    </b>
                    <pre>
                      {delta
                        ? delta.kind + " · " + render(delta.before) + " → "
                        : ""}
                      {render(val)} {val?.ref}{" "}
                      {aliases.length
                        ? " · shared with " + aliases.join(", ")
                        : ""}
                    </pre>
                  </div>
                );
              })}
              <button className="blue" onClick={() => setTab("History")}>
                Show variable history →
              </button>
            </div>
          )}
        </>
      )}
      {tab === "History" && (
        <>
          <select
            aria-label="Variable history"
            className="m-2"
            value={selected}
            onChange={(e) => select(e.target.value)}
          >
            <option value="">Select a variable</option>
            {[...new Set([selected, ...names])].filter(Boolean).map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          {sides.map((s) => (
            <div key={s}>
              <h4 className={s}>{labels[s]}</h4>
              {histories[s].data?.map((h) => (
                <button
                  className="list"
                  key={h.seq}
                  onClick={() => go(s, h.seq)}
                >
                  #{h.seq} L{h.line} · {h.change.kind} ·{" "}
                  {render(h.change.before)} → {render(h.change.after)}
                </button>
              ))}
            </div>
          ))}
        </>
      )}
      {["Stack", "Dependencies"].includes(tab) &&
        sides.map((s) => (
          <div key={s}>
            <h4 className={s}>{labels[s]}</h4>
            {tab === "Stack" ? (
              <pre>
                {events[s]?.stack.join("\n  ↳ ")}
                {"\n"}Frame {events[s]?.frame} · thread {events[s]?.thread}
              </pre>
            ) : (
              events[s]?.dependencies.map((d, i) => (
                <div className="list" key={i}>
                  {d.relation} {d.target} <small>{d.basis}</small>
                </div>
              ))
            )}
          </div>
        ))}
    </div>
  );
}
