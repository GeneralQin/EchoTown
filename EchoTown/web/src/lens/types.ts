/**
 * EchoTown 数据契约 v1 的 TypeScript 类型（B 透视镜使用部分）
 *
 * 来源：契约v0-数据(1).md（正文为 v1）与 A 引擎 schemas/ 的 JSON Schema。
 * 只做结构类型声明，不做运行时校验；校验由 A 引擎负责，B 只渲染契约数据。
 * 任务剧情、角色身份、属性键与初值由团队内容配置给出，此处不代定任何正式设定。
 */

// ---------- 基础结构 ----------

/** phase：waiting / main / branch / finished */
export type Phase = "waiting" | "main" | "branch" | "finished";
/** mode：live=模型决策 / rules=规则备用决策（replay 可选扩展，未实现不展示入口） */
export type Mode = "live" | "rules";
/** 决策来源 */
export type DecisionSource = "llm" | "rules" | "replay";
/** 台词来源，独立于 decision_source */
export type TextSource = "llm" | "template";
/** 简短决策说明来源 */
export type ExplanationSource = "llm" | "template" | "llm_from_state";

/** Claim.certainty：说法中的确定程度 */
export type Certainty = "seen" | "heard" | "guess";
/**
 * Claim.time：tick 整数或日期表达式（量化失真引擎引入）。
 * 表达式形如 exact:anchor:+1 / after:anchor / before:anchor。
 */
export type TimeValue = number | string | null;
/** 推断字段的表述方式：tentative=试探性提及 / asserted=当作事实断言 */
export type ExpressionValue = "tentative" | "asserted";
/** 语气三级（量化失真引擎引入 strong_negative） */
export type ToneValue = "neutral" | "negative" | "strong_negative";
/** Belief.kind */
export type BeliefKind = "observed" | "heard" | "inferred";
/** Belief.status */
export type BeliefStatus = "active" | "superseded";
/** Judgment.stance */
export type Stance = "trust" | "neutral" | "suspect";

/** 结构化信息：契约第 1 节（量化失真引擎扩展：time 可为日期表达式；推断字段带表述方式） */
export interface Claim {
  actor: string;
  act: string;
  object: string;
  place: string | null;
  time: TimeValue;
  intent: string | null;
  certainty: Certainty;
  /** 0、1、2 */
  intensity: 0 | 1 | 2;
  tone: ToneValue;
  /** 由推断引入的字段是否被表述成猜测或断言（量化失真引擎，可选） */
  place_expression?: ExpressionValue;
  time_expression?: ExpressionValue;
  intent_expression?: ExpressionValue;
}

/** 完观客观事实只存于 World；此处为 ChainView 中观众视角的原始事实 */
export interface Fact {
  fact_id: string;
  tick: number;
  claim: Claim;
}

/** TraitSchema 条目：属性键、中文名与解释。A 引擎 fixture 使用 {key,name,description}；
 * 正式主线 content/mainline.json 使用 {key,name,low,high,description} */
export interface TraitSchemaItem {
  key: string;
  /** 中文名（A 引擎字段为 name，契约称“中文名”） */
  name?: string;
  label?: string;
  description?: string;
  /** 刻度低端说明（正式主线 mainline.json 字段） */
  low?: string;
  /** 刻度高端说明（正式主线 mainline.json 字段） */
  high?: string;
  /** 刻度两端说明（可选，旧演示 fixture 字段，如“怀疑 ↔ 信任”） */
  low_label?: string;
  high_label?: string;
}

/** 角色：契约第 2.1 节 */
export interface Character {
  char_id: string;
  name: string;
  role: string;
  persona_zh?: string;
  tags?: string[];
  base_traits: Record<string, number>;
  traits: Record<string, number>;
  /** 主线结束时复制 traits；主线未结束时为 null */
  branch_start_traits: Record<string, number> | null;
  owner_player_id: string | null;
  /** 玩家 id 或 "ai" */
  controller: string;
  location?: string;
}

/** TraitChange：契约第 2.3 节 */
export interface TraitChange {
  change_id: string;
  char_id: string;
  choice_id: string;
  before: Record<string, number>;
  requested_delta: Record<string, number>;
  after: Record<string, number>;
  tick: number;
}

/** 主线选择摘要（LensView.own_choices 每项） */
export interface OwnChoice {
  choice_id: string;
  run_id: string;
  player_id: string;
  char_id: string;
  node_id: string;
  option_id: string;
  request_id: string;
  tick: number;
  label?: string;
}

/** 主线亲历经历（量化失真引擎新增 LensView.experiences，memory_transfer 投影） */
export type Experience =
  | {
      kind: "choice";
      choice_id: string;
      label: string;
      before: Record<string, number>;
      after: Record<string, number>;
    }
  | {
      kind: "observation" | "main_observation";
      observation_id: string;
      holder: string;
      node_id: string | null;
      text?: string;
      /** 认知状态标注，如 presented_content_not_verified_truth（呈现内容，非已核实真相） */
      epistemic_status?: string;
      tick?: number;
    };

// ---------- 信念、判断 ----------

/** Belief：契约第 3 节 */
export interface Belief {
  belief_id: string;
  holder: string;
  claim: Claim;
  kind: BeliefKind;
  source_msg: string | null;
  source_char: string | null;
  depth: number;
  /** 主观采信程度 0~1，与 Claim.certainty（措辞确定性）独立 */
  confidence: number;
  trust_in_source: number;
  status: BeliefStatus;
  created_tick: number;
  updated_tick: number;
  claim_text: string;
}

/** Judgment：契约第 5.3 节 */
export interface Judgment {
  judgment_id: string;
  holder: string;
  about: string;
  stance: Stance;
  score: number;
  basis: string[];
  decision_id: string | null;
  tick: number;
}

// ---------- 决策 ----------

/** DecisionProposal：模型或规则备用输出，契约第 5.2 节 */
export interface DecisionProposal {
  selected_option_id: string;
  judgments: Array<{
    about: string;
    stance: Stance;
    score: number;
    basis: string[];
  }>;
  basis: string[];
  trait_keys: string[];
  explanation: string;
}

/** 规则评分（A 六维决策包新增）：每个候选的规则评分及各维贡献分解 */
export interface RuleScore {
  option_id: string;
  score: number;
  /** 因素分解：base（基线）、confidence（信念置信度）、trust（对听者信任）、trait:键（六维贡献） */
  factors: Record<string, number>;
}

/** DecisionRecord：契约第 5.2 节（A 六维决策包扩展候选快照字段） */
export interface DecisionRecord {
  decision_id: string;
  attempt: number;
  actor: string;
  context_revision: number;
  /** 该次决策实际提交的性格快照，不是当前 UI 值 */
  traits_used: Record<string, number>;
  belief_ids_used: string[];
  allowed_option_ids: string[];
  proposal: DecisionProposal;
  decision_source: DecisionSource;
  /** accepted / rejected / stale */
  validation_status: "accepted" | "rejected" | "stale";
  rejection_reason: string | null;
  /** 只有真正执行后才填；模型建议不等于执行结果 */
  executed_action_id: string | null;
  tick: number;
  explanation_source?: ExplanationSource;
  /** 该次决策实际提交的候选性格权重快照（option_id → {六维: 权重}；空对象=无性格倾向） */
  candidate_trait_weights?: Record<string, Record<string, number>>;
  /** 该次决策实际提交的规则评分及各维贡献（供对照，模型不要求选最高分） */
  rule_scores?: RuleScore[];
  /** 候选依据：option_id → 该候选要求的信念编号（如对照两个日期需两条 belief） */
  candidate_requirements?: Record<string, string[]>;
  /** A 引擎补充：该次实际输入摘要（与 traits_used 同源） */
  decision_input_summary?: {
    traits: Record<string, number>;
    belief_ids: string[];
    allowed_option_ids: string[];
  };
}

/** 已执行行动（LensView.next_action / Snapshot.characters[].action_now） */
export interface ActionRecord {
  action_id: string;
  actor: string;
  type: string;
  target: string | null;
  place: string | null;
  source_belief: string | null;
  because: string[];
  decision_id: string;
  decision_source: DecisionSource;
  tick: number;
  result: Record<string, unknown>;
  /** planned / executed / cancelled；A 引擎快照里的行动带此字段 */
  status?: "planned" | "executed" | "cancelled";
}

// ---------- 传播链 ----------

/** ChainView.initial_observations 每项：说话人最初看到的内容与缺口 */
export interface ChainObservation {
  observation_id: string;
  holder: string;
  fact_id: string;
  tick: number;
  claim: Claim;
  visible_slots: string[];
  initial: boolean;
  evidence_id: string | null;
  /** 本来就没看到的部分，与传话失真分开 */
  gaps: Array<{
    slot: string;
    before: unknown;
    after: unknown;
  }>;
  /** 量化失真引擎：回到角色亲历（主线观察投影）的锚点 */
  main_observation_id?: string | null;
  /** 量化失真引擎：共同来源文档 id */
  origin_id?: string | null;
}

/**
 * 量化失真公式输入（单跳冻结）：
 * A=说话者→听者认同度；B=说法不确定性；C=细节完备度；G=信息缺口率；
 * q=说话者信念置信度；x=基础失真倾向=0.2+0.8(1-q)。
 * 命中概率 p = x·A·(m·B + n·Cᵢ)，推断用 G，其余用 C。
 */
export interface DistortionInputs {
  A: number;
  B: number;
  C: number;
  G: number;
  q: number;
  x: number;
}

/** 失真判定记录：发生与未发生均保留；量化版含适用性与严重度两档 */
export interface OpApplied {
  op: "omit" | "drop_hedge" | "infer" | "exaggerate" | "taint";
  p: number;
  roll: number | null;
  applied: boolean;
  /** 量化版：该操作在本跳是否适用（不适用则 p=0、无抽样） */
  applicable?: boolean;
  /** 量化版：not_applicable / preserved（未命中）/ partial（部分档）/ complete（完全档） */
  level?: "not_applicable" | "preserved" | "partial" | "complete";
  slot: string | null;
  before: unknown;
  after: unknown;
  factors: Array<{
    /** 量化版为 A / x / B / C / G；旧版为 base 等 */
    name: string;
    value: number;
    weight: number;
    contribution: number;
  }>;
  /** 量化版：严重度抽样参数与抽样值（两档产生同一结果时无第二段抽样） */
  severity_p?: number;
  severity_roll?: number | null;
}

/** ChainView.hops 每项 */
export interface ChainHop {
  msg_id: string;
  tick: number;
  root_fact: string;
  parent_msg: string | null;
  source_belief: string;
  claim: Claim;
  ops_applied: OpApplied[];
  channel: "told" | "overheard";
  text: string;
  text_source: TextSource;
  decision_id: string;
  from: string;
  to: string;
  /** 量化失真引擎：本跳公式输入（A/B/C/G/q/x） */
  distortion_inputs?: DistortionInputs;
  /** 只标真正由本次传播引入的变化；无失真为空（原样传递）。推断含 *_expression 槽位 */
  diff: Array<{
    slot: string;
    before: unknown;
    after: unknown;
    op: OpApplied["op"];
    p: number;
  }>;
  listener_belief: string;
  claim_text: string;
}

/** ChainView.corrections 每项：新证据纠错，before/after 并排 */
export interface ChainCorrection {
  corr_id: string;
  holder: string;
  belief_id: string;
  before: { claim: Claim; confidence: number };
  after: { claim: Claim; confidence: number };
  evidence: {
    kind: "observation" | "msg";
    id: string;
  };
  tick: number;
  /** 量化失真引擎：本次文档查证新增或加强的字段 */
  verified_slots?: string[];
}

// ---------- 日志与快照 ----------

export type EventType =
  | "phase_change"
  | "player_ready"
  | "player_choice"
  | "trait_change"
  | "handoff"
  | "observe"
  | "message"
  | "belief_change"
  | "judgment"
  | "decision"
  | "action"
  | "correction"
  | "llm_fallback"
  | "control";

/** Event：契约第 6 节统一日志 */
export interface EventRecord {
  run_id: string;
  seq: number;
  revision: number;
  tick: number;
  phase: Phase;
  mode: Mode;
  llm_used: boolean;
  type: EventType;
  payload: Record<string, unknown>;
}

/** snapshot.decision_pending：模型等待时 UI 显示“决策中” */
export interface DecisionPending {
  decision_id: string;
  char_id: string;
  manual: boolean;
  status: string;
}

/** Snapshot.characters[] 每项（C 通过 WS/HTTP 提供） */
export interface SnapshotCharacter {
  char_id: string;
  name: string;
  owner_player_id: string | null;
  controller: string;
  location: string;
  action_now: ActionRecord | null;
}

/** Snapshot：接口契约第 3 节 */
export interface Snapshot {
  run_id: string;
  revision: number;
  seq: number;
  tick: number;
  phase: Phase;
  paused: boolean;
  mode: Mode;
  llm_ok: string | null;
  decision_pending: DecisionPending | null;
  required_players: number;
  players: Array<{
    player_id: string;
    char_id: string;
    ready: boolean;
    choice_submitted: boolean;
  }>;
  characters: SnapshotCharacter[];
  main_node_id: string | null;
  pending_players: string[];
  new_events: EventRecord[];
  resources?: Record<string, number>;
}

// ---------- B 直接消费的两种视图 ----------

/** LensView：接口契约第 4 节（A 提供，B 使用）。量化失真引擎新增 experiences：主线亲历投影 */
export interface LensView {
  run_id: string;
  phase: Phase;
  char: Character;
  trait_changes: TraitChange[];
  own_choices: OwnChoice[];
  beliefs: Belief[];
  judgments: Judgment[];
  /** 主线亲历（自己的选择与观察），只含本人经历（量化失真引擎新增，可选） */
  experiences?: Experience[];
  latest_decision: DecisionRecord | null;
  next_action: ActionRecord | null;
  recent_changes: EventRecord[];
}

/**
 * ChainView：接口契约第 5 节（A 提供，B 使用）。观众视图，禁止回灌模型。
 * A 六维决策包：分任务用事实链（fact 为 Fact）；主线用 claim 链（fact 为 null，
 * 以 main_claim_id 标识，main_observations 为主线原始观察）。
 */
export interface ChainView {
  run_id: string;
  fact: Fact | null;
  /** 主线链：链路接口支持主线 claim ID 时必填 */
  main_claim_id?: string | null;
  /** 主线链的原始观察记录 */
  main_observations?: Array<Record<string, unknown>>;
  initial_observations: ChainObservation[];
  hops: ChainHop[];
  corrections: ChainCorrection[];
}

/** char_id → 显示名 的映射辅助 */
export type CharNameMap = Record<string, string>;
