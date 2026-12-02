import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><body></body>");
globalThis.window = dom.window;
globalThis.document = dom.window.document;

try {
  const { default: mermaid } = await import("mermaid");
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
  const root = new URL("../case-studies/", import.meta.url);
  const folders = (await readdir(root, { withFileTypes: true }))
    .filter((entry) => entry.isDirectory()).map((entry) => entry.name).sort();
  assert.equal(folders.length, 5, "Expected five study directories");
  let total = 0;
  for (const folder of folders) {
    const text = await readFile(new URL(`${folder}/README.md`, root), "utf8");
    const blocks = [...text.matchAll(/^\x60\x60\x60mermaid[^\S\r\n]*\r?\n([\s\S]*?)^\x60\x60\x60[^\S\r\n]*\r?$/gm)];
    const types = new Set();
    for (const [, body] of blocks) {
      try {
        const { diagramType } = await mermaid.parse(body);
        types.add(diagramType);
      } catch (error) {
        throw new Error(`${folder}: ${error.message}`, { cause: error });
      }
    }
    assert.ok([...types].some((type) => type.includes("flowchart")) && types.has("sequence"),
      `${folder} must parse as flowchart and sequence diagrams`);
    total += blocks.length;
    console.log(`${folder}: ${blocks.length} parsed diagram(s), ${[...types].join(", ")}`);
  }
  await assert.rejects(() => mermaid.parse("flowchart LR\n  A -->"));
  console.log(`Mermaid parsed ${total} diagrams and rejected one invalid fixture.`);
} finally {
  dom.window.close();
}
