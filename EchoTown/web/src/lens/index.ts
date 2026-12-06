/**
 * web/src/lens/index.ts —— B 透视镜统一组件入口（任务书 B v1）
 *
 * 接收契约数据（接口契约 I7：B → C，React 组件入口，直接使用契约 JSON）。
 * 不自行发模型请求、不计算角色策略、不决定角色行为。
 *
 * C 整合示例：
 *   import { LensWorkspace } from "./lens";
 *   <LensWorkspace snapshot={snapshot} lenses={lenses} chain={chain} events={events} traitSchema={schema} />
 *
 * 单独使用各面板也可以：
 *   import { TraitView, LensPanel, DecisionView, ChainView, LogBar, ModeBadge } from "./lens";
 */

// 类型与数据契约结构
export * from "./types";

// 组件
export { ModeBadge } from "./ModeBadge";
export { TraitView } from "./TraitView";
export { LensPanel } from "./LensPanel";
export { DecisionView } from "./DecisionView";
export { ChainView } from "./ChainView";
export { LogBar } from "./LogBar";
export { LensWorkspace } from "./LensWorkspace";

// 样式（整合方可选择自行引入）
import "./lens.css";
