// Test our local, generated viewer in an isolated Chromium profile. No server,
// network, remote debugging port, installed extensions or browser dependencies.
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { gunzipSync } from "node:zlib";

const {values} = parseArgs({options:{browser:{type:"string"}, screenshots:{type:"string"}}});
const executable = values.browser ?? (process.platform === "darwin" ?
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" : "google-chrome");
const dir = mkdtempSync(join(tmpdir(),"sgs-replay-"));
const run = (...args) => execFileSync(resolve(".venv/bin/sgs-replay"),args);
const demo = join(dir,"demo.html");
const result = resolve("experiments/results");
const reference = join(result,"reference_draft/evaluation/uniform");
const sample = join(reference,"1228358.trace.json.gz");
const index = join(reference,"study.json.gz"), report = join(reference,"analysis.json.gz");
const old = join(result,"trace_cases/partial_response/match.trace.json.gz");
const failure = join(result,"trace_cases/dead_source/before/traces/1227093.trace.json.gz");
const cap = join(result,"reference_draft/development/uniform/1228205.trace.json.gz");
const example = join(result,"trace_cases/multimaterial_nullification/after.trace.json.gz");

function browser() {
  const proc = spawn(executable,[
    "--headless","--disable-gpu","--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-extensions","--disable-sync",
    "--host-resolver-rules=MAP * ~NOTFOUND","--remote-debugging-pipe",
    "--user-data-dir="+join(dir,"profile"),"about:blank",
  ],{stdio:["ignore","ignore","pipe","pipe","pipe"]});
  const errors=[], pending=new Map();
  let id=0, buffer="", stderr="";
  proc.stderr.on("data",b=>{stderr+=b.toString();});
  const exit = new Promise(done=>proc.once("close",done));
  const fail = reason => {
    for (const item of pending.values()) item.reject(reason);
    pending.clear();
  };
  proc.on("error",fail);
  proc.on("exit",()=>fail(new Error("Browser exited. " + stderr.slice(-600))));
  proc.stdio[4].setEncoding("utf8").on("data",chunk=>{
    const messages=(buffer+chunk).split("\0");
    buffer=messages.pop();
    for (const msg of messages) {
      const value=JSON.parse(msg);
      if (value.method==="Runtime.exceptionThrown") {
        const issue=value.params.exceptionDetails;
        errors.push(issue.exception?.description ?? issue.text);
      }
      if (value.method==="Network.requestWillBeSent" && !value.params.request.url.startsWith("file:")) {
        errors.push("Unexpected request: " + value.params.request.url.slice(0,100));
      }
      const item=pending.get(value.id);
      if (item) {
        if (value.error) item.reject(new Error(value.error.message));
        else item.resolve(value.result);
        pending.delete(value.id);
      }
    }
  });
  const send = (method,params={},sessionId) => new Promise((resolve,reject)=>{
    const key=++id;
    const timer=setTimeout(()=>{pending.delete(key);reject(new Error("Timeout in "+method));},15000);
    pending.set(key,{
      resolve:data=>{clearTimeout(timer);resolve(data);},
      reject:e=>{clearTimeout(timer);reject(e);},
    });
    proc.stdio[3].write(JSON.stringify({id:key,method,params,sessionId})+"\0");
  });
  return {errors,send,async close(){
    if (proc.exitCode===null && proc.pid) {
      await send("Browser.close").catch(()=>proc.kill());
      await exit;
    }
  }};
}

async function verify(client) {
  const {send,errors}=client;
  console.log((await send("Browser.getVersion")).product);
  const {targetId} = await send("Target.createTarget",{url:"about:blank"});
  const {sessionId}=await send("Target.attachToTarget",{targetId,flatten:true});
  const call=(method,params)=>send(method,params,sessionId);
  await call("Page.enable");
  await call("Runtime.enable");
  await call("Network.enable");
  const evaluate=async expression=>{
    const {result,exceptionDetails}=await call("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  const $ = selector=>`document.querySelector(${JSON.stringify(selector)})`;
  const click = selector=>evaluate(`${$(selector)}.click()`);
  const content = selector=>evaluate(`${$(selector)}.innerText`);
  const value = selector=>evaluate(`${$(selector)}.value`);
  async function ready(expr) {
    for (let i=0;i<160;i++) {
      assert.deepEqual(errors,[]);
      if (await evaluate(expr)) return;
      await delay(50);
    }
    throw new Error("Timed out: "+expr+" · "+(await content("body")).slice(-500));
  }
  async function size(width,height) {
    await call("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:false});
    await delay(80);
  }
  async function screenshot(name) {
    if (!values.screenshots) return;
    mkdirSync(values.screenshots,{recursive:true});
    await delay(280);
    if (name==="demo") {
      const {data}=await call("Page.captureScreenshot",{format:"jpeg",quality:92});
      writeFileSync(join(values.screenshots,"desktop.jpg"),Buffer.from(data,"base64"));
    }
    const {data}=await call("Page.captureScreenshot",{format:"png"});
    writeFileSync(join(values.screenshots,name+".png"),Buffer.from(data,"base64"));
  }
  const navigate=async(path,hash="")=>{
    const url=pathToFileURL(path).href+hash;
    await call("Page.navigate",{url});
    await ready(`location.href===${JSON.stringify(url)} && document.readyState==='complete' && !document.querySelector('#app[aria-busy]')`);
  };
  const input=(selector,text,event="input")=>evaluate(`(()=>{
    const el=${$(selector)};el.value=${JSON.stringify(String(text))};
    el.dispatchEvent(new Event("${event}",{bubbles:true}));
  })()`);
  const seek=async n=>{
    await input("#number",n);
    await evaluate("document.querySelector('#seek').requestSubmit()");
    assert.equal(await value("#timeline"),String(n));
  };
  const load=async(...files)=>{
    const {root}=await call("DOM.getDocument");
    const {nodeId}=await call("DOM.querySelector",{nodeId:root.nodeId,selector:"#files"});
    await call("DOM.setFileInputFiles",{nodeId,files});
    await ready("!document.querySelector('#app[aria-busy]')");
  };

  await size(1440,900);
  await navigate(demo);
  await screenshot("demo");
  assert.equal(await value("#timeline"),"565");
  assert.equal(await evaluate("document.querySelectorAll('.seat').length"),8);
  assert.match(await content("#center"),/火攻/);
  assert.match(await content(".seat.active"),/郭嘉/);
  assert.match(await content(".seat.target"),/曹操/);
  for (const [width,height] of [[1280,720],[1040,735],[390,850]]) {
    await size(width,height);
    await screenshot("table-"+width);
  }
  await size(1440,900);
  await click(".center-link");
  assert.match(await content("#inspect"),/铁索连环 ♣10 #131/);
  await screenshot("detail");
  const count=selector=>evaluate(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const shown=selector=>evaluate(`!!${$(selector)}?.getClientRects().length`);
  const assertion=(selector,word)=>evaluate(`${$(selector)}.textContent.includes(${JSON.stringify(word)})`);
  assert.equal(await count("#ticks i.turning"),6);
  await click("#prev");
  assert.equal(await value("#timeline"),"564");
  await click("#next");
  assert.equal(await value("#timeline"),"565");
  await click("#next-turn");
  assert.equal(await value("#timeline"),"587");
  await click("#prev-turn");
  assert.equal(await value("#timeline"),"401");
  await input("#turn",1,"change");
  assert.equal(await value("#timeline"),"207");
  await click("#tabs [data-tab=log]");
  await click("#filters [data-filter=skill]");
  await input("#person",3,"change");
  await input("#query","胜论");
  assert.match(await content("#match-count"),/21 条/);
  await click("#next-hit");
  assert.ok(Number(await value("#timeline"))>207);
  await input("#person","","change");
  await input("#query","d334");
  assert.match(await content("#match-count"),/共 1 条/);
  await click('#log [data-go="4830"]');
  assert.match(await content("#inspect"),/胜论 · 实例 18/);
  assert.match(await content("#inspect"),/无懈可击/);
  assert.equal(await count("#inspect .chosen"),1);
  await screenshot("decision");
  await click('#inspect [data-go="531"]');
  assert.match(await content("#inspect"),/获得技能/);
  await click('[data-player="1"]');
  assert.match(await content("#inspect"),/胜论 · 18/);
  await click("#prev");
  assert.doesNotMatch(await content("#inspect"),/胜论 · 18/);
  await seek(4843);
  await click("#tabs [data-tab=detail]");
  assert.match(await content("#inspect"),/抵消链/);
  assert.match(await content("#inspect"),/诸葛连弩/);
  await seek(1091);
  assert.equal(await count("#inspect .level"),4);
  assert.equal(await count(".seat.dead"),1);
  await seek(5120);
  assert.equal(await count(".seat.dead"),6);
  assert.match(await content("#status"),/胜出/);
  await screenshot("end");
  await seek(5113);
  assert.equal(await count(".seat.dead"),5);
  await seek(1081);
  assert.equal(await count(".seat.dead"),0);
  await input("#timeline",565);
  assert.equal(await value("#number"),"565");
  await click("#piles");
  assert.match(await content("#modal-content"),/处理区 · 2/);
  await click("#modal button");
  await click("#privacy");
  assert.match(await content("#modal-content"),/隐藏身份/);
  await click("#modal button");
  await click("#tabs [data-tab=log]");
  await click("#follow");
  await input("#speed",16,"change");
  await input("#pace","all","change");
  await click("#play");
  await ready("Number(document.querySelector('#timeline').value)>565");
  await click("#play");
  const paused=await value("#timeline");
  await delay(135);
  assert.equal(await value("#timeline"),paused);
  await input("#query","胜论");
  await click("#filters [data-filter=decision]");
  await input("#pace","filter","change");
  await click("#play");
  await ready(`Number(document.querySelector('#timeline').value)>${paused}`);
  await click("#play");
  assert.ok(await shown(".entry.current.decision") || await shown(".entry.current.skill"));
  await load(old);
  assert.match(await content("#status"),/旧版缺少牌面目录/);
  await seek(1996);
  await screenshot("legacy");
  assert.match(await content("#center"),/闪/);
  await input("#query","x69");
  assert.match(await content("#match-count"),/共 5 条/);
  await click('#log [data-go="2008"]');
  assert.match(await content("#inspect"),/关联牌效果 · x69/);
  await click('#inspect [data-go="1992"]');
  assert.match(await content("#inspect"),/同一规则效果/);
  await click('#inspect [data-go="2013"]');
  assert.equal(await value("#timeline"),"2013");
  const supervised = join(result,"replay_workflow");
  await load(...["1227905.trace","supervision","analysis"].map(n=>join(supervised,n+".json.gz")));
  assert.match(await content("#inspect"),/296 条定位/);
  await seek(332);
  await click("#tabs [data-tab=detail]");
  assert.match(await content("#inspect"),/avoid_funding_self_attack/);
  await screenshot("support");
  await seek(339);
  assert.match(await content("#inspect"),/提供者/);
  assert.match(await content('[data-seat="3"]'),/提供牌/);
  await seek(346);
  assert.match(await content("#inspect"),/所在发动/);
  assert.doesNotMatch(await content("#inspect"),/技能 ID/);
  await load(join(result,"trace_cases/shared_name/1228501.trace.json.gz"));
  await seek(371);
  assert.match(await content("#center"),/郭嘉〔4〕/);
  await click('[data-player="4"]');
  assert.match(await content("#inspect"),/diy.user_design.guo_jia/);
  await click('[data-player="6"]');
  assert.match(await content("#inspect"),/standard.guo_jia/);
  await click('#tabs [data-tab="report"]');
  assert.match(await content("#inspect"),/controlled-allocation/);
  await screenshot("environment");
  await load(failure);
  assert.match(await content("#status"),/规则异常/);
  await click("#tabs [data-tab=report]");
  assert.match(await content("#inspect"),/rule-violation/);
  await load(cap);
  assert.match(await content("#status"),/预算上限/);
  await load(sample,index,report);
  assert.match(await content("#inspect"),/15 条定位/);
  await click('#inspect .metric [data-go="1350"]');
  assert.match(await content("#inspect"),/华佗 跳过出牌阶段/);
  await seek(21);
  assert.match(await content("#inspect"),/no_cognitive_contribution/);
  await seek(269);
  assert.match(await content("#inspect"),/资源估值/);
  await seek(989);
  await screenshot("reference");
  await click("#source");
  assert.match(await content("#modal-content"),/报告 SHA-256/);
  await click("#modal button");
  await load(example,index);
  await ready("document.querySelector('#modal').open");
  assert.match(await content("#modal-content"),/索引/);
  await click("#modal button");
  assert.equal(await value("#timeline"),"989");
  const raw=gunzipSync(readFileSync(example));
  const truncated=JSON.parse(raw);
  delete truncated.final_state;
  delete truncated.outcome;
  truncated.records=truncated.records.slice(0,570);
  const partialFile=join(dir,"partial.json");
  writeFileSync(partialFile,JSON.stringify(truncated));
  await load(partialFile);
  assert.match(await content("#status"),/记录前缀/);
  await seek(570);
  assert.doesNotMatch(await content("#status"),/胜出/);
  truncated.records[562].seq=600;
  writeFileSync(partialFile,JSON.stringify(truncated));
  await load(partialFile);
  assert.equal(await evaluate("document.querySelector('#timeline').max"),"562");
  assert.match(await content("#status"),/序号中断/);
  writeFileSync(partialFile,raw.subarray(0,2000));
  await load(partialFile);
  await ready("document.querySelector('#modal').open");
  assert.match(await content("#modal-content"),/JSON 不完整/);
  await click("#modal button");
  const linked=join(dir,"linked.html");
  run(sample,"--index",index,"--report",report,"-o",linked);
  await navigate(linked,"#trace=630c075a35678eb572f146960b947a7f8dce4f0f570e9e0cd1539cb3342020c5&seq=1862");
  assert.equal(await value("#timeline"),"1862");
  assert.match(await content("#inspect"),/华佗/);
  await evaluate("location.hash='trace=bad&seq=2'");
  await ready("document.querySelector('#toast').innerText.includes('不符')");
  assert.equal(await value("#timeline"),"1862");
  assert.ok(await assertion("#file-title","1228358"));
  const evidenceDir=join(dir,"evidence");
  execFileSync(resolve(".venv/bin/sgs-env"),["analyze",join(result,"trace_cases/shared_name"),
    "--metric","experiments/metrics/first_play.py","--replay","1228501","--output-dir",evidenceDir]);
  await navigate(join(evidenceDir,"evidence.html"));
  assert.match(await content("body"),/胜论/);
  assert.equal(await count("article"),1);
  await screenshot("evidence");
  await size(390,850);
  assert.ok(await evaluate("document.body.scrollWidth <= innerWidth"));
  await size(1440,900);
  await click('a[href$="&seq=366"]');
  await ready("document.querySelector('#timeline')?.value === '366' && !document.querySelector('#app[aria-busy]')");
  assert.equal(await count(".seat"),8);
  await click("#tabs [data-tab=report]");
  assert.match(await content("#inspect"),/controlled-allocation/);
  assert.match(await content("#inspect"),/胜论/);
  await click('#inspect .metric [data-go="366"]');
  assert.match(await content("#inspect"),/胜论/);
  await screenshot("from-report");
  console.log("Verified seeks, previous/next turns, autoplay, decision links, grants, casualties, old schemas, caps, failures, truncation, index and report binding.");
  console.log("Loaded the eight-seat archive, material and target.");
}

let client;
try {
  run("--demo","-o",demo);
  client=browser();
  await verify(client);
  assert.deepEqual(client.errors,[]);
} finally {
  await client?.close();
  rmSync(dir,{recursive:true,force:true,maxRetries:4,retryDelay:150});
}
