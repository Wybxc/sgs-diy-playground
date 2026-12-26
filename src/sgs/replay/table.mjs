import { areas, face, faceName, lookup, phases, rank, roles, seatName, skillName, suit } from "./scene.mjs";

export const esc = value => String(value ?? "").replace(/[&<>"']/g, ch =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[ch]);
export const icon = id => `<svg class="ico" aria-hidden="true"><use href="#${esc(id)}"/></svg>`;
export function zone(s, kind, player="") {
  const value = s.zones?.[kind + ":" + player];
  return Array.isArray(value) ? value : null;
}
const colors = ["#b05c40","#957443","#719783","#788ea0","#977657","#a56c6b","#867895","#658993"];
// Small ink silhouettes are seat identifiers. The display does not infer a
// character's appearance, faction or identity from a seat.
function crest(n) {
  const hats = [
    "M18 26 15 14 23 16 32 6 40 16 49 14 45 27 32 21Z",
    "M17 29Q11 11 31 13Q34 2 45 8L40 16 51 22 47 26 37 23Z",
    "M18 30 16 24 8 21 13 19 26 15 26 9 37 10 39 16 55 19 58 21 45 23 45 29Z",
    "M16 27 8 10 32 17 56 10 46 24 44 29 34 20Z",
    "M14 34Q10 15 29 13Q26 6 15 6Q27 0 37 13Q50 15 49 34L32 22Z",
    "M16 28C2 25 15 6 23 15Q32 9 41 15C50 6 62 23 47 27L32 21Z",
    "M13 34 12 29 15 25C8 14 22 21 30 9C42 2 45 16 40 16Q55 18 48 34L33 21Z",
    "M14 27 17 15 29 11 43 13 50 22 45 28 32 23Z",
  ];
  return `<span class="medal" style="--tone:${colors[n]}">
    <svg viewBox="0 0 64 64" fill="#152723" aria-hidden="true">
      <circle cx="34" cy="31" r="26" fill="#ffe3a3" opacity=".24"/>
      <path d="M0 60Q8 50 23 46L21 36Q13 34 18 23Q27 7 43 19Q51 25 43 38L42 46Q52 45 64 60V68H0Z"/>
      <path d="M20 26 34 19 44 24 42 37 33 47 25 43 21 35Z" fill="#efd8a6"/>
      <path d="M22 33 25 41 32 45 28 34 31 21 20 26Z" fill="#ab814d" opacity=".64"/>
      <path d="M24 28 31 31 27 31ZM34 31 41 28 38 31ZM29 38 37 38 33 39Z"/>
      <path d="M7 60 22 48 36 64M52 59 42 48 28 64" stroke="#e6c98a" stroke-width="2" fill="none"/>
      <path d="${hats[n]}"/>
      <path d="M18 25 33 20 46 24" stroke="#e0b564" stroke-width="1.8" fill="none"/>
      ${[0,1,3,7].includes(n) ? '<path d="M21 33 28 39 33 36 39 38 44 33 40 48 33 55 26 48Z"/>' : ""}
    </svg></span>`;
}

export function playerMarks(s,id) {
  return (s.marks ?? []).filter(([owner]) => owner === id);
}
export function chained(s,id) {
  return s.players[id].alive && playerMarks(s,id).some(([,ns,k,n]) =>
    ns === "standard_military.chain" && k === "chained" && n === 1);
}

function seatPanel(t, s, row, id, selected) {
  const p = s.players[id], seat = p.seat;
  const actor = row.who === id, target = row.ids.includes(id) && !actor;
  const current = s.current_player === id && s.turn_scope_active !== false;
  const skills = (p.skills ?? []).map(([n,k]) => {
    const lit = (row.skillOwner === id && row.skill === k && (row.instance == null || row.instance === n)) ||
      (row.changedSeat === id && row.grant === k);
    return `<span class="${lit ? "lit" : ""}" title="${esc(k)} · 实例 ${esc(n)}">${esc(skillName(t,k))}</span>`;
  });
  const hp = Array.from({length:Math.min(9,p.max_health)},(_,i) =>
    `<i class="${p.health > i ? "filled" : ""}"></i>`).join("");
  const role = lookup(roles,p.role) ?? "待定";
  const status = !p.alive ? "已阵亡" : `体力 ${p.health}/${p.max_health}`;
  const hand = zone(s,"hand",id)?.length ?? "—";
  const gear = (zone(s,"equipment",id) ?? []).map(c=>faceName(t,c));
  const judging = (zone(s,"judge",id) ?? []).map(c=>s.judge_placements?.[c]?.name ?? faceName(t,c));
  const marks = playerMarks(s,id).length;
  const cls = ["seat",t.environment?.focus===id && "focus-seat",!p.alive && "dead",actor && "active",target && "target",
    selected && "selected", current && "turn-owner"].filter(Boolean);
  const description = `${seat} 号 ${p.name} · ${role} · ${status} · ${hand} 张手牌`;
  const signal = row.provider === id && !actor ? "提供牌" : row.changedSeat === id ? row.tag : target ? "目标" : actor ? (row.kind === "decision" ? "决策" : "行动") :
    current ? (s.turn_scope_active === true ? "回合中" : "回合记录") : "";
  return `<button class="${cls.join(" ")}" data-seat="${esc(seat)}" data-player="${id}"
      aria-label="${esc(description)}" title="${esc(description)} · ${esc(t.general(id,row.seq))} · 查看角色">
    <span class="seat-top">${crest((seat-1)%8)}<span class="seat-number">${esc(seat)}</span>
      <span class="who"><strong>${esc(p.name)}</strong>
        <span class="healthline">
          <span class="health${p.health <= 1 ? " low" : ""}" aria-hidden="true">${hp}</span>
          <small>${esc(p.health)}/${esc(p.max_health)}</small>
        </span>
      </span>
      <span class="role ${Object.hasOwn(roles,p.role) ? esc(p.role) : ""}">${esc(role)}</span>
    </span>
    <span class="skill-line">${skills.join("") || '<span class="empty">无技能记录</span>'}</span>
    <span class="possessions">
      <b title="手牌数">${icon("hand")}${esc(hand)}</b>
      ${chained(s,id) ? '<span class="chain">连环</span>' : ""}
      ${judging.length ? `<span class="judge">判 ${esc(judging.join(" · "))}</span>` : ""}
      <span class="gear">${gear.length ? esc(gear.join(" · ")) : "无装备"}</span>
      ${marks ? `<span title="已存标记条目，作用域见详情" class="marks">记 ${marks}</span>` : ""}
    </span>
    ${signal ? `<span class="signal${target ? " hit" : ""}">${signal}</span>` : ""}
  </button>`;
}

function picture(name) {
  if (/火|闪电/.test(name)) return "flame";
  if (/杀|刀|剑|戟|斧|弓/.test(name)) return "blade";
  if (/桃|酒|药/.test(name)) return "leaf";
  if (/闪|盾|甲|狮|卦/.test(name)) return "guard";
  if (/无懈|扇|借刀/.test(name)) return "fan";
  return "scroll";
}

function cardView(t, id, logicalName, localFaces=[]) {
  const c = t.cards.get(id) ?? localFaces.find(m=>m.id===id), logic = id === null;
  const name = logic ? logicalName : c?.name ?? "实体牌";
  const title = logic ? "逻辑牌 · " + name : c && !t.cards.size ?
    "当次所选材料 · " + name + " " + suit(c) + rank(c) + " #" + id : face(t,id);
  const art = picture(name);
  const cls = ["card", logic && "logic", art === "flame" && "fire",
    ["diamond","heart"].includes(c?.suit) && "red"].filter(Boolean);
  return `<span class="${cls.join(" ")}" title="${esc(title)}" aria-label="${esc(title)}">
    ${logic ? '<span class="virtual">逻辑牌</span>' : `<span class="rank">${esc(rank(c))}<b>${esc(suit(c))}</b></span>`}
    <svg class="face" aria-hidden="true"><use href="#${art}"/></svg>
    <span class="title">${esc(name)}</span>
    ${!logic ? `<span class="id">#${esc(id)}</span>` : ""}
  </span>`;
}

function centre(t,row) {
  const r = t.doc.records[row.seq-1];
  const skill = row.label + (row.instance == null ? "" : " · 实例 " + row.instance);
  const logic = row.logic && (row.virtual || !row.cards.length);
  const cards = row.cards.slice(0,logic ? 2 : 3);
  const more = row.cards.length - cards.length;
  const hasFace = logic || cards.length;
  const stamp = row.kind === "invocation" ? row.label : row.grant ? skillName(t,row.grant) : row.tag;
  const cap = skill || (row.tags[0] ? row.tag + " · " + row.tags[0] : row.tag);
  const subject = row.actor || row.target;
  const label = row.kind === "decision" && row.logic && r.accepted ?
    esc(row.actor + " 选择" + row.logic + (row.target ? " → " + row.target : "")) :
    subject && row.logic && row.kind === "event" && row.target !== row.actor &&
      row.actor && row.target ? `${esc(row.actor)}<span class="to">→</span>${esc(row.target)}` : esc(row.text);
  const note = row.kind === "decision" ? row.detail :
    row.providerName ? row.providerName + " 提供 · " + row.tag + "「" + (row.logic ?? "—") + "」" :
    row.virtual ?
    `${row.cards.length ? row.cards.length + " 张材料" : "无实体材料"} · ${row.tag}「${row.logic}」` :
    row.logic && !t.cards.size ? "记录牌名 · " + row.logic :
    row.cards.length && row.logic ? row.tag + " · " + row.logic :
    row.kind === "event" ? r.timing : row.detail;
  return `<div class="centre-cap">${esc(cap)}</div>
    <div class="on-table">
      ${cards.length ? `<div class="${logic || cards.length > 1 ? "materials" : "single"}">
        ${cards.map(id=>cardView(t,id,null,row.localFaces)).join("")}${more ? `<b>+${more}</b>` : ""}
      </div>` : ""}
      ${logic && cards.length ? '<span class="converts" aria-label="转化为">→</span>' : ""}
      ${logic ? cardView(t,null,row.logic) : ""}
      ${!hasFace ? `<div class="circle-stamp">${esc([...String(stamp)].slice(0,4).join(""))}</div>` : ""}
    </div>
    <div class="headline">${label}</div>
    ${note ? `<div class="caption">${esc(note)}</div>` : ""}
    <button class="center-link" data-tab="detail">${row.kind === "decision" ? "查看选择" : "查看结算"}　#${row.seq} ›</button>`;
}

export function paintTable(t, s, row, selected) {
  const frame = t.frames[row.seq];
  const table = id => document.getElementById(id);
  table("seats").innerHTML = Object.keys(s.players).map(n =>
    seatPanel(t,s,row,Number(n),Number(n)===selected)).join("");
  table("center").innerHTML = centre(t,row);
  table("round").textContent = frame?.round ? "第 " + frame.round + " 轮" : "轮次 —";
  table("turn").value = String(frame?.turn ?? 0);
  table("phases").innerHTML = Object.entries(phases).map(([id,label]) =>
    `<li class="${s.current_phase === id && s.turn_scope_active !== false ? "active" : ""}">${label}</li>`).join("");
  table("piles").innerHTML = `${icon("deck")}牌堆 <b>${zone(s,"deck")?.length ?? "—"}</b>
    弃牌 <b>${zone(s,"discard")?.length ?? "—"}</b> 处理 <b>${zone(s,"processing")?.length ?? "—"}</b>`;
  drawRoutes(row);
}

export function drawRoutes(row) {
  const svg = document.getElementById("routes");
  svg.replaceChildren();
  if (!Number.isInteger(row?.who)) return;
  const rect = svg.getBoundingClientRect();
  function point(id) {
    if (!Number.isInteger(id)) return null;
    const box = document.querySelector(`[data-player="${id}"]`)?.getBoundingClientRect();
    if (box) return [box.left + box.width/2 - rect.left, box.top + box.height/2 - rect.top];
  }
  const start = point(row.who);
  if (!start) return;
  const [x,y] = start;
  for (const id of row.ids) {
    const end = point(id);
    if (id === row.who || !end) continue;
    const [u,v] = end;
    const a = (x+u)/2 + .17*(y-v), b = (y+v)/2 + .17*(u-x);
    const line = document.createElementNS("http://www.w3.org/2000/svg","path");
    line.setAttribute("class","route");
    line.setAttribute("d",`M${x} ${y} Q${a} ${b} ${u} ${v}`);
    svg.append(line);
  }
}

export function pilesPanel(t,s) {
  return ["processing","discard","deck","warehouse"].map(key=>{
    const cards = zone(s,key);
    return `<h3>${areas[key]} · ${cards?.length ?? "—"}</h3>
      <p>${esc(cards?.map(id=>face(t,id)).join("　") || "—")}</p>`;
  }).join("");
}
