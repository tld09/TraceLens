import { createRoot } from "react-dom/client";
import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import {
  Play,
  Square,
  History,
  Settings2,
  Files,
  ArrowRight,
  Network,
  Workflow,
  CodeXml,
  TriangleAlert,
  Download,
  FolderOpen,
  ChevronRight,
  Dot,
  GitCompareArrows,
  X,
} from "lucide-react";
import {
  api,
  sides,
  labels,
  useWorkspace,
  leaf,
  type Side,
  type Project,
  type Session,
  type Observation,
  type Row,
} from "./model";
import { Timeline } from "./Timeline";
import { Inspector } from "./Inspector";
import "./style.css";

const Source = lazy(async () => ({
  default: (await import("./Source")).Source,
}));
const Graphs = lazy(async () => ({
  default: (await import("./Graphs")).Graphs,
}));

function Splitter({
  label,
  value,
  min,
  max,
  change,
  edge,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  change: (n: number) => void;
  edge: "left" | "right" | "bottom";
}) {
  const horizontal = edge === "bottom";
  const direction = edge === "left" ? 1 : -1;
  const drag = useRef({ start: 0, initial: 0 });
  const adjust = (n: number) =>
    change(Math.max(min, Math.min(max, Math.round(n))));
  return (
    <div
      className={
        "split " +
        (horizontal
          ? "horizontal col-span-3"
          : edge === "left"
            ? "row-span-3"
            : "")
      }
      role="separator"
      aria-label={label}
      tabIndex={0}
      aria-orientation={horizontal ? "horizontal" : "vertical"}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={value + " pixels"}
      title={"Resize " + label + " with arrow keys or drag"}
      onKeyDown={(e) => {
        if (e.altKey || e.ctrlKey || e.metaKey) return;
        const step = direction * (e.shiftKey ? 40 : 10);
        if (e.key === "Home") adjust(min);
        else if (e.key === "End") adjust(max);
        else if (e.key === (horizontal ? "ArrowUp" : "ArrowLeft"))
          adjust(value - step);
        else if (e.key === (horizontal ? "ArrowDown" : "ArrowRight"))
          adjust(value + step);
        else return;
        e.preventDefault();
      }}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        drag.current = {
          start: horizontal ? e.clientY : e.clientX,
          initial: value,
        };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId)) {
          adjust(
            drag.current.initial +
              direction *
                ((horizontal ? e.clientY : e.clientX) - drag.current.start),
          );
        }
      }}
    />
  );
}

const client = new QueryClient({
  defaultOptions: {
    queries: { retry: false, staleTime: Infinity, refetchOnWindowFocus: false },
  },
});
const split = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
function Workspace({
  session,
  onExport,
}: {
  session: Session;
  onExport: () => void;
}) {
  const url = "sessions/" + session.id;
  const { index, open, pins } = useWorkspace();
  const [view, setView] = useState("Source"),
    [focus, setFocus] = useState<number>(),
    [file, choose] = useState("");
  const [size, setSize] = useState({ width: innerWidth, height: innerHeight });
  useEffect(() => {
    const update = () => setSize({ width: innerWidth, height: innerHeight });
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  const [explorer, L] = useState<number>(),
    [inspector, R] = useState<number>(),
    [timeline, B] = useState(224);
  const narrow = size.width < 1060;
  const available = Math.max(780, size.width) - 340;
  const left = Math.min(explorer ?? (narrow ? 152 : 212), available - 265);
  const right = Math.min(inspector ?? (narrow ? 272 : 338), available - left);
  const heightLimit = Math.max(140, size.height - 310);
  const bottom = Math.min(timeline, heightLimit);
  const offset = Math.max(0, Math.floor(index / 100) * 100);
  const rows =
    useQuery({
      queryKey: [url, offset],
      queryFn: () => api<Row[]>(url + "/timeline?limit=100&offset=" + offset),
    }).data ?? [];
  const bad =
    useQuery({
      queryKey: [url, "differences"],
      queryFn: () => api<Row[]>(url + "/timeline?only=true&limit=500"),
    }).data ?? [];
  const row = rows.find((r) => r.index === index);
  const useEvent = (s: Side) =>
    useQuery({
      queryKey: [url, s, row?.[s]],
      queryFn: () => api<Observation>(url + "/event/" + s + "/" + row?.[s]),
      enabled: !!row?.[s],
    });
  const events = { a: useEvent("a").data, b: useEvent("b").data };
  function move(i: number) {
    open(Math.max(0, Math.min(session.total - 1, i)));
    setFocus(undefined);
    choose("");
  }
  async function jump(dir: number) {
    const row = await api<{ index: number | null }>(
      url +
        "/divergence?index=" +
        index +
        "&direction=" +
        (dir === 1 ? "next" : "previous"),
    );
    if (row.index !== null) move(row.index);
  }
  async function go(s: Side, n: number) {
    const e = await api<Observation>(url + "/event/" + s + "/" + n);
    move(e.index);
  }
  async function locate(line: number, n?: number) {
    if (n) await go("b", n);
    setFocus(line);
    setView("Source");
  }
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.altKey && ["ArrowRight", "ArrowLeft"].includes(e.key)) {
        e.preventDefault();
        move(index + (e.key === "ArrowLeft" ? -1 : 1));
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [index]);
  const files = {
    a: file
      ? session.files.a?.includes(file)
        ? file
        : ""
      : events.a?.file || session.files.a?.[0],
    b: file
      ? session.files.b?.includes(file)
        ? file
        : ""
      : events.b?.file || session.files.b?.[0],
  };
  return (
    <>
      <div
        className="work"
        style={{
          gridTemplateColumns:
            left + "px 4px minmax(0,1fr) 4px " + right + "px",
          gridTemplateRows: "minmax(0,1fr) 4px " + bottom + "px",
        }}
      >
        <aside className="scroll row-span-3">
          <h4>
            <Files size={15} /> Explorer
          </h4>
          <div className="list">
            <FolderOpen size={14} />
            {leaf(session.project ?? session.runs.a?.target)}
          </div>
          {sides.map(
            (s) =>
              session.runs[s] && (
                <button
                  key={s}
                  onClick={() => {
                    choose("");
                    setView("Source");
                  }}
                  className="list pl-5"
                >
                  <span className={s}>{s.toUpperCase()}</span>
                  {leaf(session.runs[s]?.target)}
                </button>
              ),
          )}
          <details>
            <summary>
              Archived files · {session.changed.length} paths changed
            </summary>
            {[...new Set(Object.values(session.files).flat())].map((f) => (
              <button
                key={f}
                className="list"
                onClick={() => {
                  choose(f);
                  setView("Source");
                }}
              >
                {session.changed.includes(f) && (
                  <span className="amber">M</span>
                )}
                {f}
              </button>
            ))}
          </details>
          <h4>
            <TriangleAlert size={14} /> Divergences{" "}
            <em>{session.violations}</em>
          </h4>
          {session.violations > 500 && (
            <small className="list">
              First 500 shown · use Next divergence for more
            </small>
          )}
          {bad.map((r) => (
            <button
              className="issue"
              key={r.index}
              data-active={index === r.index}
              onClick={() => move(r.index)}
            >
              <span className="b">●</span>
              <div>
                <b>{r.checkpoint || r.changes.find((c) => c.contract)?.path}</b>
                <small>
                  {r.bMeta?.name || r.method}{" "}
                  {r.bMeta ? "· L" + r.bMeta.line : ""} · #{r.index + 1}
                </small>
              </div>
            </button>
          ))}
          <h4>Checkpoints {session.total > 100 && "· this page"}</h4>
          {rows
            .filter((r) => r.checkpoint)
            .map((r) => (
              <button
                key={r.index}
                className="list"
                onClick={() => move(r.index)}
              >
                <span className="blue">◆</span>
                {r.checkpoint}
              </button>
            ))}
          <h4>Watches</h4>
          {[...new Set([...session.config.watch, ...pins])].map((k) => (
            <div className="list font-mono" key={k}>
              <ChevronRight size={12} />
              {k}
            </div>
          ))}
          <h4>Tests</h4>
          {session.test_regressions?.map((k) => (
            <div key={k} className="list b">
              Passed → failed · {k}
            </div>
          ))}
          {sides.map((s) =>
            Object.entries(session.runs[s]?.tests ?? {}).map(
              ([name, value]) => (
                <div key={s + name} className="list">
                  {labels[s]} {name} · {value}
                </div>
              ),
            ),
          )}
        </aside>
        <Splitter
          edge="left"
          label="Explorer"
          value={left}
          min={145}
          max={Math.min(360, available - right)}
          change={L}
        />
        <main className="flex flex-col min-h-0 min-w-0">
          <nav>
            {["Source", "References", "Calls"].map((t, i) => (
              <button
                key={t}
                data-active={view === t}
                onClick={() => setView(t)}
              >
                {i === 0 ? (
                  <CodeXml size={16} />
                ) : i === 1 ? (
                  <Network size={15} />
                ) : (
                  <Workflow size={15} />
                )}
                {t}
              </button>
            ))}
            <div className="grow" />
            <small className="mr-3">
              {row?.checkpoint || row?.bMeta?.name}
            </small>
          </nav>
          <div className="flex-1 min-h-0">
            <Suspense fallback={<p role="status">Loading {view}…</p>}>
              {view === "Source" ? (
                <Source
                  single={!session.runs.b}
                  url={url}
                  files={files}
                  events={events}
                  focus={focus}
                  violation={!!row?.violation}
                />
              ) : (
                <Graphs
                  single={!session.runs.b}
                  mode={view}
                  events={events}
                  url={url}
                  go={go}
                />
              )}
            </Suspense>
          </div>
        </main>
        <Splitter
          edge="right"
          label="Inspector"
          value={right}
          min={265}
          max={Math.min(550, available - left)}
          change={R}
        />
        <aside className="min-h-0">
          <Inspector
            session={session}
            events={events}
            go={go}
            locate={locate}
          />
        </aside>
        <Splitter
          edge="bottom"
          label="Timeline"
          value={bottom}
          min={140}
          max={heightLimit}
          change={B}
        />
        <section className="col-span-3 min-w-0 min-h-0">
          <Timeline
            session={session}
            rows={rows}
            index={index}
            move={move}
            jump={jump}
          />
        </section>
      </div>
      <footer>
        <Dot size={15} className={session.incomplete ? "amber" : "a"} />
        {session.incomplete ? "Incomplete trace" : "Recorded session"} ·{" "}
        {session.id}
        <div className="grow" />
        {session.config.mode} · {session.runs.a?.count} /{" "}
        {session.runs.b?.count ?? 0} events <span>Alt + ← / → to step</span>
        <button onClick={onExport}>
          <Download size={13} /> Export JSON
        </button>
      </footer>
    </>
  );
}

const desktop = (
  window as Window & {
    chrome?: { webview?: { postMessage: (command: string) => void } };
  }
).chrome?.webview;

const demoWatches: Record<string, string> = {
  checkout: "cart.items, receipt.items",
  shallow_copy: "result, source",
  off_by_one: "result, i",
  conditional: "result, score",
  argument_mutation: "result",
  missing_update: "result",
  exception: "result",
  equivalent_refactor: "result",
  history: "basket, items",
};

function App() {
  useEffect(() => {
    if (!desktop) return;
    function openFolder(event: KeyboardEvent) {
      if (event.ctrlKey && event.key.toLowerCase() === "o") {
        event.preventDefault();
        if (!event.repeat) desktop?.postMessage("open-project");
      }
    }
    window.addEventListener("keydown", openFolder);
    return () => window.removeEventListener("keydown", openFolder);
  }, []);
  const project = useQuery({
    queryKey: ["project"],
    queryFn: () => api<Project>("project"),
  });
  const history = useQuery({
    queryKey: ["sessions"],
    queryFn: () =>
      api<
        {
          id: string;
          created: number;
          project: string;
          baseline: string;
          candidate?: string;
          incomplete: boolean;
          violations: number;
          failed: boolean;
        }[]
      >("sessions"),
  });
  const [id, select] = useState(""),
    [a, A] = useState(""),
    [b, B] = useState(""),
    [git, setGit] = useState(false),
    [entry, setEntry] = useState("main.py"),
    [test, setTest] = useState(""),
    [watch, W] = useState(""),
    [mode, M] = useState("detailed"),
    [timeout, T] = useState(15),
    [job, J] = useState(""),
    [status, S] = useState(""),
    [message, error] = useState(""),
    [modal, dialog] = useState("");
  const popup = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const node = popup.current;
    if (!node || !modal) return;
    const opener = document.activeElement;
    node.showModal();
    return () => {
      node.close();
      if (opener instanceof HTMLElement) queueMicrotask(() => opener.focus());
    };
  }, [modal]);
  const data = project.data;
  const demos =
    data?.files.includes("checkout/baseline.py") &&
    data.files.includes("shallow_copy/candidate.py");
  function chooseBaseline(value: string) {
    if (demos && !git) {
      const previous = demoWatches[a.split("/")[0]] ?? "";
      if (watch === previous) W(demoWatches[value.split("/")[0]] ?? "");
    }
    A(value);
  }
  const refs = useQuery({
    queryKey: ["git"],
    queryFn: () =>
      api<{ branches: string[]; commits: string[]; changed: string[] }>("git"),
    enabled: git,
  });
  const options = git
    ? [
        "HEAD",
        "WORKTREE",
        ...(refs.data?.branches ?? []),
        ...(refs.data?.commits ?? []).map((c) => c.split(" ")[0]),
      ]
    : data?.files;

  const selectedSession = useQuery({
    queryKey: ["session", id],
    queryFn: () => api<Session>("sessions/" + id),
    enabled: !!id,
  });
  const session = selectedSession.data;
  useEffect(() => {
    if (data) {
      const demo = data.files.find((f) => f.endsWith("checkout/baseline.py"));
      A(demo ?? data.files[0] ?? "");
      B(demo?.replace("baseline", "candidate") ?? data.files[1] ?? "");
      if (demo) W(demoWatches.checkout);
    }
  }, [data]);
  useEffect(() => {
    if (!id && history.data?.length) select(history.data[0].id);
  }, [history.data]);
  useEffect(() => {
    useWorkspace.getState().open(session?.first ?? 0);
  }, [session]);
  useEffect(() => {
    if (!session || !data) return;
    const root = data.root.replaceAll("\\", "/").replace(/\/$/, "") + "/";
    const relative = (run?: { target: string }) => {
      const file = run?.target.replaceAll("\\", "/") ?? "";
      return file.startsWith(root) ? file.slice(root.length) : "";
    };
    const left = relative(session.runs.a);
    const right = relative(session.runs.b);
    if (
      !data.files.includes(left) ||
      (session.runs.b && !data.files.includes(right))
    )
      return;
    setGit(false);
    A(left);
    B(right);
    W(session.config.watch.join(", "));
    M(session.config.mode);
    setTest(session.config.test ?? "");
    T(session.config.timeout);
    setEntry(session.config.entry);
  }, [session, data]);
  async function start() {
    try {
      error("");
      dialog("");
      S("queued");
      const r = await api<{ job: string }>("sessions", {
        baseline: a,
        candidate: b || null,
        git,
        config: {
          watch: split(watch),
          mode,
          timeout,
          entry,
          test: test || null,
        },
        trusted: true,
      });
      J(r.job);
      const stream = new EventSource("/api/jobs/" + r.job + "/stream");
      stream.onmessage = (e) => {
        const state = JSON.parse(e.data);
        S(state.status);
        if (state.done) {
          stream.close();
          J("");
          if (state.error) error(state.error);
          if (state.id) {
            select(state.id);
            history.refetch();
          }
        }
      };
      stream.onerror = () => {
        stream.close();
        J("");
        error("Lost connection to the local recorder. Check history.");
      };
    } catch (e) {
      error(String(e));
    }
  }
  return (
    <div className="shell">
      <header>
        <div className="brand">
          <img width="28" height="28" src="/tracelens.png" alt="" /> TraceLens
        </div>
        <button
          title={
            desktop
              ? "Open project folder (Ctrl+O) · " + (data?.root ?? "")
              : data?.root
          }
          aria-label={desktop ? "Open project folder" : undefined}
          onClick={() =>
            desktop ? desktop.postMessage("open-project") : dialog("Project")
          }
        >
          <FolderOpen size={16} />
          <span className="project-name">{leaf(data?.root)}</span>
        </button>
        <div className="picker">
          <span className="a">A</span>
          <select
            aria-label="Baseline"
            value={a}
            onChange={(e) => chooseBaseline(e.target.value)}
          >
            {options?.map((f) => (
              <option key={f}>{f}</option>
            ))}
          </select>
        </div>
        <ArrowRight size={15} />
        <div className="picker">
          <span className="b">B</span>
          <select
            aria-label="Candidate"
            value={b}
            onChange={(e) => B(e.target.value)}
          >
            <option value="">Record only</option>
            {options?.map((f) => (
              <option key={f}>{f}</option>
            ))}
          </select>
        </div>
        <div className="grow" />
        <button
          onClick={() => dialog("Run configuration")}
          title="Run configuration"
        >
          <Settings2 size={16} />
          {mode}
        </button>
        {job ? (
          <button onClick={() => api("jobs/" + job + "/cancel", {})}>
            <Square className="b" size={14} />
            Cancel · {status}
          </button>
        ) : (
          <button
            className="run"
            disabled={!a}
            onClick={() => dialog("Run comparison")}
          >
            <Play size={14} fill="currentColor" />
            {b ? "Run comparison" : "Record"}
          </button>
        )}
        <button
          title="History"
          onClick={() => {
            history.refetch();
            dialog("Session history");
          }}
        >
          <History size={18} />
        </button>
      </header>
      {(message || project.error || history.error || selectedSession.error) && (
        <div className="error" role="alert">
          {message ||
            String(project.error || history.error || selectedSession.error)}
          <button
            aria-label="Dismiss error"
            onClick={() => {
              error("");
              if (selectedSession.error) select("");
              if (project.error) project.refetch();
              if (history.error) history.refetch();
            }}
          >
            <X size={15} />
          </button>
        </div>
      )}
      {session ? (
        <Workspace
          key={session.id}
          session={session}
          onExport={() => dialog("Export recording")}
        />
      ) : selectedSession.isLoading || project.isLoading || job ? (
        <div className="welcome" role="status">
          <GitCompareArrows size={40} className="blue" />
          <h1>{job ? "Recording · " + status : "Opening workspace…"}</h1>
          {job && <p>You can cancel this run from the toolbar.</p>}
        </div>
      ) : (
        <div className="welcome">
          <GitCompareArrows size={40} className="blue" />
          <h1>Compare Python executions</h1>
          <p>
            Choose your baseline (A) and candidate (B) above, or set B to Record
            only.
          </p>
          {demos &&
            a === "checkout/baseline.py" &&
            b === "checkout/candidate.py" && (
              <div className="hint">
                <strong>Try the checkout example</strong>
                <p>
                  Find out why clearing a cart also empties the receipt. Run the
                  selected files, then follow Earlier evidence to see where the
                  lists became shared.
                </p>
              </div>
            )}
          <div className="flex items-center gap-3">
            <button
              className="run"
              disabled={!!job || !a}
              onClick={() => dialog("Run configuration")}
            >
              <Settings2 size={16} />
              Configure run
            </button>
            {desktop && (
              <button onClick={() => desktop.postMessage("open-project")}>
                <FolderOpen size={16} /> Open folder
              </button>
            )}
          </div>
        </div>
      )}
      {modal && (
        <dialog
          ref={popup}
          className="dialog"
          aria-labelledby="modal-heading"
          onCancel={() => dialog("")}
        >
          <h3 id="modal-heading">
            {modal}
            <button aria-label="Close dialog" onClick={() => dialog("")}>
              <X size={18} />
            </button>
          </h3>
          {modal === "Export recording" ? (
            <>
              <p>
                This JSON file includes archived source files, variables,
                output, exceptions and local paths. It may contain secrets even
                when some values are redacted.
              </p>
              <p className="amber">Review the file before sharing it.</p>
              <a
                className="run"
                href={"/api/sessions/" + id + "/export"}
                onClick={() => dialog("")}
              >
                <Download size={14} /> Download JSON
              </a>
            </>
          ) : modal === "Session history" ? (
            <>
              <p>Recent recordings from all projects in this database</p>
              {!history.data?.length && (
                <p>No recordings yet. Run a trusted project to get started.</p>
              )}
              {history.data?.map((h) => (
                <button
                  className="list recording"
                  key={h.id}
                  data-active={id === h.id}
                  onClick={() => {
                    select(h.id);
                    dialog("");
                  }}
                >
                  <span>
                    <b>{leaf(h.project)}</b> · {leaf(h.baseline)}
                    {h.candidate && " → " + leaf(h.candidate)}
                    <small>
                      {new Date(h.created * 1000).toLocaleString()} · {h.id}
                    </small>
                  </span>
                  <span
                    className={
                      h.incomplete || h.failed
                        ? "amber"
                        : h.violations
                          ? "b"
                          : "a"
                    }
                  >
                    {h.incomplete
                      ? "Incomplete"
                      : h.violations
                        ? h.violations + " divergences"
                        : h.failed
                          ? "Run failed"
                          : h.candidate
                            ? "No differences observed"
                            : "Recorded"}
                  </span>
                </button>
              ))}
            </>
          ) : (
            <>
              <small>PROJECT ROOT</small>
              <code>{data?.root}</code>
              <label>
                Comparison source
                <select
                  value={git ? "git" : "files"}
                  onChange={(e) => {
                    const use = e.target.value === "git";
                    setGit(use);
                    A(use ? "HEAD" : (data?.files[0] ?? ""));
                    B(use ? "WORKTREE" : (data?.files[1] ?? ""));
                  }}
                >
                  <option value="files">Python files or directories</option>
                  <option value="git">Local Git revisions</option>
                </select>
              </label>
              {git && (
                <details>
                  <summary>Branches, commits and working changes</summary>
                  <pre>
                    {refs.error
                      ? String(refs.error)
                      : [
                          ...(refs.data?.branches ?? []),
                          ...(refs.data?.commits ?? []),
                          ...(refs.data?.changed ?? []),
                        ].join("\n")}
                  </pre>
                </details>
              )}
              <div className="flex gap-4">
                <label>
                  Directory entry
                  <input
                    value={entry}
                    onChange={(e) => setEntry(e.target.value)}
                  />
                </label>
                <label>
                  Pytest node (optional)
                  <input
                    placeholder="::test_case for two files"
                    value={test}
                    onChange={(e) => setTest(e.target.value)}
                  />
                </label>
              </div>
              <label>
                Baseline
                <input
                  value={a}
                  onChange={(e) => chooseBaseline(e.target.value)}
                />
              </label>
              <label>
                Candidate
                <input value={b} onChange={(e) => B(e.target.value)} />
              </label>
              <label>
                Watched paths, comma separated
                <input value={watch} onChange={(e) => W(e.target.value)} />
              </label>
              <div className="flex gap-4">
                <label>
                  Tracing mode
                  <select value={mode} onChange={(e) => M(e.target.value)}>
                    {["detailed", "watch", "function", "checkpoint"].map(
                      (m) => (
                        <option key={m}>{m}</option>
                      ),
                    )}
                  </select>
                </label>
                <label>
                  Timeout in seconds
                  <input
                    type="number"
                    value={timeout}
                    onChange={(e) => T(+e.target.value)}
                  />
                </label>
              </div>
              <p className="amber">
                Run only code you trust. Each child process has your account’s
                permissions and can access files and the network.
              </p>
              {!(timeout > 0 && timeout <= 3600) && (
                <p role="alert" className="amber">
                  Choose a timeout above 0 and up to 3,600 seconds.
                </p>
              )}
              <button
                className="run"
                disabled={
                  !!job || !a.trim() || !(timeout > 0 && timeout <= 3600)
                }
                onClick={start}
              >
                <Play size={14} />
                Trust and run
              </button>
            </>
          )}
        </dialog>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
);
