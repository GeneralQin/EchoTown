/**
 * ChainView：观众传播链（B 交付组件）
 *
 * 展示（任务书 B v1 + 接口契约第 5 节 + A 量化失真引擎扩展）：
 * - 观众视角的原始事实（fact）。
 * - 初始信息缺口（initial_observations.gaps）：本来就没看到的部分，与传话失真分开。
 * - 每一跳：谁传给谁、说法内容、与说话人持有版本的差异（diff）、台词来源。
 *   原样传递（diff 为空）也展示；无失真不硬凑。
 * - 量化失真：每跳显示公式输入（A/B/C/G/q/x），ops_applied 含适用性、命中概率、
 *   抽样、严重度两档（partial/complete）与字段变化；推断字段的表述方式（tentative/asserted）。
 * - 纠错（corrections）：获得新证据后的 before/after 并排；verified_slots 列出本次
 *   文档查证新增或加强的字段。
 * - 本视图是观众视图：可以展示真相，但不得反向成为角色输入（页面标注）。
 */
import type { ChainView as ChainViewData, CharNameMap, Claim } from "./types";

export interface ChainViewProps {
  chain: ChainViewData;
  charNames?: CharNameMap;
  currentRunId?: string;
}

const opLabel: Record<string, string> = {
  omit: "遗漏",
  drop_hedge: "丢失不确定性",
  infer: "推断",
  exaggerate: "夸大",
  taint: "评价色彩",
};

const levelLabel: Record<string, string> = {
  not_applicable: "不适用",
  preserved: "未命中",
  partial: "部分档",
  complete: "完全档",
};

const certLabel: Record<Claim["certainty"], string> = {
  seen: "确定看到",
  heard: "据说",
  guess: "猜测",
};

const toneLabel: Record<Claim["tone"], string> = {
  neutral: "中性",
  negative: "负面",
  strong_negative: "强烈负面",
};

const expressionLabel: Record<string, string> = {
  tentative: "试探性提及",
  asserted: "当作事实断言",
};

const evidenceLabel: Record<string, string> = {
  observation: "亲眼观察的新证据",
  msg: "收到的消息",
};

const slotLabel: Record<string, string> = {
  place: "地点",
  time: "时间",
  intent: "意图",
  certainty: "确定程度",
  intensity: "强度",
  tone: "语气",
  place_expression: "地点表述",
  time_expression: "时间表述",
  intent_expression: "意图表述",
};

function fmt(v: unknown): string {
  if (v == null) return "（空）";
  if (typeof v === "number") return String(v);
  return String(v);
}

function cnOf(charNames: CharNameMap | undefined, id: string): string {
  return charNames?.[id] ? `${charNames[id]}（${id}）` : id;
}

function fmtInput(key: string, v: number): string {
  return `${key}=${v.toFixed(2)}`;
}

export function ChainView({ chain, charNames, currentRunId }: ChainViewProps) {
  const runMismatch = currentRunId != null && currentRunId !== chain.run_id;

  return (
    <div className="lens">
      {runMismatch && (
        <p className="lens-warn">传播链数据来自旧局，已阻止展示，等待刷新。</p>
      )}

      <div className="lens-panel">
        <div className="lens-section-title">
          <h3>
            {chain.fact
              ? `传播链 · 事实 ${chain.fact.fact_id}`
              : `主线传播链 · ${chain.main_claim_id ?? ""}`}
          </h3>
          <span className="lens-badge lens-badge--dim">观众视图（全景），不作为任何角色的输入</span>
        </div>

        {/* 客观事实（分任务事实链）或主线说明（fact 为 null） */}
        {chain.fact ? (
          <div className="lens-item">
            <div className="lens-item-head">
              <h4>客观事实（只有观众和引擎可见）</h4>
              <span className="lens-mono">tick {chain.fact.tick}</span>
            </div>
            <p className="lens-small">
              <span className="lens-slot-tag">{cnOf(charNames, chain.fact.claim.actor)}</span>{" "}
              {chain.fact.claim.act} → {chain.fact.claim.object}
              {chain.fact.claim.place ? ` · 地点 ${chain.fact.claim.place}` : ""}
              {chain.fact.claim.time != null ? ` · 时间 ${fmt(chain.fact.claim.time)}` : ""}
              {chain.fact.claim.intent ? ` · 意图 ${chain.fact.claim.intent}` : " · 意图未知"}
              {" · 语气 "}
              {toneLabel[chain.fact.claim.tone] ?? chain.fact.claim.tone}
            </p>
          </div>
        ) : (
          <div className="lens-item">
            <div className="lens-item-head">
              <h4>主线链（claim 传播追踪）</h4>
            </div>
            <p className="lens-small">
              本链追踪主线观察中的说法{" "}
              <span className="lens-mono">{chain.main_claim_id ?? "（未提供 claim id）"}</span>{" "}
              的传播与转述；主线阶段以玩家与角色的亲身观察为源头，没有独立的“客观事实”条目——
              各人说法之间的出入以传播链与纠错为准。
            </p>
            {(chain.main_observations ?? []).length > 0 && (
              <p className="lens-dim-text lens-small">
                主线原始观察 {chain.main_observations!.length} 条（holders：{" "}
                {chain
                  .main_observations!.map((m) => cnOf(charNames, String(m.holder ?? "?")))
                  .join("、")}
                ）。
              </p>
            )}
          </div>
        )}

        {/* 初始信息缺口 */}
        <div className="lens-panel" style={{ background: "var(--lens-panel-2)", marginBottom: 10 }}>
          <div className="lens-section-title">
            <h4>初始信息缺口</h4>
            <span className="lens-sub">说话人最初就没看到的部分 —— 与传话时的失真分开</span>
          </div>
          {chain.initial_observations.length === 0 && <div className="lens-empty">无初始观察记录。</div>}
          {chain.initial_observations.map((o) => (
            <div className="lens-item" key={o.observation_id}>
              <div className="lens-item-head">
                <span>
                  <span className="lens-slot-tag">{cnOf(charNames, o.holder)}</span> 最初观察到
                </span>
                <span className="lens-mono">tick {o.tick}</span>
              </div>
              <p className="lens-dim-text lens-small">
                可见槽位：{o.visible_slots.join("、") || "（无）"}
                {o.main_observation_id ? ` · 亲历锚点 ${o.main_observation_id}` : ""}
                {o.origin_id ? ` · 来源文档 ${o.origin_id}` : ""}
              </p>
              {o.gaps.length === 0 ? (
                <p className="lens-small">看到了完整信息，没有初始缺口。</p>
              ) : (
                o.gaps.map((g, i) => (
                  <span className="lens-diff-chip lens-diff-chip--neutral" key={i}>
                    <span className="lens-slot-tag">{slotLabel[g.slot] ?? g.slot}</span>
                    <span className="lens-arrow">{fmt(g.before)}</span>→<span>{fmt(g.after)}</span>
                  </span>
                ))
              )}
              <p className="lens-dim-text lens-small">
                初始说法确定程度：{o.claim ? certLabel[o.claim.certainty] : "—"}
              </p>
            </div>
          ))}
        </div>

        {/* 每一跳 */}
        <div className="lens-section-title">
          <h4>传话路径（{chain.hops.length} 跳）</h4>
          <span className="lens-sub">只标真正由本次传播引入的变化；原样传递也展示</span>
        </div>
        {chain.hops.length === 0 && <div className="lens-empty">尚无传播记录。</div>}
        {chain.hops.map((h) => {
          const faithful = h.diff.length === 0;
          return (
            <div className={`lens-item lens-hop ${faithful ? "lens-hop--faithful" : ""}`} key={h.msg_id}>
              <div className="lens-item-head">
                <span>
                  <b>{cnOf(charNames, h.from)}</b> <span className="lens-arrow">→</span>{" "}
                  <b>{cnOf(charNames, h.to)}</b>
                </span>
                <span className="lens-badge lens-badge--dim">
                  {h.channel === "told" ? "转述" : "旁听"}
                </span>
                <span className="lens-badge lens-badge--dim">
                  {h.text_source === "llm" ? "模型台词" : "模板台词"}
                </span>
                <span className="lens-mono">
                  {h.msg_id} · tick {h.tick} · 决策 {h.decision_id}
                </span>
              </div>

              <p className="lens-small">{h.text || h.claim_text}</p>

              {/* 量化失真公式输入 */}
              {h.distortion_inputs && (
                <p className="lens-dim-text lens-small">
                  失真公式输入（单跳冻结）：
                  {(["A", "B", "C", "G", "q", "x"] as const)
                    .map((k) => fmtInput(k, h.distortion_inputs![k]))
                    .join(" · ")}
                  —— 命中概率 p = x·A·(m·B + n·C 或 G)；A=说话者→听者认同度，B=说法不确定性，
                  C=细节完备度，G=信息缺口率，q=说话者信念置信度，x=基础失真倾向。
                </p>
              )}

              {faithful ? (
                <p className="lens-small" style={{ color: "var(--lens-live)" }}>
                  原样传递：本次传播没有引入任何变化。
                </p>
              ) : (
                <div>
                  {h.diff.map((d, i) => {
                    const isExpr = d.slot.endsWith("_expression");
                    return (
                      <span className="lens-diff-chip" key={i}>
                        <span className="lens-badge lens-badge--danger">{opLabel[d.op] ?? d.op}</span>
                        <span className="lens-slot-tag">{slotLabel[d.slot] ?? d.slot}</span>
                        {isExpr ? (
                          <span>{expressionLabel[String(d.after)] ?? fmt(d.after)}</span>
                        ) : (
                          <>
                            <span>{fmt(d.before)}</span>
                            <span className="lens-arrow">→</span>
                            <span>{fmt(d.after)}</span>
                          </>
                        )}
                        <span className="lens-dim-text">p={d.p.toFixed(2)}</span>
                      </span>
                    );
                  })}
                </div>
              )}

              <details className="lens-details">
                <summary>失真判定明细（含未发生的判定与严重度两档）</summary>
                {h.ops_applied.map((op, i) => (
                  <p key={i} className="lens-mono">
                    {opLabel[op.op] ?? op.op}：
                    {op.applicable === false ? (
                      <span>本跳不适用</span>
                    ) : (
                      <>
                        p={op.p.toFixed(2)} · roll={op.roll != null ? op.roll.toFixed(3) : "—"} ·{" "}
                        {op.applied ? (
                          <span style={{ color: "var(--lens-danger)" }}>
                            命中（{levelLabel[op.level ?? ""] ?? op.level}）
                          </span>
                        ) : (
                          <span>未命中</span>
                        )}
                        {op.applied && op.severity_p != null ? (
                          ` · 严重度 p=${op.severity_p.toFixed(2)}`
                        ) : ""}
                        {op.slot ? ` · 槽位 ${slotLabel[op.slot] ?? op.slot}` : ""}
                        {op.factors.length > 0
                          ? ` · 因素 ${op.factors
                              .map((f) => `${f.name}=${f.value.toFixed(2)}×${f.weight}`)
                              .join(" ")}` : ""}
                      </>
                    )}
                  </p>
                ))}
              </details>
              {h.parent_msg && (
                <p className="lens-dim-text lens-small">上游消息：{h.parent_msg} · 接收方形成信念 {h.listener_belief}</p>
              )}
            </div>
          );
        })}

        {/* 纠错 */}
        <div className="lens-section-title" style={{ marginTop: 12 }}>
          <h4>新证据纠错（before / after 并排）</h4>
          <span className="lens-sub">只纠正实际获得该证据的角色</span>
        </div>
        {chain.corrections.length === 0 && <div className="lens-empty">暂无纠错记录。</div>}
        {chain.corrections.map((c) => {
          const keys = Array.from(
            new Set([...Object.keys(c.before.claim ?? {}), ...Object.keys(c.after.claim ?? {})])
          );
          const diffSlots = keys.filter(
            (k) =>
              (c.before.claim as unknown as Record<string, unknown>)?.[k] !==
              (c.after.claim as unknown as Record<string, unknown>)?.[k]
          );
          return (
            <div className="lens-item" key={c.corr_id}>
              <div className="lens-item-head">
                <span>
                  <span className="lens-slot-tag">{cnOf(charNames, c.holder)}</span> 的信念 {c.belief_id} 被纠正
                </span>
                <span className="lens-mono">
                  {c.corr_id} · tick {c.tick}
                </span>
              </div>
              <p className="lens-dim-text lens-small">
                依据：{evidenceLabel[c.evidence.kind] ?? c.evidence.kind} {c.evidence.id}
                {c.verified_slots && c.verified_slots.length > 0
                  ? ` · 本次查证核实字段：${c.verified_slots.map((s) => slotLabel[s] ?? s).join("、")}`
                  : ""}
              </p>
              <div className="lens-compare">
                <div className="lens-compare-side lens-compare-side--before">
                  <div className="lens-compare-title">纠正前 · 采信 {(c.before.confidence * 100).toFixed(0)}%</div>
                  {diffSlots.map((slot) => (
                    <p key={slot} className="lens-mono">
                      {slotLabel[slot] ?? slot}:{" "}
                      {fmt((c.before.claim as unknown as Record<string, unknown>)[slot])}
                    </p>
                  ))}
                </div>
                <div className="lens-compare-side lens-compare-side--after">
                  <div className="lens-compare-title">纠正后 · 采信 {(c.after.confidence * 100).toFixed(0)}%</div>
                  {diffSlots.map((slot) => (
                    <p key={slot} className="lens-mono">
                      {slotLabel[slot] ?? slot}:{" "}
                      {fmt((c.after.claim as unknown as Record<string, unknown>)[slot])}
                    </p>
                  ))}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default ChainView;
