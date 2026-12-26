// Searchable descriptions of facts in a record. Adjacency never establishes
// causality. Keep the caption, search terms and panel on one interpretation.
import { applyPatch, effectIds, handlesOf, optionsOf } from "./trace.mjs";

export const phases = {prepare:"准备", judge:"判定", draw:"摸牌", play:"出牌", discard:"弃牌", end:"结束"};
export const roles = {lord:"主公", loyalist:"忠臣", rebel:"反贼", renegade:"内奸"};
export const areas = {hand:"手牌", equipment:"装备", judge:"判定", deck:"牌堆", discard:"弃牌堆",
  processing:"处理区", general:"武将牌", warehouse:"仓库", beside:"旁置", removed:"移出"};
export const frameLabels = {card_use:"用牌", card_effect:"牌的效果", damage:"伤害",
  recovery:"回复", dying:"濒死", judgment:"判定"};
export const family = {event:"事件", invocation:"技能", resolution:"结算", chance:"随机",
  decision:"决策", state:"变更", rule_effect:"规则", initial:"初态"};
const timingLabels = {
  "identity.setup":"身份就绪", "identity.victory":"身份胜负", "game.draw":"平局",
  "phase.before_start":"阶段开始前", "phase.start":"阶段开始", "phase.end":"阶段结束",
  "phase.skipped":"跳过阶段", "turn.end":"回合结束", "cards_moved":"移动牌",
  "cards_drawn":"摸牌", "card_committed":"提交牌", "card_use.opened":"使用牌",
  "card_use.declared":"声明用牌", "card.target_becoming":"成为目标前",
  "card.target_specified":"指定目标", "card.target":"目标确定", "card.target_transferred":"转移目标",
  "card_revealed":"展示牌", "health.changed":"体力变更", "damage.before":"伤害前",
  "damage.after":"伤害结算", healed:"回复体力", "dying.enter":"进入濒死",
  "death.time":"死亡时", "death.before_leave":"离场前", "identity.death_settled":"身份奖惩",
  death:"阵亡", "judgment.before_result":"判定生效前", judgment:"判定结果",
  "delayed_trick.before_effect":"延时牌生效前", "delayed_trick.resolved":"延时牌结算",
};
const invocationLabels = {opportunity:"出现机会", started:"开始", committed:"确认发动",
  completed:"完成", declined:"放弃", canceled:"取消", failed:"失败"};
const mainEvents = new Set(["identity.setup","phase.start","cards_drawn","card_use.opened",
  "card_use.declared","card.target_transferred","card_revealed","damage.after","healed",
  "delayed_trick.resolved","judgment","turn.end"]);
const critical = new Set(["identity.victory","game.draw","dying.enter","death","phase.skipped",
  "card.target_transferred","damage.after","healed"]);
export const lookup = (dict, key) => Object.hasOwn(dict, key) ? dict[key] : key;
export function seatName(s,id) {
  if (id==null) return "";
  const p=s.players?.[id];
  if (!p) return `座${id}`;
  const ambiguous=Object.values(s.players).some(other=>other!==p && other.name===p.name);
  return ambiguous ? `${p.name}〔${p.seat}〕` : p.name;
}
export const skillName = (t, id) => id ? t.skills.get(id) || id.split(".").at(-1) : "";
export const faceName = (t, id) => t.cards.get(id)?.name || `实体 #${id}`;
const suits = {spade:"♠", heart:"♥", club:"♣", diamond:"♦"};
const ranks = {1:"A", 11:"J", 12:"Q", 13:"K"};
export const suit = card => card ? lookup(suits, card.suit) : "";
export const rank = card => card ? lookup(ranks, card.rank) : "";
export function face(t, id) {
  const c = t.cards.get(id);
  return c ? `${c.name} ${suit(c)}${rank(c)} #${id}` : faceName(t, id);
}

export function selection(r) {
  const opts = optionsOf(r.view);
  const chosen = handlesOf(r.selected).map(key => opts.find(o => o.option.handle === key)?.option);
  const labels = chosen.map(opt => opt?.label ?? "未找到对应候选");
  const text = labels.join("、") || (r.selected?.kind === "none" ? "不选择" :
    r.selected?.kind === "list" ? "空列表" : r.selected?.kind ?? "无记录");
  return {opts, chosen, text};
}

export function identifiers(r) {
  return [
    r.id != null && "e" + r.id, r.decision_id != null && "d" + r.decision_id,
    r.invocation_id != null && "i" + r.invocation_id, r.resolution_id != null && "r" + r.resolution_id,
    r.rule_effect_id != null && "f" + r.rule_effect_id, r.payload?.card_use != null && "u" + r.payload.card_use,
    ...Array.from(effectIds(r), id=>"x" + id),
  ].filter(Boolean);
}

function eventText(t, s, r, title, actor, target) {
  const p = r.payload ?? {}, name = p.effective_name ?? p.name ?? "";
  const who = actor || target;
  const aimed = target && actor !== target ? " → " + target : "";
  const phase = lookup(phases, p.phase);
  switch (r.timing) {
    case "phase.start": return `${who} · ${phase}阶段`;
    case "phase.skipped": return `${who} 跳过${phase}阶段`;
    case "phase.before_start": case "phase.end": return `${who} · ${phase}${title}`;
    case "turn.end": return `${actor} 回合结束`;
    case "cards_drawn": return `${who} 摸了 ${p.count} 张牌`;
    case "cards_moved": {
      const moves = p.moves ?? [];
      const dest = [...new Set(moves.map(m => seatName(s,m.to_owner) + lookup(areas,m.to_kind)))];
      return `${actor} 移动 ${moves.length} 张牌 → ${dest.join("、")}`;
    }
    case "card.target_transferred":
      return `转移目标　${seatName(s,p.from_target)} → ${seatName(s,p.to_target)}`;
    case "card_use.opened": return `${actor} 使用${name}${aimed}`;
    case "card_use.declared": return `${actor} 声明${name}${aimed}`;
    case "card_committed": return `${actor} ${p.operation === "play" ? "打出" : "提交"}${name}`;
    case "card_revealed": return `${who} 展示${name}`;
    case "health.changed": {
      const change = p.max_health_delta ? `上限 ${p.max_health_before} → ${p.max_health_after}` :
        ` ${p.health_before} → ${p.health_after}`;
      return `${seatName(s, p.target)} 体力${change}`;
    }
    case "damage.after": {
      const nature = {normal:"", fire:"火焰", thunder:"雷电"}[p.nature] ?? p.nature ?? "";
      return `${actor ? actor + " → " : ""}${target}　${p.amount} 点${nature}伤害`;
    }
    case "healed": return `${target || actor} 回复 ${p.recovered} 点体力`;
    case "dying.enter": case "death": case "death.time": case "death.before_leave":
      return `${target || actor} ${title}`;
    case "judgment": return `${who} 判定 · ${name} ${suit(p)}${rank(p)}`;
    case "identity.victory": case "game.draw":
      return t.terminal === r ? (p.winners ? "胜出　" + target : "平局") : "终局事件 · 未核对";
    case "delayed_trick.resolved": return `${target} · ${name}${p.nullified ? "被抵消" : "结算"}`;
    default: return `${actor} ${title}${name}${aimed}`.trim();
  }
}

function rowOf(t, s, r, changes) {
  const p = r.payload ?? {}, decision = r.kind === "decision" ? selection(r) : null;
  const action = decision?.chosen.length === 1 ? decision.chosen[0]?.action : null;
  const params = action?.parameters ?? {};
  const localFaces = (params.materials ?? []).filter(m=>m && typeof m.name === "string" &&
    Number.isInteger(m.id) && ["spade","heart","club","diamond"].includes(m.suit) &&
    Number.isInteger(m.rank) && m.rank>=1 && m.rank<=13);
  const origin = t.invocations.get(r.invocation_id)?.find(a => a.kind === "invocation" && a.seq <= r.seq);
  const skill = r.skill ?? p.source_skill ?? params.source_skill ?? r.source_skill;
  const enclosing = origin?.skill;
  const provider = p.provided_by;
  const skillOwner = p.source_skill && provider != null ? provider : (r.owner ?? r.actor ?? r.player);
  const instance = r.instance ?? p.source_instance ?? params.source_instance ??
    (origin?.skill === skill ? origin?.instance : null);
  const who = r.actor ?? r.owner ?? r.player ?? r.subject;
  const ids = r.targets ?? params.targets ?? [];
  const actor = seatName(s, who);
  const providerName = seatName(s,provider);
  const target = ids.map(id => seatName(s,id)).join("、");
  const materials = (p.materials ?? params.materials ?? []).map(m => m?.id ?? m);
  const cards = materials.length ? materials :
    (r.source_card != null ? [r.source_card] : (p.moves ?? []).map(m => m.card));
  const logic = p.effective_name ?? p.name ?? params.name;
  const virtual = !!logic && (p.virtual === true || params.virtual === true ||
    materials.length > 1 || (cards.length === 1 && t.cards.has(cards[0]) &&
      faceName(t, cards[0]) !== logic) || (r.timing === "card_use.opened" && !cards.length));
  const title = lookup(family,r.kind);
  const label = skillName(t,skill);
  let tag = title, text = title, detail = "", key = false, scene = false;
  const people = new Set([who,...ids,p.player,p.user,p.target,p.from_target,p.to_target,
    p.source,provider,p.declared_target,params.target,params.source_player,params.beneficiary,
    params.use_target,origin?.owner]);
  for (const move of p.moves ?? []) {
    people.add(move.from_owner);
    people.add(move.to_owner);
  }
  let grant = null, changedSeat = null, death = false;
  switch (r.kind) {
    case "initial": text = "初始快照"; break;
    case "event":
      tag = lookup(timingLabels,r.timing);
      text = eventText(t,s,r,tag,actor,target);
      detail = r.summary;
      key = critical.has(r.timing) || (p.nullified === true) ||
        (r.timing === "health.changed" && !!p.max_health_delta);
      scene = key || mainEvents.has(r.timing) || (r.timing === "card_committed" &&
        p.operation !== "use");
      break;
    case "decision":
      text = `${actor} ${r.accepted ? "选择" : "提交未通过"} · ${decision.text}`;
      detail = r.view.prompt;
      scene = true;
      key = !r.accepted;
      break;
    case "invocation":
      tag = lookup(invocationLabels,r.status);
      text = `${actor} · ${label} ${tag}`;
      detail = `技能实例 ${r.instance} · 发动 i${r.invocation_id}`;
      scene = ["started","committed","declined","failed"].includes(r.status);
      break;
    case "rule_effect":
      text = `${actor} · ${r.modifier_kind} ${r.action}`;
      detail = r.source;
      break;
    case "resolution":
      tag = r.action === "closed" ? "闭合" : "开始";
      text = `${lookup(frameLabels,r.frame_kind)}结算 ${tag} · r${r.resolution_id}`;
      detail = r.outcome ?? "";
      break;
    case "chance":
      text = `${r.stream} · ${r.result}`;
      detail = r.purpose;
      break;
    case "state":
      text = `${r.reason} · ${changes.length} 处`;
      detail = changes[0]?.path.join(" / ");
      for (const c of changes) {
        const [scope, id, field] = c.path;
        if (scope === "zones") people.add(Number(String(id).split(":")[1]));
        if (scope !== "players") continue;
        people.add(Number(id));
        if (field === "skills" && ["insert","delete"].includes(c.op)) {
          const pair = c.op === "insert" ? c.after : c.before;
          const verb = c.op === "insert" ? "获得" : "失去";
          grant = pair?.[1];
          changedSeat = Number(id);
          text = `${seatName(s,id)} ${verb}技能 · ${skillName(t,grant)}`;
          tag = "技能变更";
          scene = key = true;
        } else if (["health","max_health","name","alive"].includes(field)) {
          const attr = {health:"体力",max_health:"体力上限",name:"武将",alive:"存活"}[field];
          text = `${seatName(s,id)} ${attr}　${c.before} → ${c.after}`;
          scene ||= field === "name";
        }
      }
      // The final elimination can be followed immediately by identity.victory.
      // Read the alive transition even if no later "death" event was emitted.
      for (const c of changes) {
        const [scope,id,field] = c.path;
        if (scope !== "players") continue;
        if (field === "alive" && c.before === true && c.after === false) {
          changedSeat = Number(id);
          tag = "死亡";
          text = `${seatName(s,id)} 阵亡 · 存活状态变更`;
          key = scene = death = true;
          break;
        }
        if (field === "name") {
          text = `${id} 号位 · 「${c.after}」入场`;
          tag = "选将";
          changedSeat = Number(id);
          scene = true;
        }
      }
      break;
  }
  const seats = [...people].filter(id => Number.isInteger(id) && s.players?.[id]);
  const tags = identifiers(r);
  const search = [text, detail, tag, title, r.kind,r.context,r.timing,skill,label,grant,logic,...tags,
    enclosing,skillName(t,enclosing),p.assisting_skill,skillName(t,p.assisting_skill),
    ...cards.map(id=>face(t,id)), ...seats.map(id=>seatName(s,id)), ...seats.map(id=>t.general(id,r.seq)),
    ...(decision?.opts.map(o=>o.option.label) ?? [])].join(" ").toLowerCase();
  return {seq:r.seq, localFaces, kind:r.kind, who, actor, target, ids, seats, tags, tag, text, detail, scene,
    key, death, grant, changedSeat, skill, skillOwner, enclosing, provider, providerName, label,
    instance, cards, logic, virtual, search};
}

export function describe(t) {
  const state = structuredClone(t.doc.initial_state);
  const rows = [rowOf(t,state,{kind:"initial",seq:0},[])];
  for (let i=0; i<t.limit; i++) {
    const r = t.doc.records[i], log = [];
    if (r.kind === "state") applyPatch(state,r.operations,log);
    rows.push(rowOf(t,state,r,log));
  }
  return rows;
}

export function matches(row, filter, person, query) {
  if (filter === "scene" && !row.scene || filter === "key" && !row.key ||
      filter === "decision" && row.kind !== "decision" ||
      filter === "skill" && !row.skill && !row.grant && !row.enclosing) return false;
  if (person && !row.seats.includes(person)) return false;
  return query.toLowerCase().trim().split(/\s+/).every(word => {
    if (/^#\d+$/.test(word)) return row.seq === Number(word.slice(1));
    if (/^[edirfux]\d+$/.test(word)) return row.tags.includes(word);
    return row.search.includes(word);
  });
}
