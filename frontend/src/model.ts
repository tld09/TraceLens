import { create } from "zustand";
export type Side = "a" | "b";
export const sides: Side[] = ["a", "b"];
export const labels = { a: "Baseline", b: "Candidate" };
export type Value = {
  type?: string;
  ref?: string;
  value?: unknown;
  unknown?: string;
  size?: number;
  fields?: Record<string, Value>;
};
export type Snapshot = {
  roots: Record<string, Value>;
  objects: Record<string, Value>;
  unknown?: string;
};
export type Delta = { before: Value; after: Value; kind: string };
export type Meta = {
  name: string;
  kind: string;
  file: string;
  line: number;
  seq: number;
  changed: string[];
};
export type Observation = Meta & {
  stack: string[];
  snapshot: Snapshot;
  delta: Record<string, Delta>;
  previous: number;
  index: number;
  dependencies: { relation: string; target: string; basis: string }[];
  frame: number;
  thread: number;
  ns: number;
};
export type Change = {
  path: string;
  kind: string;
  other?: string;
  before: unknown;
  after: unknown;
  contract: boolean;
};
export type Row = {
  index: number;
  a: number | null;
  b: number | null;
  aMeta?: Meta;
  bMeta?: Meta;
  checkpoint?: string;
  method: string;
  confidence: string;
  violation: boolean;
  changes: Change[];
};
export type Run = {
  target: string;
  status: string;
  count: number;
  duration: number;
  stdout: string;
  stderr: string;
  code: number;
  limited: string[];
  tests: Record<string, string>;
};
export type Diagnosis = {
  category?: string;
  confidence: string;
  explanation: string;
  event?: number;
  line?: number;
  file?: string;
  limitation: string;
  evidence: { event?: number; line?: number; file?: string }[];
};
export type Session = {
  project: string;
  id: string;
  created: number;
  config: {
    watch: string[];
    mode: string;
    test: string | null;
    timeout: number;
    entry: string;
  };
  runs: Partial<Record<Side, Run>>;
  files: Record<Side, string[]>;
  changed: string[];
  test_regressions?: string[];
  total: number;
  violations: number;
  first: number | null;
  diagnosis: Diagnosis;
  incomplete: boolean;
  analysis_seconds: number;
};
export type Call = {
  name: string;
  id: string;
  parent: string;
  ns: number;
  count: number;
  seq: number;
  exceptions: number;
  returned?: Value;
  result?: Record<string, Value>;
};
export type Project = { root: string; files: string[] };
export const useWorkspace = create<{
  index: number;
  pins: string[];
  open: (i: number) => void;
  pin: (k: string) => void;
}>((set) => ({
  index: 0,
  pins: [],
  open: (index) => set({ index }),
  pin: (key) =>
    set((s) => ({
      pins: s.pins.includes(key)
        ? s.pins.filter((x) => x !== key)
        : [...s.pins, key],
    })),
}));
export async function api<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(
    "/api/" + url,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "X-TraceLens": "local",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        },
  );
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(
      Array.isArray(detail)
        ? detail.map((item) => item.loc?.at(-1) + " · " + item.msg).join(" · ")
        : detail ||
            "Request failed (" + res.status + "). Check the local recorder.",
    );
  }
  return res.json();
}
export const render = (v?: Value) =>
  !v
    ? "—"
    : v.unknown
      ? "‹" + v.unknown + "›"
      : v.type === undefined && !v.ref
        ? "—"
        : v.size !== undefined
          ? v.type + " (" + v.size + ")"
          : (v.ref ?? JSON.stringify(v.value));
export const leaf = (path?: string) => path?.split(/[\\/]/).pop() || "—";
export function flatten(s?: Snapshot) {
  const out: Record<string, Value> = Object.create(null);
  function walk(path: string, v: Value, seen: string[]) {
    if (Object.keys(out).length > 300) return;
    const value = v.ref ? { ...s?.objects[v.ref], ref: v.ref } : v;
    out[path] = value;
    if (v.ref && !seen.includes(v.ref))
      Object.entries(value.fields ?? {}).forEach(([k, c]) =>
        walk(path + k, c, [...seen, v.ref!]),
      );
  }
  Object.entries(s?.roots ?? {}).forEach(([k, v]) => walk(k, v, []));
  return out;
}
