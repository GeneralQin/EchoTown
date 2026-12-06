/**
 * TraitView：性格透视（B 交付组件）
 *
 * 展示（任务书 B v1）：
 * - 基础性格（base_traits，不变）、当前性格（traits）、主线结束快照（branch_start_traits）。
 * - 选择导致的前后变化（trait_changes：before / requested_delta / after + choice_id）。
 * - 属性名从 TraitSchema 配置读取，不做代定；schema 缺失时回退显示原始键。
 * - 主线（main）可查看变化；分任务（branch）显示“AI 接管，当前为观察阶段”。
 * - 值为 0~1（数据契约统一约定），展示为百分比进度条。
 */
import type { Character, OwnChoice, Phase, TraitChange, TraitSchemaItem } from "./types";

export interface TraitViewProps {
  char: Character;
  traitChanges: TraitChange[];
  traitSchema?: TraitSchemaItem[];
  ownChoices?: OwnChoice[];
  phase: Phase;
}

function pct(v: number | undefined | null): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${Math.round(v * 100)}%`;
}

function fmtDelta(d: number): string {
  if (d > 0) return `+${d.toFixed(2)}`;
  if (d < 0) return d.toFixed(2);
  return "±0";
}

function deltaClass(d: number): string {
  if (d > 0) return "lens-delta lens-delta--up";
  if (d < 0) return "lens-delta lens-delta--down";
  return "lens-delta lens-delta--none";
}

function choiceLabel(choiceId: string, ownChoices: OwnChoice[] | undefined): string {
  const oc = ownChoices?.find((c) => c.choice_id === choiceId);
  if (oc) return `节点 ${oc.node_id} · 选项 ${oc.option_id}${oc.label ? `「${oc.label}」` : ""}`;
  return `选择 ${choiceId}`;
}

/** 从 schema 取显示名；缺失回退原始键，不代定 */
function traitName(key: string, schema: TraitSchemaItem[] | undefined): string {
  const item = schema?.find((s) => s.key === key);
  return item?.name ?? item?.label ?? key;
}

function traitScale(key: string, schema: TraitSchemaItem[] | undefined): string | null {
  const item = schema?.find((s) => s.key === key);
  if (!item) return null;
  // 正式主线 mainline.json 使用 low/high；旧演示 fixture 使用 low_label/high_label
  const low = item.low ?? item.low_label;
  const high = item.high ?? item.high_label;
  if (!low || !high) return null;
  return `${low} ↔ ${high}`;
}

function TraitBarLine({
  label,
  value,
  kind,
}: {
  label: string;
  value: number | undefined;
  kind: "base" | "current" | "branch";
}) {
  if (value == null) return null;
  return (
    <div className="lens-bar-line">
      <span className="lens-bar-line-label">{label}</span>
      <span className="lens-bar-track">
        <span
          className={`lens-bar-fill lens-bar-fill--${kind}`}
          style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }}
        />
      </span>
      <span className="lens-bar-line-value">{pct(value)}</span>
    </div>
  );
}

export function TraitView({ char, traitChanges, traitSchema, ownChoices, phase }: TraitViewProps) {
  const keys = Array.from(
    new Set([...Object.keys(char.base_traits ?? {}), ...Object.keys(char.traits ?? {})])
  );
  const branchStart = char.branch_start_traits;
  const hasBranchSnapshot = branchStart != null;

  return (
    <div className="lens">
      <div className="lens-panel">
        <div className="lens-section-title">
          <h3>性格透视 · {char.name}</h3>
          <span className="lens-sub">
            {char.role ? `身份：${char.role} · ` : ""}
            {char.controller === "ai" ? "AI 控制" : `玩家 ${char.owner_player_id ?? "?"} 控制`}
          </span>
        </div>

        {/* 阶段提示 */}
        <p>
          {phase === "main" && (
            <span className="lens-note">
              主线进行中：玩家的选择会修改<b>当前性格</b>；基础性格保持不变。
            </span>
          )}
          {phase === "branch" && (
            <span className="lens-warn">AI 接管，当前为观察阶段 —— 五个角色由 AI 依据性格与局部信息自主行动，玩家不再操控。</span>
          )}
          {phase === "waiting" && <span className="lens-note">等待开始：性格暂为初始值。</span>}
          {phase === "finished" && <span className="lens-note">本局已结束，保留最后状态供查看。</span>}
        </p>

        {/* 三组性格条 */}
        {keys.length === 0 ? (
          <div className="lens-empty">属性维度待内容配置（TraitSchema），未定义前不显示数值。</div>
        ) : (
          keys.map((key) => {
            const scale = traitScale(key, traitSchema);
            const desc = traitSchema?.find((s) => s.key === key)?.description;
            const current = char.traits?.[key];
            const base = char.base_traits?.[key];
            const d = current != null && base != null ? current - base : null;
            return (
              <div className="lens-trait-row" key={key}>
                <div className="lens-trait-head">
                  <span className="lens-trait-name">{traitName(key, traitSchema)}</span>
                  {scale && <span className="lens-trait-scale">{scale}</span>}
                  {d != null && Math.abs(d) > 1e-9 && (
                    <span className={deltaClass(d)}>较基础 {fmtDelta(Math.round(d * 100) / 100)}</span>
                  )}
                </div>
                {desc && <div className="lens-trait-scale">{desc}</div>}
                <div className="lens-bar-group">
                  <TraitBarLine label="基础性格" value={base} kind="base" />
                  <TraitBarLine label="当前性格" value={current} kind="current" />
                  {hasBranchSnapshot && (
                    <TraitBarLine label="主线结束快照" value={branchStart?.[key]} kind="branch" />
                  )}
                </div>
              </div>
            );
          })
        )}
        {!hasBranchSnapshot && keys.length > 0 && (
          <p className="lens-dim-text lens-small">主线尚未结束：主线结束时的性格快照（branch_start_traits）保存后在此显示。</p>
        )}
      </div>

      {/* 选择导致的前后变化 */}
      <div className="lens-panel">
        <div className="lens-section-title">
          <h4>选择影响 · 前后变化</h4>
          <span className="lens-sub">主线选项带来的变化可追溯（choice_id 对应）</span>
        </div>
        {traitChanges.length === 0 ? (
          <div className="lens-empty">
            {phase === "main" ? "本角色尚无选择带来的变化。" : phase === "waiting" ? "尚未开始。" : "本局该角色无主线选择变化记录。"}
          </div>
        ) : (
          traitChanges.map((tc) => {
            const deltaKeys = Array.from(new Set([...Object.keys(tc.requested_delta ?? {}), ...Object.keys(tc.after ?? {})]));
            return (
              <div className="lens-item" key={tc.change_id}>
                <div className="lens-item-head">
                  <span className="lens-mono">{tc.change_id}</span>
                  <span className="lens-badge lens-badge--dim">{choiceLabel(tc.choice_id, ownChoices)}</span>
                  <span className="lens-mono">tick {tc.tick}</span>
                </div>
                {deltaKeys.map((k) => {
                  const before = tc.before?.[k];
                  const after = tc.after?.[k];
                  const req = tc.requested_delta?.[k];
                  const actual = before != null && after != null ? after - before : null;
                  const clamped = req != null && actual != null && Math.abs(req - actual) > 1e-9;
                  return (
                    <div className="lens-small" key={k} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                      <span className="lens-slot-tag">{traitName(k, traitSchema)}</span>
                      <span className="lens-mono">{pct(before)}</span>
                      <span className="lens-arrow">→</span>
                      <span className="lens-mono">{pct(after)}</span>
                      {req != null && (
                        <span className={deltaClass(req)}>申请 {fmtDelta(req)}</span>
                      )}
                      {actual != null && (
                        <span className={deltaClass(actual)}>实际 {fmtDelta(Math.round(actual * 100) / 100)}</span>
                      )}
                      {clamped && (
                        <span className="lens-badge lens-badge--dim">已截断到 0~1</span>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

export default TraitView;
