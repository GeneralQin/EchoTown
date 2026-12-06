/**
 * LogBar：统一日志条（B 交付组件）
 *
 * 展示（任务书 B v1）：
 * - phase_change、player_choice、trait_change、decision、action、message、correction、llm_fallback 等事件。
 * - 可按角色过滤：扫描事件 payload 中出现的 char_id / actor / holder / player 等 id。
 * - run_id 与当前局不一致的事件不展示（重置后旧局事件不可闪回）。
 */
import { useMemo, useState } from "react";
import type { CharNameMap, EventRecord, EventType } from "./types";

export interface LogBarProps {
  events: EventRecord[];
  currentRunId?: string;
  charIds?: string[];
  charNames?: CharNameMap;
  /** 最大显示条数，默认 200 */
  limit?: number;
}

const typeLabel: Record<EventType, string> = {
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

const ALL = "__all__";

/** 递归扫描 payload 中的字符串值是否包含指定 id */
function payloadTouches(value: unknown, id: string): boolean {
  if (typeof value === "string") return value === id;
  if (Array.isArray(value)) return value.some((v) => payloadTouches(v, id));
  if (value && typeof value === "object") {
    return Object.values(value as Record<string, unknown>).some((v) => payloadTouches(v, id));
  }
  return false;
}

function summarize(e: EventRecord): string {
  const p = e.payload ?? {};
  const parts: string[] = [];
  const push = (label: string, v: unknown) => {
    if (v != null) parts.push(`${label}: ${String(v)}`);
  };
  push("op", p.operation);
  push("before→after", typeof p.before === "string" && typeof p.after === "string" ? `${p.before}→${p.after}` : null);
  push("char", p.char_id);
  push("actor", p.actor);
  push("holder", p.holder);
  push("player", p.player_id);
  push("node", p.node_id);
  push("option", p.option_id);
  push("msg", p.msg_id);
  push("decision", p.decision_id);
  push("action", p.action_id);
  push("reason", p.reason);
  return parts.join(" · ") || JSON.stringify(p).slice(0, 140);
}

export function LogBar({ events, currentRunId, charIds, charNames, limit = 200 }: LogBarProps) {
  const [charFilter, setCharFilter] = useState<string>(ALL);
  const [typeFilter, setTypeFilter] = useState<string>(ALL);
  const [showAllRuns, setShowAllRuns] = useState(false);

  const cn = (id: string) => charNames?.[id] ?? id;

  const filtered = useMemo(() => {
    let list = events;
    if (!showAllRuns && currentRunId != null) {
      list = list.filter((e) => e.run_id === currentRunId); // 旧局事件不可闪回
    }
    if (charFilter !== ALL) {
      list = list.filter((e) => payloadTouches(e.payload, charFilter));
    }
    if (typeFilter !== ALL) {
      list = list.filter((e) => e.type === typeFilter);
    }
    return list.slice(-limit).reverse();
  }, [events, currentRunId, charFilter, typeFilter, showAllRuns, limit]);

  const types = useMemo(
    () => Array.from(new Set(events.map((e) => e.type))),
    [events]
  );
  const oldCount =
    currentRunId != null ? events.filter((e) => e.run_id !== currentRunId).length : 0;

  return (
    <div className="lens">
      <div className="lens-panel">
        <div className="lens-section-title">
          <h4>运行日志</h4>
          <span className="lens-sub">
            {filtered.length} 条{oldCount > 0 && showAllRuns ? `（含旧局 ${oldCount} 条）` : ""}
          </span>
        </div>
        <div className="lens-log-filters">
          <label className="lens-small">
            角色：
            <select value={charFilter} onChange={(e) => setCharFilter(e.target.value)}>
              <option value={ALL}>全部</option>
              {(charIds ?? []).map((id) => (
                <option key={id} value={id}>
                  {cn(id)}
                </option>
              ))}
            </select>
          </label>
          <label className="lens-small">
            类型：
            <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
              <option value={ALL}>全部</option>
              {types.map((t) => (
                <option key={t} value={t}>
                  {typeLabel[t] ?? t}
                </option>
              ))}
            </select>
          </label>
          {oldCount > 0 && (
            <label className="lens-small lens-dim-text">
              <input
                type="checkbox"
                checked={showAllRuns}
                onChange={(e) => setShowAllRuns(e.target.checked)}
              />{" "}
              显示旧局事件（{oldCount} 条，默认隐藏）
            </label>
          )}
        </div>

        <div className="lens-log-scroll">
          <table className="lens-log-table">
            <thead>
              <tr>
                <th>seq</th>
                <th>tick</th>
                <th>类型</th>
                <th>阶段</th>
                <th>来源</th>
                <th>内容</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((e) => (
                <tr key={`${e.run_id}-${e.seq}`}>
                  <td className="lens-mono">{e.seq}</td>
                  <td className="lens-mono">{e.tick}</td>
                  <td>
                    <span className="lens-badge lens-badge--dim">{typeLabel[e.type] ?? e.type}</span>
                  </td>
                  <td className="lens-dim-text">
                    {e.phase === "main" ? "主线" : e.phase === "branch" ? "分任务" : e.phase === "waiting" ? "等待" : "结束"}
                  </td>
                  <td>
                    {e.llm_used ? (
                      <span className="lens-badge lens-badge--live">模型</span>
                    ) : e.mode === "live" ? (
                      <span className="lens-badge lens-badge--dim">规则</span>
                    ) : (
                      <span className="lens-badge lens-badge--rules">规则</span>
                    )}
                  </td>
                  <td className="lens-small">{summarize(e)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {filtered.length === 0 && <div className="lens-empty">没有符合条件的事件。</div>}
        </div>
        <p className="lens-dim-text lens-small">
          “模型”表示该事件载荷实际使用了模型输出；只发过请求而失败的不标模型（失败另记模型降级事件）。
        </p>
      </div>
    </div>
  );
}

export default LogBar;
