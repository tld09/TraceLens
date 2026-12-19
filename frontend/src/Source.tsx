import { useEffect, useRef, useState } from "react";
import { DiffEditor, loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api.js";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution.js";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker.js?worker";
import { useQuery } from "@tanstack/react-query";
import { api, sides, labels, leaf, type Side, type Observation } from "./model";
import { FileCode2 } from "lucide-react";
self.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });
monaco.editor.defineTheme("trace", {
  base: "vs-dark",
  inherit: true,
  rules: [
    { token: "keyword", foreground: "C792EA" },
    { token: "string", foreground: "A7D79A" },
    { token: "identifier", foreground: "D8E2ED" },
    { token: "number", foreground: "FFB77C" },
  ],
  colors: {
    "editor.background": "#14171D",
    "editorLineNumber.foreground": "#6E788C",
    "diffEditor.insertedTextBackground": "#ff566a33",
    "diffEditor.removedTextBackground": "#37d29a33",
    "diffEditor.insertedLineBackground": "#ff566a10",
    "diffEditor.removedLineBackground": "#37d29a10",
    "editorGutter.background": "#14171D",
  },
});
export function Source({
  single,
  url,
  files,
  events,
  focus,
  violation,
}: {
  single: boolean;
  url: string;
  files: Record<Side, string>;
  events: Partial<Record<Side, Observation>>;
  focus?: number;
  violation: boolean;
}) {
  const [editor, setEditor] = useState<monaco.editor.IStandaloneDiffEditor>();
  const models = useRef<monaco.editor.IEditorDecorationsCollection[]>([]);
  const useText = (s: Side) =>
    useQuery({
      queryKey: [url, files[s], s],
      queryFn: () =>
        api<{ text: string }>(
          url + "/source/" + s + "?file=" + encodeURIComponent(files[s]),
        ),
      enabled: !!files[s],
    });
  const a = useText("a"),
    b = useText("b");
  useEffect(() => {
    if (!editor) return;
    const draw = () => {
      models.current.forEach((coll) => coll.clear());
      models.current = sides
        .filter((s) => !single || s === "a")
        .map((s) => {
          const pane =
            !single && s === "a"
              ? editor.getOriginalEditor()
              : editor.getModifiedEditor();
          const e = events[s];
          const n =
            (s === "b" ? focus : undefined) ??
            (e && e.file === files[s] ? e.line : undefined);
          if (!n) return pane.createDecorationsCollection([]);
          pane.revealLineInCenter(n, monaco.editor.ScrollType.Immediate);
          return pane.createDecorationsCollection([
            {
              range: new monaco.Range(n, 1, n, 1),
              options: {
                isWholeLine: true,
                className: focus
                  ? "focusLine"
                  : violation && s === "b"
                    ? "errorLine"
                    : "activeLine",
                linesDecorationsClassName:
                  violation && s === "b" ? "redBar" : "blueBar",
              },
            },
          ]);
        });
    };
    const sub = editor.onDidUpdateDiff(draw);
    const id = setTimeout(draw, 50);
    return () => {
      clearTimeout(id);
      sub.dispose();
    };
  }, [
    editor,
    single,
    events.a,
    events.b,
    files.a,
    files.b,
    a.data,
    b.data,
    focus,
    violation,
  ]);
  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex border-b border-edge">
        {sides
          .filter((s) => !single || s === "a")
          .map((s) => (
            <div key={s} className="filename">
              <FileCode2 size={15} />
              <span className={s}>{labels[s]}</span>
              <b title={files[s]}>{leaf(files[s])}</b>
              <small>
                {events[s]?.line
                  ? "L" + events[s]?.line
                  : events[s]
                    ? "entry"
                    : "unmatched"}
              </small>
            </div>
          ))}
      </div>
      <div className="flex-1 min-h-0">
        {a.isError || b.isError ? (
          <p>Source unavailable in this archive</p>
        ) : (
          <DiffEditor
            original={a.data?.text ?? ""}
            modified={(single ? a : b).data?.text ?? ""}
            language="python"
            theme="trace"
            keepCurrentOriginalModel
            keepCurrentModifiedModel
            onMount={(instance) => {
              const pair = instance.getModel();
              instance.onDidDispose(() =>
                queueMicrotask(() => {
                  pair?.original.dispose();
                  pair?.modified.dispose();
                }),
              );
              setEditor(instance);
            }}
            options={{
              readOnly: true,
              // Monaco cancels pending occurrence lookups on rapid view changes.
              occurrencesHighlight: "off",
              originalEditable: false,
              renderSideBySide: !single,
              useInlineViewWhenSpaceIsLimited: false,
              automaticLayout: true,
              renderOverviewRuler: false,
              minimap: { enabled: false },
              fontSize: 13,
              lineHeight: 22,
              lineNumbersMinChars: 3,
              scrollBeyondLastLine: false,
              padding: { top: 10 },
              folding: false,
              renderIndicators: false,
              wordWrap: "on",
              diffWordWrap: "on",
              renderLineHighlight: "none",
              stickyScroll: { enabled: false },
            }}
          />
        )}
      </div>
    </div>
  );
}
