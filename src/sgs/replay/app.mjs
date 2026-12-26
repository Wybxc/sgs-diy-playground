import { bindPolicy, bindReport, locateHash, openTrace, readJson, unpack } from "./trace.mjs";
import { describe, family, matches, seatName } from "./scene.mjs";
import { drawRoutes, esc, icon, paintTable, pilesPanel } from "./table.mjs";
import { inspection, playerView, provenance, reportView, stateLabel } from "./inspect.mjs";

const el = id => document.getElementById(id);
const on = (id,event,fn) => el(id).addEventListener(event,fn);
const rowHeight = 68;
let game = null, rows = [], policy = null, report = null;
let position = 0, state, pane = "log", player = 1;
let filter = "scene", hits = [], scenes = [];
let timer = null, toastTimer, generation = 0;

function notify(message) {
  el("toast").textContent = message;
  el("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(()=>el("toast").hidden = true,5500);
}

function popup(title,html) {
  pause();
  el("modal-title").textContent = title;
  el("modal-content").innerHTML = html;
  el("modal-content").scrollTop = 0;
  if (!el("modal").open) el("modal").showModal();
}
function showSource() {
  if (game) popup("轨迹来源",provenance(game,policy,report));
}
on("source","click",showSource);
on("piles","click",()=>popup("公共牌区与牌堆 · 全知",pilesPanel(game,state)));
on("privacy","click",()=>popup("仅限离线全知分析",`
  <p>本页含隐藏身份、所有手牌、牌堆顺序、已记录的候选和策略样本。保存或分享 HTML 会带上完整内嵌文件，索引和报告可能涉及其他局。</p>
  <p>旧轨迹无法逐帧恢复某个角色当时的全部合法观察。本工具不提供角色视角，点选座位只会查看其全知状态。请勿将此数据作为运行中策略输入。</p>
  <p>数据仅在本机读取，不连接网络，不加载扩展，不执行策略或规则。</p>`));
on("help","click",()=>popup("回放操作",`
  <h3>打开本地轨迹</h3>
  <p>拖入一份语义轨迹 JSON 或 JSON.GZ，可同时选中同次运行的 study.json 或 supervision.json 和 analysis.json。也可稍后单独添加配套文件。</p>
  <h3>查看变化</h3>
  <p>空格播放或暂停，← / → 按原始记录单步，Shift 加方向键切回合。Home 读初态，End 读最后一帧。进度条按原始序号定位，右下输入序号后回车。</p>
  <p>牌局节奏展示主要动作、询问和转折。仅筛选结果按当前匹配项播放。跳过的记录仍全部应用。牌桌总是显示该条记录应用后的状态。</p>
  <h3>定位与查证</h3>
  <p>搜索支持空格组合、#565、事件 e173、决定 d43、发动 i5、结算 r33、用牌 u13、牌效果 x69 或规则效果 f1。决策搜索包含未选候选。筛选角色基于明确涉及的座位。</p>
  <p>点记录定位，点右箭头或中央链接查看结算。点击座位查手牌、技能实例和标记。身份和牌区均为全知信息。诊断页仅显示已匹配本局的报告定位和已保存解释。</p>
  <p>定位链接带解压后原始 JSON 的 SHA-256。只在打开同一份轨迹时有效。动态打开的文件不会写回 HTML。</p>`));

function lowerBound(list,n) {
  let a=0,b=list.length;
  while (a<b) {
    const m = Math.floor((a+b)/2);
    if (list[m]<n) a=m+1;
    else b=m;
  }
  return a;
}
function adjacent(list,dir) {
  return list[dir > 0 ? lowerBound(list,position+1) : lowerBound(list,position)-1];
}
function toTurn(dir) {
  const turn = game.frames[position]?.turn ?? 0;
  if (dir < 0) seek(game.turns.findLast(v=>v.turn<turn)?.seq ?? 0);
  else seek(game.turns.find(v=>v.turn>turn)?.seq ?? game.limit);
}

function logWindow() {
  if (!game || pane!=="log") return;
  const list = el("log-scroll"), canvas = el("log-rows");
  canvas.style.height = hits.length*rowHeight+"px";
  if (!hits.length) {
    canvas.innerHTML = '<p class="no-results">没有匹配的记录，试试切换到「全部」或清除筛选。</p>';
    return;
  }
  const start = Math.max(0,Math.floor(list.scrollTop/rowHeight)-5);
  const end = Math.min(hits.length,Math.ceil((list.scrollTop+list.clientHeight)/rowHeight)+5);
  const lines = [];
  for (let i=start; i<end; i++) {
    const n = hits[i], row = rows[n], current = n===position;
    const category = row.label || (row.key ? "转折" : family[row.kind]);
    const meta = [category, row.tag !== category && row.tag, row.tags[0]].filter(Boolean).join(" · ");
    const tone = row.key ? "critical" : row.skill ? "skill" : row.kind;
    lines.push(`<div class="entry ${tone}${current ? " current" : ""}" style="top:${i*rowHeight}px" data-entry="${n}">
      <button data-jump="${n}" aria-current="${current}" title="${esc(row.text)}">
        <span class="record-top"><b>#${n}</b><span>${esc(meta)}</span></span>
        <span class="record-title">${esc(row.text)}</span>
      </button>
      <button data-go="${n}" title="查看结算" aria-label="查看第 ${n} 条结算">${icon("down")}</button>
    </div>`);
  }
  canvas.innerHTML = lines.join("");
}
function showHits() {
  const i = lowerBound(hits,position), current = hits[i]===position;
  el("match-count").textContent = "共 " + hits.length + " 条" +
    (current ? " · 第 " + (i+1) + " 条" : " · 当前不在筛选内");
  el("prev-hit").disabled = adjacent(hits,-1)==null;
  el("next-hit").disabled = adjacent(hits,1)==null;
  if (pane !== "log") return;
  const list = el("log-scroll");
  el("log-rows").style.height = hits.length*rowHeight+"px";
  list.scrollTop = Math.max(0,(i+.5)*rowHeight-list.clientHeight*.42);
  logWindow();
}
function applyFilters() {
  const person = Number(el("person").value);
  const value = el("query").value;
  hits = rows.filter(row=>matches(row,filter,person,value)).map(row=>row.seq);
  for (const b of el("filters").querySelectorAll("button")) {
    b.setAttribute("aria-pressed",String(b.dataset.filter===filter));
  }
  showHits();
}
function drawPanel(reset=false) {
  const showLog = pane==="log";
  el("log").hidden = !showLog;
  el("inspect").hidden = showLog;
  for (const b of el("tabs").querySelectorAll("button")) {
    b.setAttribute("aria-pressed",String(b.dataset.tab===pane));
  }
  if (showLog) showHits();
  else {
    const panel = el("inspect");
    if (pane === "detail") panel.innerHTML = inspection(game,state,rows,position,policy);
    if (pane === "player") panel.innerHTML = playerView(game,state,player,position);
    if (pane === "report" && reset) panel.innerHTML = reportView(game,rows,policy,report);
    if (reset || pane === "detail") panel.scrollTop = 0;
  }
}
function setPane(tab) {
  pane=tab;
  drawPanel(true);
  document.querySelectorAll(".seat").forEach(node=>
    node.classList.toggle("selected",tab==="player" && Number(node.dataset.player)===player));
}
function showStatus() {
  const row = rows[position], frame = game.frames[position];
  const note = game.problem || !game.terminal || !game.cards.size;
  let caption = row.tags.join(" · ");
  if (frame?.resolution != null && row.kind !== "resolution") caption += "　结算 r"+frame.resolution;
  if (game.doc.schema_version < 18) caption += game.cards.size ? "　旧版回合记录" : "　旧版缺少牌面目录";
  const won = game.terminal && position>=game.terminal.seq;
  const summary = won ? rows[game.terminal.seq].text : stateLabel(game);
  el("status").innerHTML = `<b class="${note ? "warn" : ""}"><i class="point"></i>${esc(summary)}</b>
    <span class="summary">${esc(caption)}</span>
    <button data-tab="detail">${esc(family[row.kind])} · #${position} ›</button>`;
}
function seek(seq,{auto=false,reset=false}={}) {
  if (!auto) pause();
  if (!game || seq==null) return;
  if (!Number.isSafeInteger(seq) || seq<0 || seq>game.limit) {
    notify("有效记录范围为 0 – " + game.limit);
    el("number").value=String(position);
    return;
  }
  position=seq;
  state=game.at(seq);
  paintTable(game,state,rows[seq],pane==="player" ? player : null);
  showStatus();
  el("timeline").value=String(seq);
  el("timeline").style.setProperty("--progress",(game.limit ? 100*seq/game.limit : 0)+"%");
  el("number").value=String(seq);
  el("prev").disabled = el("prev-turn").disabled = seq===0;
  el("next").disabled = el("next-turn").disabled = seq===game.limit;
  drawPanel(reset);
}

function playState(running) {
  el("play").setAttribute("aria-label",running ? "暂停" : "播放");
  el("play").innerHTML=icon(running ? "pause" : "play-symbol");
}
function pause() {
  if (timer!==null) clearTimeout(timer);
  timer=null;
  playState(false);
}
function schedule() {
  const mode = el("pace").value;
  const delay = mode==="all" ? 460 : 1000;
  timer=setTimeout(()=>{
    const next = mode==="all" ? position+1 : mode==="filter" ? adjacent(hits,1) :
      adjacent(scenes,1) ?? game.limit;
    if (next==null || next>game.limit || next===position) return pause();
    seek(next,{auto:true});
    if (next===game.limit || (mode==="filter" && next===hits.at(-1))) pause();
    else schedule();
  },delay/Number(el("speed").value));
}
function play() {
  if (!game || !game.limit) return;
  if (timer!==null) return pause();
  if (el("pace").value==="filter") {
    if (!hits.length) return notify("当前没有匹配记录");
    if (adjacent(hits,1)==null) seek(hits[0]);
    if (adjacent(hits,1)==null) return;
  } else if (position===game.limit) seek(0);
  playState(true);
  schedule();
}
on("play","click",play);
for (const key of ["speed","pace"]) on(key,"change",()=>{
  if (timer!==null) { pause(); play(); }
});
on("prev","click",()=>seek(position-1));
on("next","click",()=>seek(position+1));
on("prev-turn","click",()=>toTurn(-1));
on("next-turn","click",()=>toTurn(1));
on("turn","change",()=>seek(game.turns.find(t=>t.turn===Number(el("turn").value))?.seq ?? 0));
on("timeline","input",()=>seek(Number(el("timeline").value)));
on("seek","submit",e=>{
  e.preventDefault();
  const text=el("number").value.trim();
  seek(/^\d+$/.test(text) ? Number(text) : NaN);
});
on("log-scroll","scroll",logWindow);
on("person","change",()=>{pause(); applyFilters();});
on("query","input",()=>{
  pause();
  if (/(^|\s)(?:#|[edirfux])\d+($|\s)/i.test(el("query").value)) filter="all";
  applyFilters();
});
on("query","keydown",e=>{
  if (e.key==="Enter") seek(e.shiftKey ? adjacent(hits,-1) ?? hits.at(-1) : adjacent(hits,1) ?? hits[0]);
});
on("prev-hit","click",()=>seek(adjacent(hits,-1)));
on("next-hit","click",()=>seek(adjacent(hits,1)));
on("follow","click",()=>{
  if (!hits.includes(position)) {
    filter="all";
    el("person").value="";
    el("query").value="";
    applyFilters();
  } else showHits();
});
on("desk","click",e=>{
  const b = e.target.closest("button");
  if (!b) return;
  const data=b.dataset;
  if (data.tab) {pause(); setPane(data.tab);}
  if (data.player) {pause(); player=Number(data.player); setPane("player");}
  if (data.info==="source") showSource();
  if (data.filter) {pause(); filter=data.filter; applyFilters();}
  if (data.filterPerson) {
    pause();
    el("person").value=data.filterPerson;
    el("query").value="";
    filter="all"; applyFilters(); setPane("log");
  }
  if (data.jump) seek(Number(data.jump));
  if (data.go) {
    pane="detail";
    seek(Number(data.go),{reset:true});
  }
});
document.addEventListener("keydown",e=>{
  if (!game || el("modal").open || e.ctrlKey || e.metaKey || e.altKey ||
      e.target.closest("input,select,textarea,[contenteditable]")) return;
  if (e.code==="Space" && !e.target.closest("button,summary")) {
    e.preventDefault();
    play();
  }
  if (e.key==="ArrowRight" || e.key==="ArrowLeft") {
    e.preventDefault();
    const dir=e.key==="ArrowRight" ? 1 : -1;
    if (e.shiftKey) toTurn(dir);
    else seek(Math.min(game.limit,Math.max(0,position+dir)));
  }
  if (e.key==="Home" || e.key==="End") {e.preventDefault(); seek(e.key==="Home" ? 0 : game.limit);}
});
document.addEventListener("visibilitychange",()=>{if (document.hidden) pause();});
new ResizeObserver(()=>{
  if (!game) return;
  drawRoutes(rows[position]);
  logWindow();
}).observe(el("table"));

function openFragment() {
  if (!game || !location.hash) return false;
  try {
    const n = locateHash(game,location.hash);
    if (n==null) return false;
    pane="detail";
    seek(n,{reset:true});
    return true;
  } catch (err) {
    notify(err.message);
    return false;
  }
}
window.addEventListener("hashchange",openFragment);
on("link","click",async()=>{
  pause();
  const url=new URL(location.href);
  url.hash="trace="+game.hash+"&seq="+position;
  try {
    await navigator.clipboard.writeText(url.href);
    notify("已复制定位链接 · 需打开同一份轨迹");
  } catch {
    popup("复制定位链接",`<p>请在相同路径打开同一份轨迹。未内嵌的文件需重新选择。</p><pre>${esc(url.href)}</pre>`);
  }
});

function initialise(seq) {
  el("empty").hidden=true;
  el("desk").hidden=false;
  el("source").disabled=false;
  const {doc,limit,turns} = game;
  const labels=game.at(limit);
  el("file-title").textContent="种子 " + doc.seed + "　·　" + doc.records.length + " 条记录　·　v" + doc.schema_version;
  el("file-title").title=doc.game_id;
  el("timeline").max=String(limit);
  el("timeline").disabled=el("play").disabled=!limit;
  el("total").textContent="/ "+limit;
  el("turn").innerHTML='<option value="0">初始阶段</option>' + turns.map(t=>
    `<option value="${t.turn}">第 ${t.turn} 回合 · ${esc(seatName(labels,t.actor))}</option>`).join("");
  el("person").innerHTML='<option value="">全部角色</option>' +
    Object.keys(labels.players).map(k=>
      `<option value="${esc(k)}">${esc(labels.players[k].seat)} · ${esc(seatName(labels,k))}</option>`).join("");
  scenes=rows.filter(row=>row.scene).map(row=>row.seq);
  const tick = (n,major) =>
    `<i class="${major ? "turning" : ""}" style="left:${100*n/limit}%"></i>`;
  el("ticks").innerHTML=turns.map(x=>tick(x.seq,false)).join("") +
    rows.filter(r=>r.death).map(r=>tick(r.seq,true)).join("");
  el("query").value="";
  filter="scene";
  player=Number(Object.keys(labels.players)[0]);
  pane=report && seq==null ? "report" : "log";
  position=0;
  applyFilters();
  if (!openFragment()) seek(seq!=null && seq<=limit ? seq : 0,{reset:true});
}

// No filename conventions are required. Bind any sidecars before replacing the
// old game. A failed drop never leaves a new report paired with stale state.
async function loadFiles(files,seq=null) {
  const token = ++generation;
  pause();
  el("app").setAttribute("aria-busy","true");
  try {
    const parts = new Map();
    for (const input of files) {
      const bytes = await unpack(new Uint8Array(await input.arrayBuffer()));
      const obj = readJson(bytes);
      const type = Array.isArray(obj?.records) ? "trace" :
        Array.isArray(obj?.runs) ? "index" : obj?.schema==="sgs.trace-report/1" ? "report" : null;
      if (!type || (input.hint && type!==input.hint)) throw new Error("请选择语义轨迹、逐局索引或分析报告");
      if (parts.has(type)) throw new Error("每次只能加载一局，且每类文件只可选择一份");
      parts.set(type,bytes);
    }
    const fresh = parts.has("trace");
    const next = fresh ? await openTrace(parts.get("trace")) : game;
    if (!next) throw new Error("请先打开一份语义轨迹");
    const nextRows = fresh ? describe(next) : rows;
    const index = parts.has("index") ? await bindPolicy(next,parts.get("index")) : fresh ? null : policy;
    const analysis = parts.has("report") ? await bindReport(next,index,parts.get("report")) :
      fresh || parts.has("index") ? null : report;
    if (token!==generation) return;
    game=next;
    rows=nextRows;
    policy=index;
    report=analysis;
    el("toast").hidden = true;
    if (fresh) initialise(seq);
    else setPane("report");
  } catch (e) {
    if (token!==generation) return;
    const reason = e instanceof SyntaxError ? "JSON 不完整或格式错误，无法验证记录边界" : e.message;
    popup("无法读取文件",`<p>${esc(reason)}</p><p>可单独打开原始轨迹，或重新选择与本局相符的索引和报告。</p>`);
  } finally {
    if (token===generation) el("app").removeAttribute("aria-busy");
  }
}
for (const id of ["open","pick"]) on(id,"click",()=>{pause(); el("files").click();});
on("files","change",()=>{
  if (el("files").files.length) loadFiles([...el("files").files]);
  el("files").value="";
});
window.addEventListener("dragover",e=>{
  e.preventDefault();
  if (e.dataTransfer.types.includes("Files")) el("drop").hidden=false;
});
window.addEventListener("dragleave",e=>{if (e.relatedTarget===null) el("drop").hidden=true;});
window.addEventListener("drop",e=>{
  e.preventDefault();
  el("drop").hidden=true;
  if (e.dataTransfer.files.length) loadFiles([...e.dataTransfer.files]);
});
const archive = JSON.parse(el("archive").textContent);
if (archive.files.length) {
  const inputs=archive.files.map(({type,data})=>({
    hint:type, arrayBuffer:()=>Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer,
  }));
  loadFiles(inputs,archive.start);
}
