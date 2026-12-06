/**
 * ModeBadge：模式与阶段徽标（B 交付组件）
 *
 * 规则（任务书 B v1）：
 * - live 显示“模型决策”，rules 显示“规则备用决策”；replay 未实现，不展示入口。
 * - 台词来源另标（text_source），不与 decision_source 混成一个徽标。
 * - 模型等待（decision_pending）显示“决策中”；暂停、阶段另有徽标。
 * - 模型选行动但台词失败时，可同时显示“模型决策 / 模板台词”。
 */
import type { DecisionPending, ExplanationSource, Mode, Phase, TextSource } from "./types";

export interface ModeBadgeProps {
  mode: Mode;
  phase?: Phase;
  paused?: boolean;
  decisionPending?: DecisionPending | null;
  /** 该条消息/行动的台词来源，独立于 mode */
  textSource?: TextSource | null;
  /** 简短决策说明来源 */
  explanationSource?: ExplanationSource | null;
  /** 显示“模型决策 / 模板台词”组合徽标（decision_source=llm 且 text_source=template） */
  combined?: boolean;
  charName?: (id: string) => string;
}

const phaseLabel: Record<Phase, string> = {
  waiting: "等待玩家",
  main: "主线任务",
  branch: "分任务 · AI 接管",
  finished: "本局结束",
};

const textSourceLabel: Record<TextSource, string> = {
  llm: "模型台词",
  template: "模板台词",
};

const explanationSourceLabel: Record<ExplanationSource, string> = {
  llm: "模型说明",
  template: "规则备用说明",
  llm_from_state: "状态改写说明",
};

export function ModeBadge({
  mode,
  phase,
  paused,
  decisionPending,
  textSource,
  explanationSource,
  combined,
  charName,
}: ModeBadgeProps) {
  const isLive = mode === "live";
  const showCombinedTemplate = combined && isLive && textSource === "template";

  return (
    <span className="lens" style={{ display: "inline-flex", gap: "6px", flexWrap: "wrap", alignItems: "center" }}>
      <span className={`lens-badge ${isLive ? "lens-badge--live" : "lens-badge--rules"}`}>
        {isLive ? "模型决策" : "规则备用决策"}
      </span>
      {showCombinedTemplate && (
        <span className="lens-badge lens-badge--dim">模型决策 / 模板台词</span>
      )}
      {!showCombinedTemplate && textSource && (
        <span className="lens-badge lens-badge--dim">{textSourceLabel[textSource]}</span>
      )}
      {explanationSource && !textSource && (
        <span className="lens-badge lens-badge--dim">{explanationSourceLabel[explanationSource]}</span>
      )}
      {phase && (
        <span
          className={`lens-badge ${phase === "branch" ? "lens-badge--phase-branch" : "lens-badge--dim"}`}
        >
          {phaseLabel[phase]}
        </span>
      )}
      {paused && <span className="lens-badge lens-badge--danger">已暂停</span>}
      {decisionPending && (
        <span className="lens-badge lens-badge--waiting-pulse">
          决策中{decisionPending.char_id ? `（${charName ? charName(decisionPending.char_id) : decisionPending.char_id}）` : ""}…
        </span>
      )}
    </span>
  );
}

export default ModeBadge;
