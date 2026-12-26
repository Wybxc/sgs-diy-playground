import { effectIds } from "./trace.mjs";
import { areas, face, family, frameLabels, lookup, roles, seatName, selection, skillName } from "./scene.mjs";
import { chained, esc, playerMarks, zone } from "./table.mjs";

const json = item => JSON.stringify(item, null, 2);
const dump = (title,data,opened=false) => `<details${opened ? " open" : ""}>
  <summary>${esc(title)}</summary><pre>${esc(json(data))}</pre></details>`;
const fields = rows => `<dl>${rows.filter(([,v])=>v != null && v !== "").map(([k,v])=>
  `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
const blockTitle = (title,body) => body ? `<section><h3>${esc(title)}</h3>${body}</section>` : "";
const hint = msg => `<p class="hint">${esc(msg)}</p>`;
const jump = (seq,text) => `<button class="jump" data-go="${seq}" title="${esc(text)}">
  <b>#${seq}</b><span>${esc(text)}</span></button>`;
const linkSet = (rows,items,prefix="") => items.map(r=>jump(r.seq,prefix + rows[r.seq].text)).join("");

function policyView(policy,r) {
  const sample = policy?.samples.get(r.seq);
  const costs = policy?.costs.get(r.seq);
  const retries = policy?.retries.get(r.seq);
  if (!sample && !costs && !retries) return hint(policy ?
    "本决定没有绑定到估值或解释样本。" : "未载入配套索引，估值与理由未知。");
  const snapshot = sample?.score_snapshot;
  const summary = fields([
    ["评估来源",sample?.sources?.join("、")], ["回退",sample?.fallback],
    ["响应判断",sample?.response_gate?.mode], ["选择分",snapshot?.selected_score],
    ["次选分",snapshot?.runner_up_score], ["分差",snapshot?.score_margin],
    ["比较项数",snapshot?.compared_options],
  ]);
  return hint("来源包含比较其他候选时用到的认知，不能据此断定所选动作由哪项贡献决定。估分不代表实际收益。") +
    (snapshot?.score_margin===0 ? hint("所选项与另一项同分。仅凭分数无法解释取舍。") : "") + summary +
    (sample ? dump("策略样本与认知依据",sample) : "") +
    (costs ? dump("资源估值 · " + costs.length + " 项",costs) : "") +
    (retries ?? []).map(seq=>jump(seq,"已尝试，本次抑制重试")).join("");
}

function decisionView(policy,r) {
  const {opts,chosen,text} = selection(r);
  const picked = new Set(chosen);
  const menu = opts.map(({option:o,group})=>{
    const yes = picked.has(o);
    const cost = policy?.costs.get(r.seq)?.find(c=>c.handle===o.handle);
    return `<details class="candidate${yes ? " chosen" : ""}">
      <summary>${yes ? '<b>已选</b> ' : ""}${esc(o.label)}${cost ? " · 估分 " + esc(cost.total_score) : ""}</summary>
      <p>${esc(o.handle)}</p>${hint(group.prompt)}<pre>${esc(json(o))}</pre></details>`;
  });
  const view = r.view;
  return blockTitle("询问 · d" + r.decision_id,
    `<p>${esc(view.prompt)}</p><p class="decision-answer">${r.accepted ? "已接受" : "未接受"} · ${esc(text)}</p>` +
    fields([["入口",r.context],["选择类型",view.kind],["拒绝原因",r.rejection_reason],
      ["数量",view.minimum == null ? null : view.minimum + " – " + (view.maximum ?? "未声明")]]) +
    (view.opaque_constraints ? hint("含未展开的约束，不能在此重新判定合法性。") : "") +
    dump("原始选择与句柄",r.selected)) +
    blockTitle("策略解释",policyView(policy,r)) +
    blockTitle("记录的候选 · " + menu.length, (view.kind === "optional" ? hint("可选择不提交。") : "") +
      (menu.join("") || hint("无可展开的候选。")) + dump("完整选择树及约束",view));
}

function changesView(t,seq) {
  const changes = t.changes(seq);
  const line = val => esc(val === undefined ? "∅" : JSON.stringify(val));
  return blockTitle("状态差分 · " + changes.length, changes.map(c=>
    `<div class="change"><strong>${esc(c.op)} · ${esc(c.path.join(" / "))}</strong>
    <p><del>${line(c.before)}</del> → <ins>${line(c.after)}</ins></p></div>`).join(""));
}

function eventView(t,s,r) {
  const p = r.payload ?? {};
  const moves = (p.moves ?? []).map(m=>{
    const place = (kind,owner) => seatName(s,owner) + lookup(areas,kind);
    return [face(t,m.card),place(m.from_kind,m.from_owner) + " → " + place(m.to_kind,m.to_owner)];
  });
  const nullifiers = (p.nullifications ?? []).map(item=>[
    "u" + item.card_use + " · " + seatName(s,item.user),
    [item.name, (item.materials ?? []).map(id=>face(t,id)).join("、"),skillName(t,item.source_skill),
      item.effective == null ? "" : item.effective ? "生效" : "未生效"].filter(Boolean).join(" · "),
  ]);
  const fact = (label,key,display=v=>v) => [label, p[key] == null ? null : display(p[key])];
  return fields([
    ["时点",r.timing], ["状态",r.status], ["原始摘要",r.summary],
    fact("提供者","provided_by",n=>seatName(s,n)),fact("声明目标","declared_target",n=>seatName(s,n)),
    fact("协助技能","assisting_skill",k=>skillName(t,k)),fact("协助实例","assisting_instance"),
    fact("变化前体力","health_before"), fact("变化后体力","health_after"),
    fact("伤害量","amount"), fact("属性","nature"), fact("回复量","recovered"),
    fact("结果抵消","nullified",v=>v?"是":"否"), fact("跳过阶段","skipped_phase"),
    fact("牌效果","card_effect"), fact("目标项","target_entry"),
    fact("修正来源","changed_by"),fact("移动原因","reason"),
  ]) + (moves.length ? blockTitle("实体移动",fields(moves)) : "") +
    (nullifiers.length ? blockTitle("抵消链",fields(nullifiers)) : "");
}

// Only follow explicit record identifiers. A resolution interval establishes
// nesting; nearby choices remain temporal navigation, never inferred parents.
function causes(t,rows,r) {
  const seq = r.seq;
  let event = r.kind === "event" ? r.parent : r.event_id;
  const seen = new Set(), parents = [];
  while (event != null && !seen.has(event)) {
    seen.add(event);
    const node = t.events.get(event);
    if (!node) {
      parents.push(hint("未记录事件 e" + event));
      break;
    }
    parents.push(jump(node.seq,"e" + event + " · " + rows[node.seq].text));
    event = node.parent;
  }
  let result = blockTitle("事件来源 · 近到远",parents.join(""));
  if (r.kind === "event") {
    const child = (t.children.get(r.id) ?? []).slice();
    for (const rec of t.decisions.values()) if (rec.event_id === r.id) child.push(rec);
    for (const list of t.invocations.values()) {
      const first = list.find(v=>v.kind === "invocation" && v.event_id === r.id);
      if (first) child.push(first);
    }
    result += blockTitle("直接关联的事件、决定与发动",linkSet(rows,child.sort((a,b)=>a.seq-b.seq)));
  }
  const frameId = t.frames[seq].resolution;
  let id = frameId;
  const levels = [];
  while (id != null) {
    const {open,close} = t.resolutions.get(id);
    levels.unshift(`<div class="level"><strong>r${esc(id)} · ${esc(lookup(frameLabels,open.frame_kind))}</strong>
      ${jump(open.seq,"开启")}${close ? jump(close.seq,"闭合 · " + (close.outcome || "—")) : hint("未闭合")}</div>`);
    id = open.parent;
  }
  result += blockTitle("嵌套结算 · 外到内",levels.join(""));
  if (frameId != null) {
    const peers = t.inFrame.get(frameId).filter(m=>m.seq!==seq && m.kind!=="resolution");
    if (peers.length) result += `<details><summary>同一结算层的记录 · ${peers.length}</summary>
      ${hint("按所在区间和层级列出，不推断来源。")}${linkSet(rows,peers)}</details>`;
  }
  for (const effect of effectIds(r)) {
    const records = t.cardEffects.get(effect).filter(m=>m.seq!==seq);
    result += blockTitle("关联牌效果 · x" + effect,linkSet(rows,records) || hint("没有其他同号记录。"));
  }
  const p = r.payload ?? {};
  const uses = new Set([p.card_use,p.source_use,p.placement_use,r.correlation_use,
    ...(p.nullifications ?? []).map(n=>n.card_use)]);
  for (const use of uses) {
    if (use == null) continue;
    const chain = (t.uses.get(use) ?? []).filter(m=>m.seq !== seq);
    result += blockTitle("关联用牌 · u" + use,linkSet(rows,chain) || hint("没有其他同号记录。"));
  }
  if (r.rule_effect_id != null) result += blockTitle("同一规则效果",
    linkSet(rows,t.effects.get(r.rule_effect_id).filter(m=>m.seq!==seq)));
  if (r.invocation_id != null) {
    const chain = t.invocations.get(r.invocation_id);
    const parent = chain.find(m=>m.kind==="invocation")?.parent;
    const owner = t.invocations.get(parent)?.[0];
    result += blockTitle("同一次发动 · i" + r.invocation_id,
      (owner ? jump(owner.seq,"父发动 i" + parent) : "") +
      linkSet(rows,chain.filter(m=>m.seq!==seq)));
  }
  return result;
}

function grantLinks(t,seq,id,instance,key) {
  if (instance == null || id == null) return "";
  const links = [];
  const owns = pair => pair?.[0] === instance && pair[1] === key;
  if (t.doc.initial_state.players[id]?.skills?.some(owns)) links.push(jump(0,"初态已有 · 实例 " + instance));
  for (let i=0; i<seq; i++) {
    const r = t.doc.records[i];
    if (r.kind !== "state") continue;
    for (const {op,path,value} of r.operations) {
      if (path[0] !== "players" || path[1] !== String(id) || path[2] !== "skills") continue;
      if (op === "insert" && owns(value) || op === "set" && path.length===3 && value?.some(owns)) {
        links.push(jump(r.seq,"实例 " + instance + " 写入 · " + r.reason));
      }
    }
  }
  return links.join("");
}

export function inspection(t,s,rows,seq,policy) {
  if (!seq) return `<h2>初始快照</h2>${hint("尚无结算记录。")}${dump("原始初态",s)}`;
  const r = t.doc.records[seq-1], row = rows[seq];
  const label = row.label ? row.label + (row.instance == null ? "" : " · 实例 " + row.instance) : "";
  const sameActor = [...t.decisions.values()].filter(d=>d.player===row.who && d.seq<seq).at(-1);
  const origin = grantLinks(t,seq,row.skillOwner,row.instance,row.skill);
  return `<span class="eyebrow">#${seq}　${esc(family[row.kind])}　${esc(row.tags.join(" · "))}</span>
    <h2>${esc(row.text)}</h2>` +
    fields([["记录主体",row.actor], ["目标栏",row.target], ["技能",label], ["技能 ID",row.skill],
      ["所在发动",row.enclosing && row.enclosing!==row.skill ? skillName(t,row.enclosing) : null],
      ["逻辑牌名",row.logic],["相关实体",row.cards.map(id=>face(t,id)).join("、")]]) +
    (origin ? blockTitle("实例记录",origin) : "") +
    (r.kind === "decision" ? decisionView(policy,r) : "") +
    (r.kind === "event" ? eventView(t,s,r) : "") +
    (r.kind === "state" ? changesView(t,seq) : "") +
    causes(t,rows,r) +
    (sameActor ? blockTitle("同角色上次决定 · 仅按时间",jump(sameActor.seq,rows[sameActor.seq].text)) : "") +
    dump("原始记录 · #" + seq,r);
}

export function playerView(t,s,id,seq) {
  const p = s.players[id];
  if (!p) return hint("请在牌桌上选择角色。");
  const status = p.alive ? "存活" : "阵亡";
  const skills = (p.skills ?? []).map(([n,key])=>
    `<div class="skill-detail"><strong>${esc(skillName(t,key))} · ${esc(n)}</strong>
    <p>${esc(key)}</p>${grantLinks(t,seq,id,n,key)}</div>`).join("");
  const zones = ["hand","equipment","judge","general","beside","removed"].map(area=>{
    const cards = zone(s,area,id);
    const items = cards?.map(c=>{
      const placement = area === "judge" ? s.judge_placements?.[c] : null;
      const text = placement ? placement.name + " ← " + face(t,c) : face(t,c);
      return `<span class="face-tag">${esc(text)}</span>`;
    });
    return blockTitle(areas[area] + " · " + (cards?.length ?? "—"),
      items?.join("") || hint(cards ? "空" : "该区未记录"));
  }).join("");
  const owned = rows => rows?.filter(row=>row[0]===id);
  const equipped = zone(s,"equipment",id) ?? [];
  const onEquipment = dict => Object.fromEntries(Object.entries(dict ?? {})
    .filter(([key])=>equipped.includes(Number(key))));
  return `<span class="eyebrow">第 ${esc(p.seat)} 席 · #${seq} · 全知信息</span><h2>${esc(p.name)}</h2>` +
    fields([["武将 ID",t.general(id,seq) ?? "未记录或尚未完成分配"],
      ["身份",lookup(roles,p.role) ?? "未分配"],["势力",p.faction],
      ["体力",p.health + " / " + p.max_health],["状态",status + (chained(s,id) ? " · 连环" : "")]]) +
    `<button class="paper-btn" data-filter-person="${id}">筛选相关记录</button>` +
    blockTitle("当前技能",skills || hint("未记录技能实例。")) + zones +
    blockTitle("标记与计数",hint("仅展示记录值。已存条目可能属于此前回合或阶段。") +
      dump("标记 · " + playerMarks(s,id).length,playerMarks(s,id)) +
      dump("计数与作用域",{counters:owned(s.counters),usage_scopes:owned(s.usage_scopes),
        mark_sources:owned(s.mark_sources),mark_contributions:owned(s.mark_contributions)}) +
      dump("装备状态与容器",{instances:onEquipment(s.equipment_instances),
        charges:onEquipment(s.equipment_charges),containers:onEquipment(s.containers)})) +
    dump("原始角色状态",p);
}

export function stateLabel(t) {
  if (t.problem) return t.problem;
  const outcome = t.doc.outcome;
  if (outcome?.status === "rule-violation") return "规则异常 · 不计胜负";
  if (outcome?.status === "capped") return "达到预算上限 · 不计胜负";
  if (!t.finalMatches) return "未附可核对终态 · 仅有记录前缀";
  if (t.unclosed) return "结算未闭合 · 不计胜负";
  if (!t.terminal) return "未核对正常终局 · 不计胜负";
  return "终态一致";
}
export function provenance(t,policy,report) {
  const d = t.doc, o = d.outcome ?? {}, sc = d.scenario ?? {};
  return hint("本页按原始状态差分重建。摘要用于匹配文件，不能代替规则复核、签名或正式准入。") +
    fields([
      ["对局",d.game_id], ["环境",t.environment?.plan.name ?? "未记录"],
      ["环境摘要",t.environment?.hash], ["种子",d.seed], ["版本","trace v" + d.schema_version],
      ["规则集",sc.ruleset], ["模式",sc.mode], ["记录",t.limit + " / " + d.records.length],
      ["末帧",t.finalMatches ? "与所附终态一致" : "无法核对"], ["终局",stateLabel(t)],
      ["原始状态",o.status], ["停止原因",o.stop_reason], ["异常",o.error],
      ["未闭合结算",t.unclosed], ["阶段预算",sc.max_phases], ["行动预算",sc.max_actions],
      ["效果预算",sc.max_effects], ["实体牌目录",t.cards.size || "未附，实体仅显示编号"],
      ["技能目录",t.skills.size || "未附，显示 ID 末段"],
      ["轨迹 SHA-256",t.hash], ["索引 SHA-256",policy?.hash], ["报告 SHA-256",report?.hash],
    ]) +
    (d.schema_version < 18 ? hint("旧记录未区分回合标记是否生效。阶段与回合栏按当时保存的字段显示。") : "") +
    dump("规则版本与逐座策略",{rules_version:d.rules_version,policies:d.policies}) +
    dump("原始终局声明",o) + dump("引擎、规则、策略与协议来源",sc.provenance ?? null) +
    dump("完整场景与内容版本",sc);
}

const reportLabels = {extensions:"扩展指标", per_run:"逐局", skills:"技能", evidence:"证据",
  decisions:"决定", offers:"供选", opportunities:"机会", started:"开始", committed:"发动",
  completed:"完成", events:"事件", rule_effects:"规则效果", termination:"终止",
  capped_runs:"预算上限", last_interaction:"最后交互", decision_agency:"选择机会",
  targeting_and_responses:"目标与响应", resources:"资源", anomalies:"异常", survival:"生存"};

export function reportView(t,rows,policy,report) {
  const outcome = t.doc.outcome ?? {};
  const marks = rows.filter(row=>row.death || row.grant || ["phase.skipped","dying.enter",
    "identity.victory","game.draw"].includes(t.doc.records[row.seq-1]?.timing));
  const linked = new Map();
  for (const {seq,path} of (report?.links ?? [])) {
    const key = path.filter(part=>part!==t.doc.game_id && part!=="locator")
      .map(part=>t.skills.get(part) ?? lookup(reportLabels,part)).join(" / ");
    if (!linked.has(key)) linked.set(key,new Set());
    linked.get(key).add(seq);
  }
  const groups = [...linked].map(([name,seqs])=>
    `<div class="metric"><h4>${esc(name)}</h4>${[...seqs].map(n=>jump(n,rows[n].text)).join("")}</div>`);
  const samples = policy ? [...policy.samples.keys()] : [];
  const env=t.environment;
  return `<span class="eyebrow">种子 ${t.doc.seed} · v${t.doc.schema_version}</span>
    <h2>${esc(stateLabel(t))}</h2>` +
    fields([["对局",t.doc.game_id],["状态",outcome.status],["原始异常",outcome.error],
      ["已读记录",t.limit],["决策记录",t.decisions.size],
      ["关联估值决定",policy?.costs.size],["关联解释样本",policy?.samples.size]]) +
    '<button class="paper-btn" data-info="source">查看版本与摘要</button>' +
    (env ? blockTitle("实验环境",fields([
      ["环境",env.plan.name+" · "+env.plan.version],["设计",env.design],
      ["焦点席",env.focus],["焦点",env.plan.selection.focus],
      ["抽样序号",env.allocation.index+1],["环境摘要",env.hash],
    ])+dump("实际分配与抽样票号",env.allocation)+dump("配置与种子",env.plan)) : "") +
    blockTitle("报告证据" + (report ? " · " + report.links.length + " 条定位" : ""),
      report ? hint(report.mode + " · 共 " + report.count + " 局。只列出报告抽取且与本局记录相符的定位，重复位置按栏目合并。") +
        (groups.join("") || hint("此报告未抽取本局的具体记录。")) :
        hint("打开配套索引与分析报告，可从统计项跳入本局。未抽样不代表没有机会。")) +
    blockTitle("本局节点",hint("按记录列出技能变动、阶段跳过、濒死、死亡与终局。") +
      marks.map(row=>jump(row.seq,row.text)).join("")) +
    (policy ? blockTitle("已关联的策略样本",
      (samples.map(n=>jump(n,rows[n].text)).join("") || hint("无解释样本。"))) : "");
}
