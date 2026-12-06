import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { MainStoryProps, MainStoryView, StoryBeat, StoryNode } from "./types";
import "./main-story.css";

const percent = new Intl.NumberFormat("zh-CN", {
  style: "percent",
  maximumFractionDigits: 1,
});
const optionLetters = ["A", "B", "C", "D"];

function traitPercent(value: number | undefined) {
  return value !== undefined && Number.isFinite(value) && value >= 0 && value <= 1
    ? percent.format(value)
    : "待配置";
}

function StoryCopy({ text }: { text: string }) {
  return (
    <div className="et-main__copy">
      {text.split(/\n\s*\n/).map((paragraph, index) => <p key={index}>{paragraph}</p>)}
    </div>
  );
}

function TraitPanel({ traits, fixture }: {
  traits: MainStoryView["traits"];
  fixture: boolean;
}) {
  const headingId = useId();
  const labels = new Map(traits.schema.map(({ key, label }) => [key, label]));

  return (
    <aside className="et-main__traits" aria-labelledby={headingId}>
      <h2 id={headingId}>角色性格</h2>
      {traits.configStatus === "pending" && (
        <p className="et-main__empty">
          {fixture ? "正式数值待配置。示例百分比和变化仅用于演示。" : "性格数值配置待确认。"}
          {" "}量表两端沿用原文顺序，数值方向待确认。
        </p>
      )}
      <ul className="et-main__trait-list">
        {traits.schema.map(({ key, label, leftPole, rightPole }) => {
          const current = traits.current?.[key];
          const currentLabel = traitPercent(current);

          return (
            <li className="et-main__trait" key={key}>
              <div className="et-main__trait-header">
                <span>{key} · {label}</span>
                <strong className="et-main__trait-value">当前 {currentLabel}</strong>
              </div>
              {currentLabel === "待配置" ? (
                <span className="et-main__meter" data-unknown="true" aria-hidden="true" />
              ) : (
                <progress className="et-main__meter" max={1} value={current} aria-hidden="true" />
              )}
              <p className="et-main__poles">{leftPole} / {rightPole}</p>
              <p className="et-main__base">基础 {traitPercent(traits.base?.[key])}</p>
            </li>
          );
        })}
      </ul>
      <h3>选择带来的变化</h3>
      {traits.changes.length ? (
        <ul className="et-main__changes">
          {traits.changes.map(({ choiceId, nodeId, key, before, after }) => (
            <li key={JSON.stringify([choiceId, nodeId, key])}>
              {key} · {labels.get(key) ?? key} {traitPercent(before)} → {traitPercent(after)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="et-main__empty">暂无已确认的变化。</p>
      )}
    </aside>
  );
}

function RoundProgress({ node }: { node: StoryNode }) {
  return (
    <ol className="et-main__progress" aria-label={`主线进度，第 ${node.roundIndex} 轮，共 ${node.roundTotal} 轮`}>
      {Array.from({ length: node.roundTotal }, (_, index) => {
        const round = index + 1;
        const current = round === node.roundIndex;
        const state = round < node.roundIndex ? "complete" : current ? "current" : "upcoming";
        return <li key={round} data-state={state} aria-current={current ? "step" : undefined}>{round}</li>;
      })}
    </ol>
  );
}

function submissionNotice(status: MainStoryView["submission"]["status"]) {
  switch (status) {
    case "submitting": return "正在提交选择…";
    case "accepted": return "选择已确认。";
    case "waiting_peer": return "选择已确认，等待同伴完成这一轮。";
    default: return null;
  }
}

type Attempt = {
  optionId: string;
  status: "submitting" | "awaiting_view" | "error";
};

function RoundOptions({ node, view, onChoose }: {
  node: StoryNode;
  view: MainStoryView;
  onChoose: MainStoryProps["onChoose"];
}) {
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const inFlight = useRef(false);
  const { submission, paused, connection } = view;
  const confirmed = submission.status === "accepted" || submission.status === "waiting_peer";
  const submitting = !confirmed && (
    submission.status === "submitting"
    || attempt?.status === "submitting"
    || (attempt?.status === "awaiting_view" && submission.status !== "error")
  );
  const failed = !confirmed && !submitting
    && (submission.status === "error" || attempt?.status === "error");
  const disabled = confirmed || submitting || paused || connection !== "connected";
  const retryOptionId = attempt?.optionId ?? submission.selectedOptionId;
  const canRetry = failed && node.options.some(({ optionId }) => optionId === retryOptionId);
  const statusText = failed
    ? submission.error || "提交失败，请重试。"
    : submissionNotice(submitting ? "submitting" : submission.status);

  async function choose(optionId: string) {
    if (disabled || inFlight.current) return;

    inFlight.current = true;
    setAttempt({ optionId, status: "submitting" });
    try {
      await onChoose({ nodeId: node.nodeId, optionId });
      setAttempt({ optionId, status: "awaiting_view" });
    } catch {
      setAttempt({ optionId, status: "error" });
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <>
      <ul className="et-main__options" aria-label="本轮选项" aria-busy={submitting}>
        {node.options.map(({ optionId, label }, index) => {
          const selected = confirmed && submission.selectedOptionId === optionId;
          return (
            <li key={optionId}>
              <button
                className="et-main__option"
                type="button"
                data-selected={selected ? "true" : undefined}
                disabled={disabled}
                onClick={() => void choose(optionId)}
              >
                <span className="et-main__letter">{optionLetters[index]}</span>
                <span className="et-main__option-label">{label}</span>
                {selected && <span className="et-main__selection-mark">已确认</span>}
              </button>
            </li>
          );
        })}
      </ul>
      <div role="status">
        {statusText && (
          <p className="et-main__status" data-tone={failed ? "error" : confirmed ? "success" : undefined}>
            {statusText}
          </p>
        )}
      </div>
      {canRetry && retryOptionId !== null && (
        <button
          className="et-main__action"
          type="button"
          disabled={disabled}
          onClick={() => void choose(retryOptionId)}
        >
          重试提交
        </button>
      )}
    </>
  );
}

type ReadingPage = "intro" | "prologue" | "choices";

/** 阅读页 → 地图节奏。undefined 表示「等节点同步，沿用上一拍」，null 表示不在阅读主线。 */
function beatOf(page: string, node: StoryNode | null): StoryBeat | null | undefined {
  switch (page) {
    case "intro":
    case "prologue":
    case "epilogue":
      return page;
    case "choices":
      return node && node.roundIndex >= 1 && node.roundIndex <= 5 ? (node.roundIndex as 1 | 2 | 3 | 4 | 5) : undefined;
    default:
      return null;
  }
}

function TraitDrawer({ traits, fixture, onClose }: {
  traits: MainStoryView["traits"];
  fixture: boolean;
  onClose?: () => void;
}) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => { close.current?.focus({ preventScroll: true }); }, []);
  return (
    <div
      className="et-main__drawer"
      role="dialog"
      aria-label="角色性格面板"
      onKeyDown={(event) => { if (event.key === "Escape") onClose?.(); }}
    >
      <button ref={close} className="et-main__drawer-close" type="button" onClick={onClose}>
        关闭角色性格
      </button>
      <TraitPanel traits={traits} fixture={fixture} />
    </div>
  );
}

function MainStoryRun({ view, onChoose, onViewBranch, onBeat, variant = "page", traitsOpen = false, onTraitsClose }: MainStoryProps) {
  const [reading, setReading] = useState<ReadingPage>("intro");
  const [epilogueRead, setEpilogueRead] = useState(false);
  const [folded, setFolded] = useState(false);
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const previousPage = useRef<string | null>(null);
  const beatCallback = useRef(onBeat);
  beatCallback.current = onBeat;
  const { phase, connection, paused } = view;
  // Older servers deliver the round and its options separately. Keep the last confirmed
  // page visible but locked while the new options travel over the network.
  const [lastRound, setLastRound] = useState<MainStoryView | null>(null);
  useEffect(() => {
    if (view.node) setLastRound(view);
  }, [view.node?.nodeId, view.submission.selectedOptionId, view.submission.status, view.player.charId]);
  const previous = !view.node && lastRound?.player.charId === view.player.charId ? lastRound : null;
  const node = view.node ?? previous?.node ?? null;
  const cinema = variant === "cinema";
  const fixture = view.dataSource === "fixture";
  const branchReady = view.branchReady === true;
  const page = phase === "main" ? reading
    : (phase === "branch" || phase === "finished") && !epilogueRead ? "epilogue"
    : phase;
  const pageKey = page === "choices" ? `choices:${node?.nodeId ?? ""}` : page;
  const beat = beatOf(page, node);

  useEffect(() => {
    if (previousPage.current !== null && previousPage.current !== pageKey) {
      heading.current?.focus({ preventScroll: true });
      heading.current?.scrollIntoView({ block: "nearest" });
    }
    previousPage.current = pageKey;
    setFolded(false);
  }, [pageKey]);

  useEffect(() => {
    if (beat !== undefined) beatCallback.current?.(beat);
  }, [beat]);

  let title: string;
  // copy：可滚动的叙事正文；foot：始终可见的按钮、选项与提示（影院版里固定在对话框底部）。
  let copy: ReactNode = null;
  let foot: ReactNode = null;
  switch (page) {
    case "waiting":
      title = "等待开场";
      copy = <p className="et-main__status">两位玩家都准备好后，主线将同时开始。</p>;
      break;
    case "intro":
      title = "引入";
      copy = <StoryCopy text={view.content.intro} />;
      foot = (
        <button className="et-main__action" type="button" onClick={() => setReading("prologue")}>
          阅读序章
        </button>
      );
      break;
    case "prologue":
      title = "序章";
      copy = <StoryCopy text={view.content.prologue} />;
      foot = (
        <>
          <p className="et-main__status">请选择符合你性格的做法。</p>
          <button className="et-main__action" type="button" onClick={() => setReading("choices")}>
            查看本轮选择
          </button>
        </>
      );
      break;
    case "choices":
      title = node?.title ?? "等待主线同步";
      if (node) {
        copy = <StoryCopy text={node.prompt} />;
        foot = (
          <RoundOptions
            key={JSON.stringify([view.player.playerId, node.nodeId])}
            node={node}
            view={previous ? { ...view, submission: { ...previous.submission, status: "accepted" } } : view}
            onChoose={onChoose}
          />
        );
      } else {
        copy = (
          <p className="et-main__status" role="status">
            {submissionNotice(view.submission.status) ?? "正在等待当前节点。"}
          </p>
        );
      }
      break;
    case "epilogue":
      title = "尾声";
      copy = <StoryCopy text={view.content.epilogue} />;
      foot = (
        <button className="et-main__action" type="button" onClick={() => setEpilogueRead(true)}>
          继续
        </button>
      );
      break;
    case "branch":
      title = "主线完成";
      copy = (
        <p className="et-main__status" data-tone={branchReady ? "success" : "warning"}>
          {branchReady ? "分任务已就绪。玩家角色已转为托管，接下来可以观察角色行动。" : "分任务待接入。"}
        </p>
      );
      if (branchReady && onViewBranch) {
        foot = (
          <button className="et-main__action" type="button" onClick={onViewBranch}>
            进入观察
          </button>
        );
      }
      break;
    default:
      title = "本局已结束";
      copy = <p className="et-main__status">本局主线选择与性格记录仍可查看。</p>;
  }

  const notices = (
    <div className="et-main__session-status" role="status">
      {paused && <p className="et-main__status" data-tone="warning">本局已暂停。</p>}
      {connection === "reconnecting" && (
        <p className="et-main__status" data-tone="warning">正在重新连接，恢复后可以继续提交。</p>
      )}
      {connection === "disconnected" && (
        <p className="et-main__status" data-tone="error">连接已断开，当前无法提交选择。</p>
      )}
    </div>
  );

  if (cinema) {
    return (
      <section className="et-main et-main--cinema" aria-label="EchoTown 主线">
        {notices}
        <article className="et-cine" aria-labelledby={headingId} data-folded={folded ? "true" : undefined}>
          <header className="et-cine__head">
            <span className="et-cine__speaker">
              {view.player.name}{view.player.role === view.player.name ? "" : ` · ${view.player.role}`}
              {fixture && <em className="et-main__badge" data-source="fixture">演示数据</em>}
            </span>
            {page === "choices" && node && <RoundProgress node={node} />}
            <button className="et-cine__fold" type="button" aria-expanded={!folded} onClick={() => setFolded(!folded)}>
              {folded ? "展开对话" : "收起对话"}
            </button>
          </header>
          <h2 className="et-main__heading" id={headingId} ref={heading} tabIndex={-1}>{title}</h2>
          <div className="et-cine__body" hidden={folded}>
            <div className="et-cine__scroll" key={pageKey} tabIndex={0} aria-label="剧情正文">{copy}</div>
            {foot && <div className="et-cine__foot">{foot}</div>}
          </div>
        </article>
        {traitsOpen && <TraitDrawer traits={view.traits} fixture={fixture} onClose={onTraitsClose} />}
      </section>
    );
  }

  return (
    <section className="et-main" aria-label="EchoTown 主线">
      <div className="et-main__frame">
        <header className="et-main__masthead">
          <p className="et-main__brand">
            <span className="et-main__clock" aria-hidden="true" />
            回声小镇
          </p>
          <div className="et-main__meta">
            <span className="et-main__player">
              {view.player.name}{view.player.role === view.player.name ? "" : ` · ${view.player.role}`}
            </span>
            <span className="et-main__badge" data-source={view.dataSource}>
              {fixture ? "演示数据" : "服务端数据"}
            </span>
          </div>
        </header>
        {notices}
        <div className="et-main__grid">
          <article className="et-main__panel" aria-labelledby={headingId}>
            {page === "choices" && node && <RoundProgress node={node} />}
            <h2 className="et-main__heading" id={headingId} ref={heading} tabIndex={-1}>{title}</h2>
            {copy}
            {foot}
          </article>
          <TraitPanel traits={view.traits} fixture={fixture} />
        </div>
      </div>
    </section>
  );
}

export function MainStory(props: MainStoryProps) {
  return <MainStoryRun key={props.view.runId} {...props} />;
}
