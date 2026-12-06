/**
 * LensPanel：角色透视镜原六栏目（B 交付组件）
 *
 * 栏目（任务书 B v1，保留原有六栏）：
 * 1. 所知信息  2. 来源  3. 判断  4. 依据与说明  5. 下一步  6. 最近变化
 *
 * 规则：
 * - 所知信息只渲染 LensView.beliefs（引擎保证角色局部认知）；没收到消息的角色不会出现那条消息。
 * - 依据与说明展示可核查状态与简短决策说明，不称“真实内心思考”。
 * - next_action 必须标 planned/executed/cancelled；拒绝的提议不显示成已执行。
 * - run_id 不匹配当前局时提示刷新，不把旧局数据当本局展示。
 */
import { useState } from "react";
import type {
  Belief,
  CharNameMap,
  EventRecord,
  Experience,
  Judgment,
  LensView,
  TraitSchemaItem,
} from "./types";
import { DecisionView } from "./DecisionView";

const experienceKindLabel: Record<Experience["kind"], string> = {
  choice: "自己的选择",
  observation: "亲历观察",
  main_observation: "主线所见",
};

export interface LensPanelProps {
  lens: LensView;
  /** 当前局的 run_id（由 C 提供）；不一致时提示刷新 */
  currentRunId?: string;
  traitSchema?: TraitSchemaItem[];
  charNames?: CharNameMap;
  /** 是否把“依据与说明/下一步”合并进 DecisionView 展示（默认 true，避免重复） */
  embedDecision?: boolean;
}

const kindLabel: Record<Belief["kind"], string> = {
  observed: "亲眼观察",
  heard: "听说",
  inferred: "推断",
};

const certLabel: Record<Belief["claim"]["certainty"], string> = {
  seen: "确定看到",
  heard: "据说",
  guess: "猜测",
};

const stanceLabel: Record<Judgment["stance"], string> = {
  trust: "信任",
  neutral: "中立",
  suspect: "怀疑",
};

const eventTypeLabel: Record<EventRecord["type"], string> = {
  phase_change: "阶段切换",
  player_ready: "玩家准备",
  player_choice: "主线选择",
  trait_change: "性格变化",
  handoff: "自动接管",
  observe: "观察",
  message: "消息传播",
  belief_change: "信念更新",
  judgment: "判断",
  decision: "决策",
  action: "行动",
  correction: "纠错",
  llm_fallback: "模型降级",
  control: "控制",
};

function summarizeEvent(e: EventRecord): string {
  const p = e.payload ?? {};
  const bits: string[] = [];
  if (typeof p.operation === "string") bits.push(p.operation);
  if (typeof p.before === "string" && typeof p.after === "string") bits.push(`${p.before} → ${p.after}`);
  if (typeof p.char_id === "string") bits.push(`角色 ${p.char_id}`);
  if (typeof p.actor === "string") bits.push(`角色 ${p.actor}`);
  if (typeof p.player_id === "string") bits.push(`玩家 ${p.player_id}`);
  if (typeof p.decision_id === "string") bits.push(`决策 ${p.decision_id}`);
  if (typeof p.msg_id === "string") bits.push(`消息 ${p.msg_id}`);
  if (typeof p.reason === "string") bits.push(`原因 ${p.reason}`);
  if (typeof p.choice_id === "string") bits.push(`选择 ${p.choice_id}`);
  if (typeof p.node_id === "string") bits.push(`节点 ${p.node_id}`);
  if (typeof p.option_id === "string") bits.push(`选项 ${p.option_id}`);
  return bits.join(" · ") || JSON.stringify(p).slice(0, 120);
}

export function LensPanel({ lens, currentRunId, traitSchema, charNames, embedDecision = true }: LensPanelProps) {
  const [showSuperseded, setShowSuperseded] = useState(false);
  const cn = (id: string) => charNames?.[id] ?? id;
  const runMismatch = currentRunId != null && currentRunId !== lens.run_id;

  const activeBeliefs = lens.beliefs.filter((b) => b.status === "active");
  const supersededBeliefs = lens.beliefs.filter((b) => b.status === "superseded");

  return (
    <div className="lens">
      {runMismatch && (
        <p className="lens-warn">
          该面板数据来自旧局（{lens.run_id.slice(0, 8)}…），与当前局不一致 —— 已阻止展示，等待刷新为新局数据（重置后旧局数据不可闪回）。
        </p>
      )}

      <div className="lens-grid">
        {/* 1. 所知信息 */}
        <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
          <div className="lens-section-title">
            <h4>① 所知信息</h4>
            <span className="lens-sub">该角色实际持有的信念</span>
          </div>
          {activeBeliefs.length === 0 && <div className="lens-empty">暂无已知信息。</div>}
          {activeBeliefs.map((b) => (
            <div className="lens-item" key={b.belief_id}>
              <div className="lens-item-head">
                <span className="lens-badge lens-badge--dim">{kindLabel[b.kind]}</span>
                <span className="lens-badge lens-badge--dim">{certLabel[b.claim.certainty]}</span>
                <span className="lens-mono">{b.belief_id}</span>
              </div>
              <p className="lens-small">{b.claim_text}</p>
              <p className="lens-dim-text lens-small">
                采信程度 {(b.confidence * 100).toFixed(0)}% · 转手第 {b.depth} 跳 · 更新于 tick {b.updated_tick}
              </p>
            </div>
          ))}
          {supersededBeliefs.length > 0 && (
            <>
              <p className="lens-small">
                <label className="lens-dim-text" style={{ cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={showSuperseded}
                    onChange={(ev) => setShowSuperseded(ev.target.checked)}
                  />{" "}
                  显示已被新证据替代的旧信念（{supersededBeliefs.length} 条）
                </label>
              </p>
              {showSuperseded &&
                supersededBeliefs.map((b) => (
                  <div className="lens-item lens-item--dim" key={b.belief_id}>
                    <div className="lens-item-head">
                      <span className="lens-badge lens-badge--dim">已被替代</span>
                      <span className="lens-mono">{b.belief_id}</span>
                    </div>
                    <p className="lens-small">{b.claim_text}</p>
                  </div>
                ))}
            </>
          )}
        </div>

        {/* 2. 来源 */}
        <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
          <div className="lens-section-title">
            <h4>② 来源</h4>
            <span className="lens-sub">信息从哪里来</span>
          </div>
          {lens.beliefs.length === 0 && <div className="lens-empty">暂无来源记录。</div>}
          {lens.beliefs
            .filter((b) => b.status === "active")
            .map((b) => (
              <div className="lens-item" key={b.belief_id}>
                <div className="lens-item-head">
                  <span className="lens-mono">{b.belief_id}</span>
                </div>
                {b.source_msg == null ? (
                  <p className="lens-small">亲眼观察（无上游消息，深度 0）</p>
                ) : (
                  <p className="lens-small">
                    来自 <span className="lens-slot-tag">{cn(b.source_char ?? "?")}</span> 的消息{" "}
                    <span className="lens-mono">{b.source_msg}</span> · 深度 {b.depth} · 对来源信任 {(b.trust_in_source * 100).toFixed(0)}%
                  </p>
                )}
              </div>
            ))}
        </div>

        {/* 亲历经历（量化失真引擎新增 experiences：只含本人选择与观察） */}
        {lens.experiences && lens.experiences.length > 0 && (
          <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
            <div className="lens-section-title">
              <h4>亲历经历（主线）</h4>
              <span className="lens-sub">只有本人经历；另一玩家的私有选项不会出现</span>
            </div>
            {(lens.experiences ?? []).slice().reverse().slice(0, 8).map((exp, i) => (
              <div className="lens-item" key={exp.kind === "choice" ? exp.choice_id : `${exp.observation_id}-${i}`}>
                <div className="lens-item-head">
                  <span className="lens-badge lens-badge--dim">{experienceKindLabel[exp.kind]}</span>
                  {exp.kind !== "choice" && exp.node_id ? (
                    <span className="lens-mono">节点 {exp.node_id}</span>
                  ) : null}
                  {exp.kind !== "choice" && exp.tick != null ? (
                    <span className="lens-mono">tick {exp.tick}</span>
                  ) : null}
                </div>
                {exp.kind === "choice" ? (
                  <p className="lens-small">{exp.label}</p>
                ) : (
                  <p className="lens-small">{exp.text ?? exp.observation_id}</p>
                )}
                {exp.kind === "choice" && (
                  <p className="lens-dim-text lens-small">
                    性格由{" "}
                    {Array.from(new Set([...Object.keys(exp.before), ...Object.keys(exp.after)])).map((k) => {
                      const d = exp.after[k] - exp.before[k];
                      return (
                        <span key={k} className={d > 0 ? "lens-delta lens-delta--up" : d < 0 ? "lens-delta lens-delta--down" : "lens-delta lens-delta--none"}>
                          {k}{d > 0 ? "+" : ""}{d.toFixed(2)}{" "}
                        </span>
                      );
                    })}
                    （详见性格透视的“选择影响”）
                  </p>
                )}
                {exp.kind !== "choice" && exp.epistemic_status === "presented_content_not_verified_truth" && (
                  <p className="lens-dim-text lens-small">认知状态：呈现内容，非已核实真相。</p>
                )}
              </div>
            ))}
          </div>
        )}

        {/* 3. 判断 */}
        <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
          <div className="lens-section-title">
            <h4>③ 判断</h4>
            <span className="lens-sub">对其他角色/事件的立场</span>
          </div>
          {lens.judgments.length === 0 && <div className="lens-empty">尚无判断记录。</div>}
          {lens.judgments.map((j) => (
            <div className="lens-item" key={j.judgment_id}>
              <div className="lens-item-head">
                <span>
                  对 <span className="lens-slot-tag">{cn(j.about)}</span> ·{" "}
                  <b
                    style={{
                      color:
                        j.stance === "trust"
                          ? "var(--lens-live)"
                          : j.stance === "suspect"
                            ? "var(--lens-danger)"
                            : "var(--lens-text-dim)",
                    }}
                  >
                    {stanceLabel[j.stance]}
                  </b>
                </span>
                <span className="lens-mono">tick {j.tick}</span>
              </div>
              <p className="lens-dim-text lens-small">
                程度 {(j.score * 100).toFixed(0)}% · 依据 {j.basis.join("、") || "（无）"}
                {j.decision_id ? ` · 决策 ${j.decision_id}` : ""}
              </p>
            </div>
          ))}
        </div>

        {/* 4/5. 依据与说明 + 下一步：由 DecisionView 承载（避免与决策面板重复），此处保留栏目锚点 */}
        {embedDecision ? (
          <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
            <div className="lens-section-title">
              <h4>④ 依据与说明 · ⑤ 下一步</h4>
              <span className="lens-sub">见下方决策与执行面板</span>
            </div>
            <p className="lens-dim-text lens-small">
              “依据与说明”展示模型给出的简短依据与可核查状态，“下一步”对应 AI 决策面板的执行结果
              （六维决策引擎在提交内一次完成选择与执行，next_action 恒为 null；
              已执行行动以 latest_decision.executed_action_id 与日志 action 事件为准），
              不称“真实内心思考”。
            </p>
          </div>
        ) : (
          <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
            <div className="lens-section-title">
              <h4>④ 依据与说明 · ⑤ 下一步</h4>
            </div>
            <NextActionBlock lens={lens} cn={cn} />
          </div>
        )}

        {/* 6. 最近变化 */}
        <div className="lens-panel" style={{ display: runMismatch ? "none" : undefined }}>
          <div className="lens-section-title">
            <h4>⑥ 最近变化</h4>
            <span className="lens-sub">属性 / 信念 / 判断 / 纠错 / 阶段</span>
          </div>
          {lens.recent_changes.length === 0 && <div className="lens-empty">暂无变化记录。</div>}
          {lens.recent_changes
            .slice()
            .reverse()
            .slice(0, 12)
            .map((e) => (
              <div className="lens-item" key={`${e.seq}`}>
                <div className="lens-item-head">
                  <span className="lens-badge lens-badge--dim">{eventTypeLabel[e.type]}</span>
                  <span className="lens-mono">
                    seq {e.seq} · tick {e.tick}
                  </span>
                </div>
                <p className="lens-small">{summarizeEvent(e)}</p>
              </div>
            ))}
        </div>
      </div>

      {/* 决策 + 执行（承载栏目④⑤的实体内容） */}
      <DecisionView
        decision={lens.latest_decision}
        nextAction={lens.next_action}
        currentTraits={lens.char?.traits}
        traitSchema={traitSchema}
        charName={cn}
      />
    </div>
  );
}

function NextActionBlock({ lens, cn }: { lens: LensView; cn: (id: string) => string }) {
  const a = lens.next_action;
  if (!a) {
    // 六维决策引擎：next_action 恒为 null，执行结果在决策记录与日志中
    return (
      <div className="lens-empty">
        无待执行动作条目（引擎在决策提交内一次完成选择与执行；已执行行动见 AI 决策面板的
        executed_action_id 与运行日志 action 事件，不虚构计划中的行动）。
      </div>
    );
  }
  return (
    <div className="lens-item">
      <div className="lens-item-head">
        <span
          className={`lens-badge ${
            a.status === "executed"
              ? "lens-badge--live"
              : a.status === "cancelled"
                ? "lens-badge--danger"
                : "lens-badge--rules"
          }`}
        >
          {a.status === "executed" ? "已执行" : a.status === "cancelled" ? "已取消" : a.status === "planned" ? "计划中" : "状态未标记"}
        </span>
        <span className="lens-mono">{a.action_id}</span>
        <span className="lens-mono">决策 {a.decision_id}</span>
      </div>
      <p className="lens-small">
        行动 <b>{a.type}</b>
        {a.target ? ` → ${cn(a.target)}` : ""} · 地点 {a.place ?? "—"} · tick {a.tick}
      </p>
      <p className="lens-dim-text lens-small">
        决策来源：{a.decision_source === "llm" ? "模型决策" : "规则备用决策"}
        {a.source_belief ? ` · 基于信念 ${a.source_belief}` : " · 不基于具体信念"}
      </p>
    </div>
  );
}

export default LensPanel;
