// Follow installed dependencies from the two browser entry points. Stale
// versions in pnpm's virtual store must never enter a new distribution.
import {
  readFileSync,
  readdirSync,
  realpathSync,
  writeFileSync,
  existsSync,
} from "node:fs";
import { dirname, join, resolve } from "node:path";

const notices = new Map();
const seen = new Set();
function collect(from, name) {
  let parent = from;
  while (!existsSync(join(parent, "node_modules", name, "package.json"))) {
    if (parent === resolve(".")) return; // optional or platform-specific
    if (dirname(parent) === parent) return;
    parent = dirname(parent);
  }
  const dir = realpathSync(join(parent, "node_modules", name));
  if (seen.has(dir)) return;
  seen.add(dir);
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  const parts = readdirSync(dir, { withFileTypes: true })
    .filter(
      (file) =>
        file.isFile() && /^(licen[sc]e|notice|copying)(\.|$)/i.test(file.name),
    )
    .map((file) => readFileSync(join(dir, file.name), "utf8").trim());
  if (parts.length)
    notices.set(pkg.name + "@" + pkg.version, parts.join("\n\n"));
  for (const dep of Object.keys({
    ...pkg.dependencies,
    ...pkg.optionalDependencies,
    ...pkg.peerDependencies,
  })) {
    collect(dir, dep);
  }
}
const { dependencies } = JSON.parse(readFileSync("package.json", "utf8"));
for (const name of [...Object.keys(dependencies), "swagger-ui"])
  collect(resolve("."), name);
if (!notices.size) throw new Error("Missing third-party notices");
writeFileSync(
  "dist/third-party-licenses.txt",
  [...notices.keys()]
    .sort()
    .map((key) => key + "\n\n" + notices.get(key))
    .join("\n\n---\n\n"),
);
