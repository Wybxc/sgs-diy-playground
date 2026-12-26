// Read only the recorded JSON protocol. No effect, cost or targeting rules live here.
const own = (o, key) => Object.hasOwn(o, key);
export const mapping = v => v !== null && typeof v === "object" && !Array.isArray(v);
const validId = id => Number.isSafeInteger(id) && id > 0;
const requireData = (ok, msg) => { if (!ok) throw new Error(msg); };
const clone = value => structuredClone(value);
const recordKinds = new Set([
  "event", "decision", "state", "chance", "invocation", "resolution", "rule_effect",
]);

export function equalJson(a, b) {
  if (a === b) return true;
  if (a === null || b === null || typeof a !== "object" || typeof b !== "object" ||
      Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length &&
    keys.every(key => own(b, key) && equalJson(a[key], b[key]));
}

// Match contracts.trace.apply_operations. Only own keys can be traversed. Dotted
// names are a single segment. A JSON null is a value, never a deletion marker.
export function applyPatch(state, operations, log = null) {
  requireData(Array.isArray(operations), "状态记录缺少操作列表");
  for (const item of operations) {
    const { op, path } = item;
    requireData(Array.isArray(path) && path.length, "状态路径为空");
    const fail = () => { throw new Error("无效差分 " + op + " " + JSON.stringify(path)); };
    const check = (parent, key, extra) => {
      if (Array.isArray(parent)) {
        if (!Number.isSafeInteger(key) || key < 0 || key >= parent.length + extra) fail();
      } else if (!mapping(parent) || typeof key !== "string") fail();
    };
    let parent = state;
    for (let i = 0; i + 1 < path.length; i++) {
      const key = path[i];
      check(parent, key, 0);
      if (!own(parent, key)) fail();
      parent = parent[key];
    }
    const key = path.at(-1);
    check(parent, key, op === "insert" ? 1 : 0);
    if (op !== "delete" && !own(item, "value")) fail();
    const existed = op !== "insert" && own(parent, key);
    if (log) log.push({
      path, op, existed, before: existed ? clone(parent[key]) : undefined,
      after: op === "delete" ? undefined : clone(item.value),
    });
    if (op === "set") {
      // A data key such as __proto__ never invokes an inherited setter.
      Object.defineProperty(parent, key, {
        value: clone(item.value), enumerable: true, configurable: true, writable: true,
      });
    } else if (op === "insert" && Array.isArray(parent)) {
      parent.splice(key, 0, clone(item.value));
    } else if (op === "delete" && existed) {
      if (Array.isArray(parent)) parent.splice(key, 1);
      else delete parent[key];
    } else fail();
  }
}

export async function sha256(bytes) {
  requireData(globalThis.crypto?.subtle, "浏览器无法核对摘要，请离线打开导出的 HTML 或用 localhost");
  const hash = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
}

export function readJson(bytes) {
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes), (_, value) => {
    requireData(typeof value !== "number" ||
      (Number.isFinite(value) && (!Number.isInteger(value) || Number.isSafeInteger(value))),
      "超出浏览器精确数值范围，已停止读取");
    return value;
  });
}

export async function unpack(bytes) {
  if (bytes[0] !== 31 || bytes[1] !== 139) return bytes;
  requireData(typeof DecompressionStream === "function", "此浏览器不支持 gzip，可先用 CLI 导出");
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

function ordered(value) {
  if (Array.isArray(value)) return value.map(ordered);
  if (mapping(value)) {
    return Object.fromEntries(Object.keys(value).sort().map(k => [k, ordered(value[k])]));
  }
  return value;
}

async function catalogs(scenario, version) {
  const cards = new Map(), skills = new Map();
  const deckDigest = scenario.provenance?.target_deck_digest;
  if (version < 17) return {cards, skills};
  if (own(scenario, "card_catalog") ||
      (scenario.ruleset === "standard-military" && deckDigest != null)) {
    const entries = scenario.card_catalog;
    requireData(Array.isArray(entries) && entries.length, "缺少实体牌目录");
    for (const face of entries) {
      requireData(mapping(face) && validId(face.id) && !cards.has(face.id) &&
        typeof face.name === "string" && face.name &&
        ["spade", "heart", "club", "diamond"].includes(face.suit) &&
        validId(face.rank) && face.rank <= 13 &&
        (face.kind == null || typeof face.kind === "string"), "牌目录有非法条目或重复编号");
      cards.set(face.id, face);
    }
    if (deckDigest != null) {
      const bytes = new TextEncoder().encode(JSON.stringify(ordered(entries)));
      requireData(await sha256(bytes) === deckDigest, "实体牌目录与牌堆摘要不一致");
    }
  }
  const names = own(scenario, "skill_catalog") ? scenario.skill_catalog : {};
  requireData(mapping(names), "技能目录无效");
  for (const [id, label] of Object.entries(names)) {
    requireData(typeof label === "string", "技能显示名称无效");
    skills.set(id, label);
  }
  return {cards, skills};
}

const byKey = (table, id, value) => {
  if (!table.has(id)) table.set(id, []);
  table.get(id).push(value);
};

function indexUnique(table, key, rec) {
  requireData(validId(key) && !table.has(key), "记录标识缺失或重复");
  table.set(key, rec);
}

function checkHeader(doc) {
  requireData(mapping(doc) && typeof doc.game_id === "string" && doc.game_id &&
    Number.isSafeInteger(doc.seed) && Array.isArray(doc.records) && mapping(doc.initial_state),
    "需要带有对局 ID、种子、初态和记录的语义轨迹");
  const players = doc.initial_state.players;
  const seats = new Set();
  requireData(mapping(players) && Object.keys(players).length>0,"初态缺少角色记录");
  for (const [id,p] of Object.entries(players)) {
    requireData(String(Number(id))===id && validId(Number(id)) && mapping(p) &&
      validId(p.seat) && p.seat<=8 && !seats.has(p.seat),"需要 1 至 8 号的不重复座位");
    seats.add(p.seat);
  }
  const v = doc.schema_version;
  requireData(Number.isInteger(v) && v >= 12 && v <= 18,
    "未支持的轨迹版本 " + String(v) + "，可读取 v12 至 v18");
  const schemas = doc.scenario?.provenance?.schemas;
  if (mapping(schemas)) {
    requireData(!own(schemas, "trace") || schemas.trace === v, "轨迹版本与来源清单冲突");
    if (v >= 18) {
      for (const state of [doc.initial_state, doc.final_state]) {
        if (state != null) requireData(typeof state.turn_scope_active === "boolean",
          "v18 状态缺少回合生效标记");
      }
    }
  }
}

export async function openTrace(bytes) {
  const raw = await unpack(bytes);
  const doc = readJson(raw);
  checkHeader(doc);
  const catalog = await catalogs(doc.scenario ?? {}, doc.schema_version);
  return new Replay(doc, await sha256(raw), catalog, await environmentOf(doc));
}

export function effectIds(rec) {
  const p = rec.payload ?? {};
  return new Set([rec.correlation_effect, p.card_effect, p.source_effect, p.target_effect]
    .filter(validId));
}

const interval = 96;

class Replay {
  constructor(doc, hash, {cards, skills}, environment) {
    this.environment = environment;
    this.doc = doc;
    this.hash = hash;
    this.cards = cards;
    this.skills = skills;
    this.events = new Map();
    this.decisions = new Map();
    this.invocations = new Map();
    this.resolutions = new Map();
    this.effects = new Map();
    this.cardEffects = new Map();
    this.inFrame = new Map();
    this.children = new Map();
    this.uses = new Map();
    this.turns = [];
    this.frames = [null];
    this.checkpoints = [clone(doc.initial_state)];
    this.problem = null;
    this.limit = 0;
    this.index();
    this.identities = identitiesOf(this);
  }

  general(id,seq) {
    const entry=this.identities.get(id);
    return entry && entry.seq<=seq ? entry.id : null;
  }

  index() {
    const state = clone(this.doc.initial_state);
    const stack = [];
    let round = null;
    const outcomes = [];
    for (const rec of this.doc.records) {
      const seq = this.limit + 1;
      try {
        requireData(mapping(rec) && rec.seq === seq && recordKinds.has(rec.kind),
          "序号中断或未知记录类型");
        if (rec.kind === "state") applyPatch(state, rec.operations);
        if (rec.kind === "event") {
          indexUnique(this.events, rec.id, rec);
          if (rec.parent != null) byKey(this.children, rec.parent, rec);
          if (["identity.victory", "game.draw"].includes(rec.timing)) outcomes.push(rec);
          if (rec.payload?.card_use != null) byKey(this.uses, rec.payload.card_use, rec);
          if (rec.timing?.startsWith("phase.") && validId(rec.payload?.round)) {
            round = rec.payload.round;
          }
        }
        if (rec.kind === "decision") indexUnique(this.decisions, rec.decision_id, rec);
        if (rec.kind === "rule_effect") byKey(this.effects, rec.rule_effect_id, rec);
        if (rec.invocation_id != null) byKey(this.invocations, rec.invocation_id, rec);
        if (rec.kind === "resolution") {
          const id = rec.resolution_id;
          const top = stack.at(-1);
          if (rec.action === "opened") {
            requireData((rec.parent ?? null) === (top?.resolution_id ?? null),
              "结算父节点冲突");
            indexUnique(this.resolutions, id, {open: rec, close: null});
            stack.push(rec);
          } else {
            requireData(rec.action === "closed" && top && top.resolution_id === id &&
              rec.frame_kind === top.frame_kind && rec.parent === top.parent, "结算闭合次序冲突");
            this.resolutions.get(id).close = rec;
          }
        }
        const frame = {
          actor: state.current_player, turn: state.turn, phase: state.current_phase,
          round, resolution: stack.at(-1)?.resolution_id ?? null,
        };
        if (frame.resolution != null) byKey(this.inFrame,frame.resolution,rec);
        for (const key of effectIds(rec)) byKey(this.cardEffects,key,rec);
        if (validId(frame.turn) && this.turns.at(-1)?.turn !== frame.turn) {
          this.turns.push({seq, turn: frame.turn, actor: frame.actor});
        }
        if (rec.kind === "resolution" && rec.action === "closed") stack.pop();
        if (seq % interval === 0) this.checkpoints.push(clone(state));
        this.frames.push(frame);
        this.limit = seq;
      } catch (err) {
        // Any partial mutation from the rejected record is isolated here. stateAt()
        // always starts at a prior, accepted checkpoint.
        this.problem = "#" + seq + " " + err.message + "，仅展示此前有效记录";
        break;
      }
    }
    this.unclosed = stack.length;
    this.finalMatches = !this.problem && this.doc.final_state != null &&
      equalJson(state, this.doc.final_state);
    if (!this.problem && this.doc.final_state != null && !this.finalMatches) {
      this.problem = "末帧差分与所附终态不符，按记录显示，暂停胜负解读";
    }
    const outcome = this.doc.outcome;
    const last = outcomes[0];
    const victory = last?.timing === "identity.victory";
    const matching = victory ? outcome?.victory : outcome?.draw;
    const survivors = Object.entries(state.players ?? {}).filter(([,p])=>p?.alive).map(([id])=>Number(id));
    const alive = outcome?.alive;
    const aliveMatches = alive == null || (Array.isArray(alive) && survivors.length === alive.length &&
      survivors.every(id=>alive.includes(id)));
    this.terminal = aliveMatches && this.finalMatches && !this.unclosed && outcomes.length === 1 &&
      ["development-terminal", "reference-terminal"].includes(outcome?.status) &&
      outcome?.stop_reason === (victory ? "identity_victory" : "draw") &&
      mapping(matching) && equalJson(last.payload, matching) &&
      (victory ? outcome.draw : outcome.victory) == null && !outcome.error ? last : null;
  }

  at(seq) {
    requireData(Number.isSafeInteger(seq) && seq >= 0 && seq <= this.limit,
      "找不到这条记录");
    const index = Math.floor(seq / interval);
    const state = clone(this.checkpoints[index]);
    for (let i = index * interval; i < seq; i++) {
      const rec = this.doc.records[i];
      if (rec.kind === "state") applyPatch(state, rec.operations);
    }
    return state;
  }

  changes(seq) {
    const rec = this.doc.records[seq - 1];
    const log = [];
    if (seq <= this.limit && rec?.kind === "state") applyPatch(this.at(seq - 1), rec.operations, log);
    return log;
  }
}

export function optionsOf(view) {
  const options = [];
  function collect(node, depth) {
    for (const option of node?.options ?? []) options.push({option, depth, group: node});
    for (const child of node?.children ?? []) collect(child, depth + 1);
  }
  collect(view, 0);
  return options;
}

export function handlesOf(answer) {
  const handles = [];
  function visit(node) {
    if (node?.handle != null) handles.push(node.handle);
    for (const item of node?.items ?? []) visit(item);
  }
  visit(answer);
  return handles;
}

// A policy summary is a separate, analyst-only observation. It is never a
// replacement for the decision, even when every handle and locator agrees.
export async function bindPolicy(replay, bytes) {
  const raw = await unpack(bytes);
  const index = readJson(raw);
  const {game_id, seed, outcome} = replay.doc;
  const matches = index.runs?.filter(row => row.seed === seed && row.game_id === game_id);
  requireData(matches?.length === 1, "索引中缺少本局，或同一局出现多次");
  const [row] = matches;
  requireData(row.sha256 && row.sha256 === replay.hash,
    "原始轨迹摘要缺失或不符，拒绝关联策略估计");
  requireData(row.records === replay.limit && row.decisions === replay.decisions.size &&
    row.status === outcome?.status && equalJson(outcome, row.outcome), "逐局摘要与记录不一致");
  if (replay.environment) {
    const env = replay.doc.scenario.environment;
    requireData(index.schema === "sgs.environment-batch/1" && equalJson(index.lock, env.lock) &&
      equalJson(row.allocation, env.allocation) && equalJson(row.policies, replay.doc.policies) &&
      (env.allocation.generals === null || equalJson(row.general_ids, env.allocation.generals)),
      "索引的环境、抽样或分席策略与本局不一致");
  }
  const stats = row.policy_telemetry;
  const samples = new Map(), costs = new Map(), retries = new Map();
  for (const sample of stats?.decision_rationale_samples ?? []) {
    const trace = sample.trace, link = trace?.locator;
    const r = replay.decisions.get(sample.decision_id);
    if (!r || !r.accepted || trace?.matches_policy_selection !== true) continue;
    const menu = new Map(optionsOf(r.view).map(({option: opt}) => [opt.handle, opt.label]));
    const picked = handlesOf(r.selected).map(key => menu.get(key));
    const label = [...new Set(picked)].join(" + ") || null;
    requireData(!samples.has(r.seq) && link?.game_id === game_id && link.seed === seed &&
      link.seq === r.seq && link.decision_id === r.decision_id &&
      (link.event_id ?? null) === (r.event_id ?? null) &&
      (link.invocation_id ?? null) === (r.invocation_id ?? null) &&
      trace.context === r.context && trace.accepted === r.accepted &&
      sample.context === r.context && sample.player === r.player &&
      sample.choice_kind === r.view.kind && sample.selected_kind === r.selected?.kind &&
      (sample.selected_handle ?? null) === (r.selected?.handle ?? null) &&
      picked.every(v => typeof v === "string") &&
      trace.selected_label === label && sample.policy_selected_label === label,
      "策略样本的决定、座位或实际选择不符 #" + r.seq);
    samples.set(r.seq, sample);
  }
  for (const score of stats?.resource_scores ?? []) {
    const r = replay.decisions.get(score.decision_id);
    requireData(r && r.player === score.player && r.accepted &&
      optionsOf(r.view).some(({option}) => option.handle === score.handle) &&
      handlesOf(r.selected).includes(score.handle) === score.selected,
      "资源估值与决定不符");
    byKey(costs, r.seq, score);
  }
  for (const retry of stats?.skipped_retries ?? []) {
    const r = replay.decisions.get(retry.decision_id);
    const earlier = replay.decisions.get(retry.attempted_at);
    const find = (decision, handle) =>
      optionsOf(decision?.view).find(({option}) => option.handle === handle)?.option?.action;
    const action = find(r, retry.handle);
    requireData(r && earlier && r.accepted && earlier.accepted && earlier.seq < r.seq &&
      r.player === earlier.player && retry.player === r.player &&
      !handlesOf(r.selected).includes(retry.handle) && action &&
      equalJson(action, find(earlier, earlier.selected?.handle)), "重试记录无法关联到同一动作");
    byKey(retries, r.seq, earlier.seq);
  }
  return {hash: await sha256(raw), samples, costs, retries};
}

// A report contains sampled locators across games, sometimes nested in user
// metrics. Follow only this file's IDs. Missing optional IDs are not inferred.
export async function bindReport(replay, policy, bytes) {
  const raw = await unpack(bytes);
  const report = readJson(raw);
  const roots = [report.archive, report.supervision, report.environment].filter(mapping);
  const {game_id, seed} = replay.doc;
  requireData(report.schema === "sgs.trace-report/1" && roots.length === 1 && policy &&
    policy.hash === roots[0].index_sha256 &&
    (replay.environment ? report.environment?.lock_digest === replay.environment.hash :
      report.environment == null) &&
    report.dataset?.game_ids?.includes(game_id) && report.dataset?.seeds?.includes(seed),
    "报告缺少对应本局的索引摘要，或与已选索引不符");
  const links = [];
  function walk(value, path) {
    if (Array.isArray(value)) {
      value.forEach(v => walk(v, path));
      return;
    }
    if (!mapping(value)) return;
    if (own(value, "game_id") && own(value, "seed") && own(value, "seq")) {
      if (value.game_id !== game_id || value.seed !== seed) return;
      const seq = value.seq;
      const r = replay.doc.records[seq - 1];
      requireData(validId(seq) && seq <= replay.limit &&
        (value.event_id == null || value.event_id === (r.kind === "event" ? r.id : r.event_id)) &&
        ["decision_id","resolution_id","rule_effect_id","invocation_id"]
          .every(field => value[field] == null || value[field] === r[field]),
        "报告定位与轨迹记录不符 #" + seq);
      links.push({seq, path});
      return;
    }
    for (const [key, child] of Object.entries(value)) walk(child, [...path, key]);
  }
  walk(report, []);
  return {links, mode: report.mode, count: report.dataset.document_count,
    hash: await sha256(raw), schema: report.schema};
}

export function locateHash(replay, hash) {
  const query = new URLSearchParams(hash.replace(/^#/, ""));
  if (!query.has("seq") && !query.has("trace")) return null;
  const seq = query.get("seq");
  requireData(query.getAll("trace").length === 1 && query.get("trace") === replay.hash,
    "链接的原始摘要与本局不符，未执行跳转");
  requireData(query.getAll("seq").length === 1 && /^(0|[1-9][0-9]*)$/.test(seq) &&
    Number(seq) <= replay.limit, "链接指向当前轨迹的有效范围之外");
  return Number(seq);
}

// Hash just the portable experiment manifest. It contains no import paths.
// Sorting here also handles numeric-looking JSON keys without JS enumeration rules.
function canonicalJson(value) {
  if (Array.isArray(value)) return "["+value.map(canonicalJson).join(",")+"]";
  if (mapping(value)) return "{"+Object.keys(value).sort().map(key=>
    JSON.stringify(key)+":"+canonicalJson(value[key])).join(",")+"}";
  return JSON.stringify(value);
}

async function environmentOf(doc) {
  const sc = doc.scenario, env = sc?.environment;
  if (env == null) return null;
  const lock = env.lock, manifest = lock?.manifest, allocation = env.allocation;
  requireData(lock?.schema === "sgs.environment-lock/1" && mapping(manifest) &&
    manifest.settings?.schema === "sgs.identity-environment/1" &&
    allocation?.schema === "sgs.identity-allocation/1", "不支持的环境清单版本");
  const hash = await sha256(new TextEncoder().encode(canonicalJson(manifest)));
  requireData(hash === lock.digest, "环境清单摘要不符");
  const plan = manifest.settings;
  const roles = allocation.roles?.map((role,i)=>[String(i+1),role]);
  requireData(manifest.scope === "development-not-admitted" && sc.mode === manifest.scope &&
    manifest.allocation_schema === allocation.schema && Number.isSafeInteger(allocation.index) &&
    plan.seeds?.[allocation.index] === doc.seed && allocation.seed === doc.seed &&
    equalJson(roles ? Object.fromEntries(roles) : null,sc.roles) &&
    equalJson(allocation.generals,sc.general_ids) && equalJson(sc.provenance,manifest.provenance) &&
    equalJson(sc.content?.packages,manifest.catalog?.extensions) &&
    sc.ruleset === plan.target?.ruleset && sc.candidate_baseline === plan.target?.baseline &&
    sc.max_phases === plan.budget?.phases && sc.max_actions === plan.budget?.actions &&
    sc.max_effects === plan.budget?.effects, "环境与本局分配或实现来源不一致");
  return {hash, plan, design:manifest.design, focus:allocation.focus_seat, allocation};
}

// An offer is private. Even here in analyst mode it is not a seat assignment.
// Attribute IDs only when an accepted selection and the typed write agree.
function identitiesOf(t) {
  const sc = t.doc.scenario ?? {}, entries = new Map();
  if (sc.select_generals !== true) {
    if (Array.isArray(sc.general_ids)) sc.general_ids.forEach((id,i)=>{
      if (typeof id === "string" && id) entries.set(i+1,{id,seq:0});
    });
    return entries;
  }
  const choices = new Map();
  for (let i=0;i<t.limit;i++) {
    const r = t.doc.records[i];
    if (r.kind==="decision" && r.context==="standard_military.identity/select-general" &&
        r.accepted && r.selected?.kind==="option") {
      const candidates=optionsOf(r.view).filter(({option:o})=>o.handle===r.selected.handle);
      if (candidates.length!==1) continue;
      const props=candidates[0].option.properties?.filter(p=>p.name==="general_id");
      if (props?.length===1) choices.set(r.player,props[0].value);
    }
    if (r.kind!=="state" || r.reason!=="standard_military.identity/assign-general") continue;
    const seat=Number(r.operations[0]?.path[1]), id=choices.get(seat);
    if (typeof id!=="string" || entries.has(seat) || !r.operations.every(op=>
      op.path[0]==="players" && op.path[1]===String(seat))) continue;
    const defs=sc.draft_pool?.filter(g=>g.id===id);
    if (defs?.length!==1) continue;
    const p=t.at(r.seq).players[seat];
    if (p && ["name","faction","gender","max_health"].every(k=>p[k]===defs[0][k]) &&
        equalJson(p.skills.map(pair=>pair[1]),defs[0].skills)) entries.set(seat,{id,seq:r.seq});
  }
  return entries;
}
