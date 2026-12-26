// All game examples are saved production games. Mutated copies below test
// protocol failures only and are never counted as game evidence.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { applyPatch, bindPolicy, bindReport, locateHash, openTrace } from "../src/sgs/replay/trace.mjs";
import { describe, matches, selection } from "../src/sgs/replay/scene.mjs";
import { inspection, playerView, provenance, stateLabel } from "../src/sgs/replay/inspect.mjs";

const saved = name=>readFileSync(new URL("./results/"+name+".json.gz",import.meta.url));
const bytes = doc=>Buffer.from(JSON.stringify(doc));
const read = name=>JSON.parse(gunzipSync(saved(name)));
const demoFile = "trace_cases/multimaterial_nullification/after.trace";
const oldFile = "trace_cases/partial_response/match.trace";
const study = "replay_workflow/";
const demo = await openTrace(saved(demoFile));
const rows = describe(demo);
const game = await openTrace(saved(study+"1227905.trace"));
const index = await bindPolicy(game,saved(study+"supervision"));
const edit = async fn=>{
  const doc=structuredClone(demo.doc);
  fn(doc);
  return openTrace(bytes(doc));
};

test("materials, effective face and transferred skill instance remain distinct",()=>{
  const row=rows[565];
  assert.deepEqual(row.cards,[131,106]);
  assert.equal(row.logic,"火攻");
  assert.equal(row.instance,5);
  assert.equal(row.who,3);
  assert.deepEqual(row.ids,[1]);
  assert.equal(rows[4830].instance,18);
  const text = inspection(demo,demo.at(4830),rows,4830);
  assert.match(text,/data-go="531"/);
  assert.match(text,/诸葛连弩/);
  assert.doesNotMatch(playerView(demo,demo.at(530),1,530),/胜论 · 18/);
  assert.match(playerView(demo,demo.at(531),1,531),/胜论 · 18/);
  assert.deepEqual(demo.at(570).zones["processing:"],[131,106]);
  assert.deepEqual(demo.at(575).zones["discard:"].slice(-2),[131,106]);
  assert.deepEqual(demo.changes(532)[0],{
    path:["players","3","max_health"],op:"set",existed:true,before:3,after:2,
  });
  assert.match(inspection(demo,demo.at(4843),rows,4843),/抵消链/);
});

test("selectors match stable IDs exactly and the secondary player, even after death",()=>{
  assert.ok(matches(rows[565],"skill",1,"铁索连环 胜论 e173 u13"));
  assert.ok(!matches(rows[565],"all",0,"e17"));
  assert.ok(!matches(rows[565],"key",1,"胜论"));
  assert.deepEqual(rows.filter(r=>matches(r,"decision",1,"d334")).map(r=>r.seq),[4830]);
  assert.deepEqual(rows.filter(r=>r.death).map(r=>r.seq),[1082,1872,2333,3723,4670,5114]);
  assert.equal(demo.doc.records.filter(r=>r.timing==="death").length,5);
  assert.equal(demo.terminal.seq,5116);
  assert.equal(demo.frames[1091].resolution,84);
  assert.equal(demo.resolutions.get(84).open.parent,83);
  assert.equal(demo.frames[1092].resolution,83);
});

test("old decision metadata stays local to the option, separate from the missing catalog",async()=>{
  const t=await openTrace(saved(oldFile));
  const list=describe(t);
  assert.equal(t.cards.size,0);
  assert.equal(list[1996].localFaces[0].id,75);
  assert.equal(list[1999].localFaces.length,0);
  assert.deepEqual(list.filter(v=>matches(v,"all",0,"x69")).map(v=>v.seq),[1988,1992,2005,2008,2013]);
  assert.deepEqual(t.effects.get(10).map(v=>v.seq),[1992,2013]);
  const panel=inspection(t,t.at(2008),list,2008);
  assert.match(panel,/data-go="1992"/);
  assert.match(panel,/data-go="2013"/);
  assert.match(provenance(t),/未附/);
});

test("the same game ID and seed never justify linking policy samples across versions",async()=>{
  const earlier=await openTrace(saved("trace_cases/declared_targets/1227905.trace"));
  assert.equal(earlier.doc.game_id,game.doc.game_id);
  assert.equal(earlier.doc.seed,game.doc.seed);
  assert.notEqual(earlier.hash,game.hash);
  await assert.rejects(bindPolicy(earlier,saved(study+"supervision")),/摘要/);
  assert.equal(index.samples.size,55);
  assert.equal(index.samples.get(332).response_gate.mode,"avoid_funding_self_attack");
  assert.equal(selection(game.doc.records[331]).text,"不选择");
  assert.equal(selection(earlier.doc.records[331]).chosen[0].action.parameters.materials[0].id,139);
  const list=describe(game);
  assert.equal(list[339].provider,3);
  assert.ok(matches(list[339],"all",3,"杀"));
  assert.equal(list[346].skill,null);
  assert.equal(list[346].enclosing,"standard.jijiang");
  assert.match(inspection(game,game.at(332),list,332,index),/avoid_funding_self_attack/);
  const broken=read(study+"supervision");
  broken.runs[0].policy_telemetry.decision_rationale_samples[0].player=2;
  await assert.rejects(bindPolicy(game,bytes(broken)),/座位/);
});

test("report links require exact index bytes and trace coordinates",async()=>{
  const valid=await bindReport(game,index,saved(study+"analysis"));
  assert.equal(valid.links.length,296);
  assert.ok(valid.links.every(link=>link.seq<=game.limit));
  const changed=read(study+"analysis");
  const loc = changed.skills["diy.user_design.cao_cao.xian_dao"].evidence.offers.find(
    l=>l.game_id===game.doc.game_id);
  assert.equal(loc?.seq,1158);
  assert.equal(loc.decision_id,103);
  loc.decision_id++;
  await assert.rejects(bindReport(game,index,bytes(changed)),/定位/);
  await assert.rejects(bindReport(game,{hash:"bad"},saved(study+"analysis")),/摘要/);
  const url="#trace="+game.hash+"&seq=332";
  assert.equal(locateHash(game,url),332);
  assert.throws(()=>locateHash(demo,url),/摘要/);
  assert.throws(()=>locateHash(game,url+"&seq=1"),/有效范围/);
  assert.throws(()=>locateHash(game,url+"999"),/有效范围/);
});

test("caps, errors, partial documents, mismatched outcomes never render normal winners",async()=>{
  for (const path of ["reference_draft/development/uniform/1228205.trace",
                     "trace_cases/dead_source/before/traces/1227093.trace"]) {
    const t=await openTrace(saved(path));
    assert.equal(t.terminal,null);
    assert.match(stateLabel(t),/不计胜负/);
  }
  const partial=await edit(d=>{d.records.length=570;delete d.final_state;});
  assert.equal(partial.unclosed,2);
  assert.equal(partial.terminal,null);
  assert.equal(partial.resolutions.get(34).close,null);
  assert.deepEqual(partial.at(570),demo.at(570));
  for (const corrupt of [
    d=>{d.outcome.victory.winners=[1];},
    d=>{d.outcome.alive=[];},
    d=>{d.final_state.players[1].health=99;},
    d=>{d.outcome.error="interrupted";},
    d=>{d.outcome.stop_reason="max_phases";},
  ]) assert.equal((await edit(corrupt)).terminal,null);
});

test("broken record keeps only the validated prefix; corrupted catalog or version refuses load",async()=>{
  for (const corrupt of [
    d=>{d.records[561].operations.push({op:"delete",path:["players","missing"]});},
    d=>{d.records[561].seq=1;},
    d=>{d.records[561].kind="unknown";},
  ]) {
    const t=await edit(corrupt);
    assert.match(t.problem,/#562/);
    assert.deepEqual(t.at(t.limit),demo.at(561));
    assert.throws(()=>t.at(562));
  }
  const nested=await edit(d=>{d.records[568].parent=99;});
  assert.equal(nested.limit,568);
  assert.match(nested.problem,/父节点/);
  await assert.rejects(edit(d=>{d.scenario.card_catalog[0].rank=8;}),/摘要/);
  await assert.rejects(edit(d=>{d.schema_version=99;}),/版本/);
  await assert.rejects(edit(d=>{d.scenario.provenance.schemas.trace=16;}),/冲突/);
  await assert.rejects(openTrace(Buffer.from("{")),SyntaxError);
});

test("nulls, dotted mapping keys, own properties and copied values match the patch contract",()=>{
  const state={"a.b":[]};
  const insert={op:"insert",path:["a.b",0],value:{one:1}};
  applyPatch(state,[insert,{op:"set",path:["a.b",0,"one"],value:null},
    {op:"set",path:["__proto__"],value:{safe:"value"}}]);
  assert.equal(state["a.b"][0].one,null);
  assert.equal(insert.value.one,1);
  assert.equal(Object.getPrototypeOf(state),Object.prototype);
  assert.ok(Object.hasOwn(state,"__proto__"));
  assert.throws(()=>applyPatch({},[{op:"set",path:["__proto__","trick"],value:true}]));
  for (const path of [["a.b",-1],["a.b","0"],["a.b",1],["a.b",false],[]]) {
    assert.throws(()=>applyPatch(state,[{op:"set",path,value:null}]));
  }
});

test("analyst HTML escapes untrusted source strings and decision labels",async()=>{
  const hostile='<img src="https://invalid" onerror="throw Error()">';
  const t=await edit(d=>{
    d.records[4829].view.children[0].options[0].label=hostile;
    d.records[4829].view.prompt=hostile;
    d.scenario.content=hostile;
  });
  for (const html of [inspection(t,t.at(4830),describe(t),4830),provenance(t)]) {
    assert.ok(!html.includes("<img"));
    assert.match(html,/&lt;img/);
  }
});

test("stable IDs disambiguate names and a private offer does not assign a seat",async()=>{
  const t=await openTrace(saved("trace_cases/shared_name/1228501.trace"));
  const list=describe(t);
  assert.equal(t.environment.focus,5);
  assert.equal(t.general(4,371),"diy.user_design.guo_jia");
  assert.equal(t.general(6,371),"standard.guo_jia");
  assert.match(list[371].text,/郭嘉〔4〕/);
  assert.ok(matches(list[371],"all",4,"diy.user_design.guo_jia"));
  assert.ok(!matches(list[371],"all",6,"郭嘉"));
  const d=structuredClone(t.doc);
  d.scenario.environment.lock.manifest.settings.seeds.push(123);
  await assert.rejects(openTrace(bytes(d)),/环境清单摘要/);
  const draft=await openTrace(saved("reference_draft/evaluation/uniform/1228358.trace"));
  assert.equal(draft.general(1,21),null);
  assert.equal(draft.general(1,22),"standard.huang_gai");
  assert.equal(draft.identities.size,8);
});

test("environment links keep the exact allocation and distinguish tied policy estimates",async()=>{
  const file=new URL("./results/trace_cases/shared_name/environment.json",import.meta.url);
  const data=readFileSync(file);
  const t=await openTrace(saved("trace_cases/shared_name/1228501.trace"));
  const policy=await bindPolicy(t,data);
  const detail=inspection(t,t.at(366),describe(t),366,policy);
  assert.match(detail,/所选项与另一项同分/);
  assert.match(detail,/比较其他候选/);
  assert.match(detail,/diy.user_design.cao_cao.mou_ci.cognition/);
  assert.equal(policy.samples.get(366).score_snapshot.compared_options,396);
  const wrong=JSON.parse(data);
  wrong.runs[0].allocation.focus_seat=3;
  await assert.rejects(bindPolicy(t,bytes(wrong)),/分席策略/);
  const report={
    schema:"sgs.trace-report/1",
    dataset:{game_ids:[t.doc.game_id],seeds:[t.doc.seed]},
    environment:{index_sha256:policy.hash,lock_digest:"wrong"},
  };
  await assert.rejects(bindReport(t,policy,bytes(report)),/索引摘要/);
});
