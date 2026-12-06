/**
 * LensWorkspace：透视镜组合面板（B → C，接口契约 I7）
 *
 * C 直接把契约 JSON 传入即可渲染全部透视镜内容：
 *   <LensWorkspace
 *     snapshot={ws 推送的 Snapshot}
 *     lenses={{ c1: LensView, c2: LensView, ... }}   // A 提供 / HTTP 查询
 *     chain={ChainView}                              // 可选：当前查看的事实
 *     events={log(since_seq)}                        // 同局增量日志
 *     traitSchema={scenario.trait_schema}            // 属性名从这里取，不代定
 *   />
 *
 * B 不自行发模型请求、不计算角色状态、不决定角色行为；只渲染引擎数据。
 * 五个角色可切换（G2 验收：切换均准确）。
 * run_id 变化时以 currentRunId 为准拒绝旧局数据（重置后旧数据不可闪回）。
 */
import { useEffect, useMemo, useState } from "react";
import type {
  ChainView as ChainViewData,
  CharNameMap,
  EventRecord,
  LensView,
  Snapshot,
  TraitSchemaItem,
} from "./types";
import { ModeBadge } from "./ModeBadge";
import { TraitView } from "./TraitView";
import { LensPanel } from "./LensPanel";
import { ChainView } from "./ChainView";
import { LogBar } from "./LogBar";

export interface LensWorkspaceProps {
  snapshot: Snapshot | null;
  /** char_id → LensView（A 提供；主线/分任务均可查询） */
  lenses: Record<string, LensView>;
  /** 观众传播链（可选） */
  chain?: ChainViewData | null;
  /** 同局日志 */
  events?: EventRecord[];
  /** 属性维度配置（TraitSchema），属性名从这里取 */
  traitSchema?: TraitSchemaItem[];
  /** 初始选中角色 */
  initialCharId?: string;
}

export function LensWorkspace({
  snapshot,
  lenses,
  chain,
  events = [],
  traitSchema,
  initialCharId,
}: LensWorkspaceProps) {
  const charIds = useMemo(() => Object.keys(lenses), [lenses]);
  const [selected, setSelected] = useState<string>(initialCharId ?? charIds[0] ?? "");

  // 角色列表变化时保持选中有效
  useEffect(() => {
    if (charIds.length > 0 && !charIds.includes(selected)) {
      setSelected(charIds[0]);
    }
  }, [charIds, selected]);

  const runId = snapshot?.run_id ?? null;

  const charNames: CharNameMap = useMemo(() => {
    const m: CharNameMap = {};
    for (const [id, l] of Object.entries(lenses)) m[id] = l.char?.name ?? id;
    if (snapshot) {
      for (const c of snapshot.characters ?? []) m[c.char_id] = c.name;
    }
    return m;
  }, [lenses, snapshot]);

  const lens = lenses[selected];
  const pendingChar = snapshot?.decision_pending?.char_id;

  return (
    <div className="lens">
      {/* 顶部状态条：阶段 / 模式 / 暂停 / 决策中 —— 由 C 提供的 Snapshot 驱动 */}
      <div className="lens-panel">
        <div className="lens-section-title">
          <h3>AI 透视镜</h3>
          {snapshot ? (
            <ModeBadge
              mode={snapshot.mode}
              phase={snapshot.phase}
              paused={snapshot.paused}
              decisionPending={snapshot.decision_pending}
              charName={(id) => charNames[id] ?? id}
            />
          ) : (
            <span className="lens-badge lens-badge--dim">等待 Snapshot</span>
          )}
        </div>
        {snapshot && (
          <p className="lens-dim-text lens-small">
            本局 {snapshot.run_id.slice(0, 8)}… · revision {snapshot.revision} · tick {snapshot.tick}
            {pendingChar ? ` · ${charNames[pendingChar] ?? pendingChar} 决策中` : ""}
          </p>
        )}
      </div>

      {/* 角色切换 */}
      <div className="lens-tabs" style={{ margin: "10px 0" }}>
        {charIds.map((id) => (
          <button
            key={id}
            type="button"
            className={`lens-tab ${id === selected ? "lens-tab--active" : ""}`}
            onClick={() => setSelected(id)}
          >
            {charNames[id] ?? id}
            {snapshot?.decision_pending?.char_id === id ? " ⟳" : ""}
            {lenses[id]?.char?.controller === "ai" && snapshot?.phase === "branch" ? "（AI）" : ""}
          </button>
        ))}
      </div>

      {lens ? (
        <>
          <TraitView
            char={lens.char}
            traitChanges={lens.trait_changes}
            traitSchema={traitSchema}
            ownChoices={lens.own_choices}
            phase={snapshot?.phase ?? lens.phase}
          />
          <div style={{ height: 10 }} />
          <LensPanel
            lens={lens}
            currentRunId={runId ?? undefined}
            traitSchema={traitSchema}
            charNames={charNames}
          />
        </>
      ) : (
        <div className="lens-empty">未提供任何角色的透视镜数据。</div>
      )}

      {chain && (
        <>
          <div style={{ height: 10 }} />
          <ChainView chain={chain} charNames={charNames} currentRunId={runId ?? undefined} />
        </>
      )}

      <div style={{ height: 10 }} />
      <LogBar
        events={events}
        currentRunId={runId ?? undefined}
        charIds={charIds}
        charNames={charNames}
      />
    </div>
  );
}

export default LensWorkspace;
