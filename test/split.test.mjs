// pi-sensor split test: splitSections, the sensor tool with `splitBy: "heading"` and preset `md_quality` through a fake
// registry (ids, states handed to the model, one call per batch), and the cache: an edit inside one section re-asks
// that section only. Compiles index.ts on the fly through the package tsconfig. Run: node test/split.test.mjs
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const TSC = "F:/Users/rtx2070/AppData/Roaming/npm/node_modules/typescript/bin/tsc";
const PKG = "F:/Projects/pi-sensor";
const outDir = join(PKG, ".split-test-out");
rmSync(outDir, { recursive: true, force: true });
mkdirSync(outDir, { recursive: true });
const tsconfig = join(PKG, ".tsconfig.test.json");
writeFileSync(tsconfig, JSON.stringify({ extends: "./tsconfig.json", compilerOptions: { noEmit: false, outDir, rootDir: "F:/" }, include: ["index.ts"] }));
try {
	execFileSync(process.execPath, [TSC, "-p", tsconfig], { stdio: ["ignore", "pipe", "pipe"] });
} catch (error) {
	rmSync(tsconfig, { force: true });
	console.error("tsc failed:", String(error.stdout || ""), String(error.stderr || ""));
	process.exit(1);
} finally {
	rmSync(tsconfig, { force: true });
}
const mod = await import(pathToFileURL(join(outDir, "Projects/pi-sensor/index.js")).href);
const NL = String.fromCharCode(10);

const assert = (condition, message) => {
	if (!condition) {
		console.error("FAIL:", message);
		process.exit(1);
	}
	console.log("ok:", message);
};

// --- splitSections: frontmatter dropped but counted, intro kept when it has text, lines point into the original file
const sample = ["---", "purpose: demo", "---", "", "# Demo", "", "Intro paragraph.", "", "## Alpha", "", "Text of alpha.", "", "### Deep", "", "Deep text.", "", "## Beta", "", "Beta text."].join(NL);
const sections = mod.splitSections(sample);
assert(sections.length === 4 && sections.map((s) => s.heading).join("|") === "Demo|Alpha|Deep|Beta", `four sections: ${sections.map((s) => s.heading).join("|")}`);
assert(/^# Demo\n\nIntro paragraph\.\n?$/.test(sections[0].text) && !/purpose/.test(sections[0].text), `the title section carries its text, not the frontmatter: ${JSON.stringify(sections[0].text)}`);
assert(sections.map((s) => s.line).join(",") === "5,9,13,17", `line numbers point into the original file: ${sections.map((s) => s.line).join(",")}`);
const withIntro = mod.splitSections(["Intro line.", "", "# A", "x"].join(NL));
assert(withIntro.length === 2 && withIntro[0].heading === "" && withIntro[0].line === 1 && /Intro line\./.test(withIntro[0].text), "text before the first heading is the intro section");
assert(mod.splitSections(["# Only", "text"].join(NL)).length === 1 && mod.splitSections(["", "", "# A"].join(NL)).length === 1, "an empty intro is not a section");

// --- the tool through a fake registry
const tools = {};
const commands = {};
const pi = new Proxy({}, {
	get: (_target, key) => (...args) => {
		if (key === "registerTool") tools[args[0].name] = args[0];
		if (key === "registerCommand") commands[args[0]] = args[1];
		return undefined;
	},
});
mod.default(pi);
assert(typeof tools.sensor?.execute === "function", "sensor tool registered");
const schema = JSON.stringify(tools.sensor.parameters);
assert(/md_quality/.test(schema) && /splitBy/.test(schema), "the schema names the md_quality preset and splitBy");
assert(!/"questions"/.test(JSON.stringify(tools.sensor.parameters)), "sensor: custom questions left the direct declaration (its schema shrank)");
assert(typeof tools.sensor_ask?.execute === "function" && tools.sensor_ask.exposure === "codemode", "sensor_ask registered as codemode-only");

const agent = mkdtempSync(join(tmpdir(), "sensor-split-agent-"));
process.env.PI_CODING_AGENT_DIR = agent;
const dir = mkdtempSync(join(tmpdir(), "sensor-split-repo-"));
const file = join(dir, "doc.md");
writeFileSync(file, ["# Doc", "", "Short intro.", "", "## Keep", "", "A section to keep.", "", "## Drop", "", "A section to drop.", "", "## Merge", "", "A section to merge."].join(NL));

let calls = 0;
const seen = [];
const fakeRegistry = {
	getAvailableOfType: () => [{ provider: "fake", id: "decider" }],
	classify: async (_model, context) => {
		calls++;
		const answers = {};
		for (const key of Object.keys(context.questions)) {
			const [qid, j] = key.split("__");
			answers[key] = qid === "importance" ? { type: "score", score: Number(j) + 2, confidence: 0.9 } : { type: "choice", choice: ["keep", "summarize", "merge"][Number(j)] ?? "archive", probabilities: { x: 1 }, confidence: 0.9 };
		}
		seen.push(context.state);
		return { stopReason: "stop", answers, usage: { totalTokens: 100 } };
	},
};
const ctx = { cwd: dir, modelRegistry: fakeRegistry };
const run = (source, options = {}) => tools.sensor.execute("call", { source: { paths: [file], images: false, ...source }, preset: "md_quality", options: { list: "none", model: "fake/decider", ...options } }, undefined, undefined, ctx);

let r = await run({ splitBy: "heading" }, { cache: false });
let s = r.structuredContent;
assert(s.items === 4 && s.calls === 1 && calls === 1 && s.text === 4, `four sections, one batched call: items ${s.items}, calls ${s.calls}`);
assert(s.rows.map((x) => x.id.split("/").pop()).join(" ") === "doc.md#Doc@1 doc.md#Keep@5 doc.md#Drop@9 doc.md#Merge@13", `ids are path#heading@line with forward slashes: ${s.rows.map((x) => x.id.split("/").pop()).join(" ")}`);
assert(s.rows[1].answers.importance.score === 3 && s.rows[1].answers.action.choice === "summarize", `answers return to their sections: ${JSON.stringify(s.rows[1].answers)}`);
assert(Object.keys(seen[0]).length === 4 && seen[0].item1.section === "Keep" && /A section to keep\./.test(seen[0].item1.text) && seen[0].item1.line === 5, "the model receives each section with its heading, line and text");
assert(/importance/.test(JSON.stringify(s.questions)) && /archive/.test(JSON.stringify(s.questions)), "the md_quality questions travel with the summary");

r = await run({}, { cache: false });
assert(r.structuredContent.items === 1 && r.structuredContent.calls === 1, "without splitBy the file is one item, as before");
// sensor_ask: the same engine with a custom question set, from codemode
const ask = await tools.sensor_ask.execute("call", { source: { paths: [file], images: false }, questions: { tone: { type: "choice", instructions: "Tone of the text?", criteria: { warm: "warm", cold: "cold" } } }, options: { model: "fake/decider", cache: false } }, undefined, undefined, ctx);
assert(ask.structuredContent.items === 1 && ask.structuredContent.rows?.[0]?.answers?.tone?.type === "choice", `sensor_ask runs a custom question set (${JSON.stringify(ask.structuredContent.rows?.[0]?.answers ?? null).slice(0, 80)})`);

// --- the cache: a rerun is served from it; an edit inside one section re-asks that section only
calls = 0;
await run({ splitBy: "heading" });
const first = calls;
calls = 0;
r = await run({ splitBy: "heading" });
assert(first === 1 && calls === 0 && r.structuredContent.cached === 4, `a rerun comes from the cache: ${r.structuredContent.cached} cached, ${calls} calls`);
writeFileSync(file, ["# Doc", "", "Short intro, edited.", "", "## Keep", "", "A section to keep.", "", "## Drop", "", "A section to drop.", "", "## Merge", "", "A section to merge."].join(NL));
calls = 0;
r = await run({ splitBy: "heading" });
assert(calls === 1 && r.structuredContent.cached === 3, `an edit in the intro re-asks that section only: ${r.structuredContent.cached} cached, ${calls} call`);
assert(Object.keys(seen.at(-1)).length === 1 && seen.at(-1).item0.text.includes("edited"), "the live call carries the edited section alone");
writeFileSync(join(dir, "other.md"), ["# Other", "", "Unrelated."].join(NL));
calls = 0;
r = await tools.sensor.execute("call", { source: { paths: [join(dir, "other.md")], images: false, splitBy: "heading" }, preset: "md_quality", options: { list: "none", model: "fake/decider" } }, undefined, undefined, ctx);
assert(calls === 1 && r.structuredContent.items === 1 && r.structuredContent.cached === 0, "a new file is never served from another file's cache");
// exclude and include see the relative and the absolute path: a root-anchored pattern works on a directory source
calls = 0;
r = await tools.sensor.execute("call", { source: { paths: [dir], images: false, splitBy: "heading", include: "[.]md$", exclude: "^other" }, preset: "md_quality", options: { list: "none", model: "fake/decider" } }, undefined, undefined, ctx);
assert(r.structuredContent.items === 4 && r.structuredContent.rows.every((x) => !/[\\/]other\.md/.test(x.id)), `exclude with a root anchor drops other.md from a directory source: ${r.structuredContent.items} items`);

rmSync(dir, { recursive: true, force: true });
rmSync(agent, { recursive: true, force: true });
rmSync(outDir, { recursive: true, force: true });
console.log("all assertions passed");
process.exit(0);
