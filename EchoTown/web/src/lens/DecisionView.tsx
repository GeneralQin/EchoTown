/**
 * DecisionView：AI 决策与执行（B 交付组件）
 *
 * 展示（任务书 B v1 + 接口契约第 4 节）：
 * - 实际 traits_used（该次决策的性格快照，与“当前性格”分开，不拿最新值冒充历史输入）。
 * - 证据编号（belief_ids_used）、候选选择（allowed_option_ids）、decision_source、
 *   校验状态（validation_status）与已执行行动（executed_action_id）。
 * - 分清：模型提议被拒绝 / 取消 / 已过期 / 已经执行；没有 executed_action_id 不显示“已执行”。
 * - 模型选行动但台词失败时显示“模型决策 / 模板台词”，不写成规则决策。
 * - 模型声明用到某属性（trait_keys）只是声明的依据，不等于已证明因果。
 * - 模型等待（decisionPending）显示“决策中”，不虚构已执行动作。
 */
import type { ActionRecord, DecisionPending, DecisionRecord, TraitSchemaItem } from "./types";
import { ModeBadge } from "./ModeBadge";

export interface DecisionViewProps {
  decision: DecisionRecord | null;
  nextAction?: ActionRecord | null;
  /** 当前性格（traits），仅用于与 traits_used 并排对照，不覆盖历史值 */
  currentTraits?: Record<string, number> | null;
  traitSchema?: TraitSchemaItem[];
  decisionPending?: DecisionPending | null;
  charName?: (id: string) => string;
}

const statusLabel: Record<DecisionRecord["validation_status"], string> = {
  accepted: "校验通过",
  rejected: "提议被拒绝",
  stale: "已过期弃置",
};

const statusClass: Record<DecisionRecord["validation_status"], string> = {
  accepted: "lens-badge--live",
  rejected: "lens-badge--danger",
  stale: "lens-badge--dim",
};

function pct(v: number | undefined | null): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${Math.round(v * 100)}%`;
}

function traitName(key: string, schema: TraitSchemaItem[] | undefined): string {
  return schema?.find((s) => s.key === key)?.name ?? schema?.find((s) => s.key === key)?.label ?? key;
}

function ExecStatus({ decision, nextAction }: { decision: DecisionRecord; nextAction?: ActionRecord | null }) {
  const executed = decision.executed_action_id != null;
  const action = nextAction?.action_id === decision.executed_action_id ? nextAction : null;
  if (executed) {
    return (
      <span>
        <span className="lens-badge lens-badge--live">已执行</span>{" "}
        <span className="lens-mono">{decision.executed_action_id}</span>
        {action?.status === "executed" && <span className="lens-dim-text lens-small">（行动状态：已执行）</span>}
        {action?.status && action.status !== "executed" && (
          <span className="lens-warn lens-small">注意：行动状态为 {action.status}，不要视为已执行。</span>
        )}
      </span>
    );
  }
  if (decision.validation_status === "rejected") {
    return <span className="lens-badge lens-badge--danger">未执行（提议被拒绝）</span>;
  }
  if (decision.validation_status === "stale") {
    return <span className="lens-badge lens-badge--dim">未执行（响应已过期，弃置）</span>;
  }
  return <span className="lens-badge lens-badge--dim">未执行</span>;
}

export function DecisionView({
  decision,
  nextAction,
  currentTraits,
  traitSchema,
  decisionPending,
  charName,
}: DecisionViewProps) {
  if (decisionPending && (!decision || decision.decision_id !== decisionPending.decision_id)) {
    // 模型等待中：不能虚构已执行动作
    return (
      <div className="lens">
        <div className="lens-panel">
          <div className="lens-section-title">
            <h4>AI 决策</h4>
            <ModeBadge mode="live" decisionPending={decisionPending} charName={charName} />
          </div>
          <div className="lens-empty">
            决策中 —— 正在等待模型依据当前性格与已知信息选择行动，结果出来后此处显示依据与执行状态。
          </div>
        </div>
      </div>
    );
  }

  if (!decision) {
    return (
      <div className="lens">
        <div className="lens-panel">
          <div className="lens-section-title">
            <h4>AI 决策</h4>
          </div>
          <div className="lens-empty">该角色尚无已记录的决策（主线阶段由玩家操控，分任务开始后 AI 才自主决策）。</div>
        </div>
      </div>
    );
  }

  const p = decision.proposal;
  const usedKeys = Object.keys(decision.traits_used ?? {});
  const traitKeys = p?.trait_keys ?? [];
  const isLlm = decision.decision_source === "llm";
  const isLlmDecisionTemplateExplanation =
    isLlm && decision.explanation_source === "template";

  return (
    <div className="lens">
      <div className="lens-panel">
        <div className="lens-section-title">
          <h4>AI 决策 · {decision.decision_id}</h4>
          <span className="lens-sub">
            第 {decision.attempt} 次尝试 · tick {decision.tick} · 上下文版本 rev {decision.context_revision}
          </span>
        </div>

        {/* 来源徽标：决策来源与台词/说明来源分开 */}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
          <ModeBadge mode={isLlm ? "live" : "rules"} combined />
          {isLlmDecisionTemplateExplanation && (
            <span className="lens-badge lens-badge--dim">模型决策 / 模板说明</span>
          )}
          <span className={`lens-badge ${statusClass[decision.validation_status]}`}>
            {statusLabel[decision.validation_status]}
          </span>
        </div>

        {decision.validation_status === "rejected" && decision.rejection_reason && (
          <p className="lens-warn">拒绝原因：{decision.rejection_reason}（该提议未执行，备用决策另记一次有效记录）</p>
        )}
        {decision.validation_status === "stale" && (
          <p className="lens-note">该响应在暂停/重置或状态变更后到达，已被弃置，不会写入当前状态。</p>
        )}

        {/* 该次实际使用的性格快照 */}
        <div className="lens-item">
          <div className="lens-item-head">
            <h4>决策时实际使用的性格快照（traits_used）</h4>
          </div>
          <p className="lens-dim-text lens-small">
            这是<b>该次决策当时</b>提交给模型/规则的性格值；与右侧“当前性格”是两个时间的快照，不能互相冒充。
          </p>
          <div className="lens-compare">
            <div className="lens-compare-side">
              <div className="lens-compare-title">该次决策输入</div>
              {usedKeys.map((k) => (
                <div key={k} className="lens-mono">
                  {traitName(k, traitSchema)} = {pct(decision.traits_used[k])}
                </div>
              ))}
            </div>
            <div className="lens-compare-side">
              <div className="lens-compare-title">当前性格（实时）</div>
              {usedKeys.map((k) => (
                <div key={k} className="lens-mono">
                  {traitName(k, traitSchema)} = {pct(currentTraits?.[k] ?? null)}
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* 证据编号 */}
        <div className="lens-item">
          <div className="lens-item-head">
            <h4>依据的证据编号（belief_ids_used）</h4>
          </div>
          {(decision.belief_ids_used ?? []).length === 0 ? (
            <span className="lens-dim-text lens-small">无证据编号 —— 依据可为空（表达性格驱动或等待），不得编造证据。</span>
          ) : (
            (decision.belief_ids_used ?? []).map((b) => (
              <span key={b} className="lens-option lens-mono">
                {b}
              </span>
            ))
          )}
        </div>

        {/* 候选选择与选中项 */}
        <div className="lens-item">
          <div className="lens-item-head">
            <h4>候选选择（合法行动集合）</h4>
          </div>
          {(decision.allowed_option_ids ?? []).map((oid) => {
            const selected = p?.selected_option_id === oid;
            return (
              <span
                key={oid}
                className={`lens-option ${selected ? "lens-option--selected" : ""}`}
                title={selected ? "被选中" : "未被选中"}
              >
                {selected ? "✓ " : ""}
                {oid}
              </span>
            );
          })}
          {(decision.candidate_requirements ?? null) && Object.keys(decision.candidate_requirements!).length > 0 && (
            <div style={{ marginTop: 6 }}>
              <span className="lens-dim-text lens-small">候选依据（需要先知道的证据）：</span>
              {Object.entries(decision.candidate_requirements!).map(([oid, beliefs]) => (
                <p key={oid} className="lens-small" style={{ margin: "2px 0" }}>
                  <span className="lens-mono">{oid}</span>
                  {beliefs.length === 0 ? (
                    <span className="lens-dim-text"> —— 无前置证据要求</span>
                  ) : (
                    <span>
                      {" "}
                      需要先知道{" "}
                      {beliefs.map((b) => (
                        <span key={b} className="lens-option lens-mono">
                          {b}
                        </span>
                      ))}
                    </span>
                  )}
                </p>
              ))}
            </div>
          )}
        </div>

        {/* 候选性格权重（A 六维决策包新增） */}
        {decision.candidate_trait_weights && (
          <div className="lens-item">
            <div className="lens-item-head">
              <h4>候选性格权重（该次提交的候选表）</h4>
            </div>
            <p className="lens-dim-text lens-small">
              该快照与决策同版本：权重为 0 的维度与候选无关；正值＝维度高时更倾向，
              负值＝维度低时更倾向。空权重＝该候选无性格倾向。
            </p>
            {Object.entries(decision.candidate_trait_weights)
              .filter(([, w]) => Object.values(w).some((v) => v !== 0))
              .map(([oid, weights]) => (
                <p key={oid} className="lens-small" style={{ margin: "3px 0" }}>
                  <span className="lens-mono">{oid}</span>：
                  {Object.entries(weights)
                    .filter(([, v]) => v !== 0)
                    .map(([k, v]) => (
                      <span
                        key={k}
                        className={`lens-delta ${v > 0 ? "lens-delta--up" : "lens-delta--down"}`}
                      >
                        {" "}
                        {k}
                        {v > 0 ? "+" : ""}
                        {v}{" "}
                      </span>
                    ))}
                </p>
              ))}
          </div>
        )}

        {/* 规则评分与各维贡献（A 六维决策包新增） */}
        {decision.rule_scores && decision.rule_scores.length > 0 && (
          <div className="lens-item">
            <div className="lens-item-head">
              <h4>规则评分与性格贡献（对照用）</h4>
            </div>
            <p className="lens-dim-text lens-small">
              这是规则备用的打分表，供对照与可核查；模型决策不要求选最高分。
              因素：base 基线、confidence 信念置信度、trust 对听者信任、trait:键 六维贡献。
            </p>
            <table className="lens-log-table">
              <thead>
                <tr>
                  <th>候选</th>
                  <th>评分</th>
                  <th>主要因素</th>
                </tr>
              </thead>
              <tbody>
                {decision.rule_scores.map((s) => {
                  const top = Object.entries(s.factors ?? {})
                    .filter(([, v]) => Math.abs(v) > 0.01)
                    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
                    .slice(0, 4);
                  return (
                    <tr key={s.option_id}>
                      <td className="lens-mono">
                        {p?.selected_option_id === s.option_id ? "✓ " : ""}
                        {s.option_id}
                      </td>
                      <td className="lens-mono">{s.score.toFixed(2)}</td>
                      <td className="lens-mono">
                        {top.map(([k, v]) => (
                          <span key={k} className={v > 0 ? "lens-delta lens-delta--up" : "lens-delta lens-delta--down"}>
                            {k.replace("trait:", "")}
                            {v > 0 ? "+" : ""}
                            {v.toFixed(2)}{" "}
                          </span>
                        ))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* 判断 */}
        {p?.judgments && p.judgments.length > 0 && (
          <div className="lens-item">
            <div className="lens-item-head">
              <h4>本次提交的判断</h4>
            </div>
            {p.judgments.map((j, i) => (
              <div key={i} className="lens-small">
                对 <span className="lens-slot-tag">{charName ? charName(j.about) : j.about}</span>：
                {j.stance === "trust" ? "倾向信任" : j.stance === "suspect" ? "有所怀疑" : "保持中立"}（评分 {j.score.toFixed(2)}）
                {j.basis.length > 0 && <span className="lens-dim-text"> · 依据 {j.basis.join("、")}</span>}
              </div>
            ))}
          </div>
        )}

        {/* 简短说明 */}
        {p?.explanation && (
          <div className="lens-item">
            <div className="lens-item-head">
              <h4>简短决策说明</h4>
              <span className="lens-badge lens-badge--dim">
                {decision.explanation_source === "llm" ? "模型说明" : decision.explanation_source === "template" ? "模板说明" : decision.explanation_source ?? "说明来源未标"}
              </span>
            </div>
            <p>{p.explanation}</p>
            {traitKeys.length > 0 && (
              <p className="lens-dim-text lens-small">
                声明相关属性：{traitKeys.map((k) => traitName(k, traitSchema)).join("、")}
                —— 这是模型声明的依据，展示为可核查状态，不等于已证明因果。
              </p>
            )}
          </div>
        )}

        {/* 执行结果 */}
        <div className="lens-item">
          <div className="lens-item-head">
            <h4>执行结果</h4>
          </div>
          <ExecStatus decision={decision} nextAction={nextAction} />
        </div>
      </div>
    </div>
  );
}

export default DecisionView;
