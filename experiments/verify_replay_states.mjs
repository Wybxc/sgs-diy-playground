// The Python process supplies expected states but never supplies JS display data.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
import { applyPatch, openTrace } from "../src/sgs/replay/trace.mjs";

function sortedJson(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(sortedJson).join(",") + "]";
  return "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + sortedJson(v[k])).join(",") + "}";
}
const digest = data => createHash("sha256").update(sortedJson(data)).digest("hex");
const inputs = JSON.parse(readFileSync(0, "utf-8"));
let records = 0, transitions = 0, seeks = 0;
for (const {path, hashes, seeks: positions} of inputs) {
  const replay = await openTrace(readFileSync(path));
  const doc = replay.doc;
  const immutable = createHash("sha256").update(JSON.stringify(doc)).digest("hex");
  assert.equal(replay.problem, null, path);
  assert.equal(replay.limit, doc.records.length);
  assert(replay.finalMatches, path);
  const current = structuredClone(doc.initial_state);
  let hash = digest(current);
  assert.equal(hash, hashes[0]);
  const expected = [hash];
  for (const r of doc.records) {
    if (r.kind === "state") {
      applyPatch(current, r.operations);
      hash = digest(current);
      assert.equal(hash, hashes[r.seq], path + " #" + r.seq);
      transitions++;
    }
    expected.push(hash);
    records++;
  }
  for (const seq of positions) {
    const frame = replay.at(seq);
    assert.equal(digest(frame), expected[seq], path + " seek #" + seq);
    frame.players = "attempted external mutation";
    assert.notEqual(replay.at(seq).players, frame.players);
    seeks++;
  }
  assert.deepEqual(replay.at(replay.limit), doc.final_state);
  assert.equal(createHash("sha256").update(JSON.stringify(doc)).digest("hex"), immutable);
}
console.log({traces: inputs.length, records, transitions, seeks});
