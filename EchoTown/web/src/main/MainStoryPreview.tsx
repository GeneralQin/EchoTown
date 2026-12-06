import { useEffect, useRef, useState } from "react";
import { MainStory } from "./MainStory";
import {
  acceptPreviewChoice,
  advancePreviewStory,
  createPreviewView,
  previewTraits,
} from "./fixtures/preview";
import type { PreviewRole, PreviewTraitMode } from "./fixtures/preview";
import type { MainStoryView, StoryChoice } from "./types";

interface PreviewSubmission {
  resolve: () => void;
  reject: (error: Error) => void;
}

const stepLabels = {
  submitting: "模拟确认提交",
  accepted: "模拟等待同伴",
  waiting_peer: "模拟同伴作答",
};

const previewFailureMessage = "模拟提交失败，请重新提交本轮选择。";

export function MainStoryPreview() {
  const runNumber = useRef(1);
  const pending = useRef<PreviewSubmission | null>(null);
  const [view, setView] = useState(() => createPreviewView(1, "resident"));
  const [traitMode, setTraitMode] = useState<PreviewTraitMode>("demo");
  const [failNext, setFailNext] = useState(false);
  const [openedBranch, setOpenedBranch] = useState(false);

  useEffect(() => () => {
    pending.current?.resolve();
    pending.current = null;
  }, []);

  function reset(role: PreviewRole) {
    pending.current?.resolve();
    pending.current = null;
    runNumber.current += 1;
    setView(createPreviewView(runNumber.current, role));
    setTraitMode("demo");
    setFailNext(false);
    setOpenedBranch(false);
  }

  function choose({ nodeId, optionId }: StoryChoice): Promise<void> {
    const canChoose = view.phase === "main" && !view.paused && view.connection === "connected"
      && (view.submission.status === "idle" || view.submission.status === "error");
    const node = view.node;
    const validOption = node?.nodeId === nodeId && node.options.some((option) => option.optionId === optionId);
    if (!canChoose || !validOption || pending.current) {
      return Promise.reject(new Error("当前演示状态无法提交此选项。"));
    }

    return new Promise<void>((resolve, reject) => {
      pending.current = { resolve, reject };
      setView((current) => ({
        ...current,
        submission: { status: "submitting", selectedOptionId: optionId, error: null },
      }));
    });
  }

  function step() {
    if (view.paused || view.connection !== "connected") return;

    switch (view.submission.status) {
      case "submitting": {
        const request = pending.current;
        if (!request) return;
        pending.current = null;
        if (failNext) {
          setFailNext(false);
          setView((current) => ({
            ...current,
            submission: { ...current.submission, status: "error", error: previewFailureMessage },
          }));
          request.reject(new Error(previewFailureMessage));
          return;
        }
        setView(acceptPreviewChoice);
        request.resolve();
        return;
      }
      case "accepted":
        setView((current) => ({
          ...current,
          revision: current.revision + 1,
          submission: { ...current.submission, status: "waiting_peer" },
        }));
        return;
      case "waiting_peer":
        setView(advancePreviewStory);
        return;
    }
  }

  const { status } = view.submission;
  const stepLabel = status === "idle" || status === "error" ? null : stepLabels[status];
  const role = view.player.charId === "teacher" ? "teacher" : "resident";
  return (
    <div className="et-main-preview">
      <details className="et-main-preview__controls" open>
        <summary>演示控制</summary>
        <div className="et-main-preview__tools">
          <label>
            玩家角色
            <select value={role} onChange={(event) => reset(event.currentTarget.value as PreviewRole)}>
              <option value="resident">居民</option>
              <option value="teacher">教师</option>
            </select>
          </label>
          <label>
            连接状态
            <select
              value={view.connection}
              onChange={(event) => {
                const connection = event.currentTarget.value as MainStoryView["connection"];
                setView((current) => ({ ...current, connection }));
              }}
            >
              <option value="connected">已连接</option>
              <option value="reconnecting">正在重连</option>
              <option value="disconnected">已断开</option>
            </select>
          </label>
          <label>
            属性状态
            <select
              value={traitMode}
              onChange={(event) => setTraitMode(event.currentTarget.value as PreviewTraitMode)}
            >
              <option value="demo">演示数值</option>
              <option value="partial">部分待配置</option>
              <option value="unknown">全部待配置</option>
            </select>
          </label>
          <label>
            <input
              type="checkbox"
              checked={view.paused}
              onChange={(event) => {
                const paused = event.currentTarget.checked;
                setView((current) => ({ ...current, paused, revision: current.revision + 1 }));
              }}
            />
            暂停演示
          </label>
          <label>
            <input
              type="checkbox"
              checked={failNext}
              onChange={(event) => setFailNext(event.currentTarget.checked)}
            />
            下次提交模拟失败
          </label>
          <label>
            <input
              type="checkbox"
              checked={view.branchReady}
              onChange={(event) => {
                const branchReady = event.currentTarget.checked;
                setView((current) => ({ ...current, branchReady, revision: current.revision + 1 }));
                setOpenedBranch(false);
              }}
            />
            模拟分任务就绪
          </label>
          {stepLabel && (
            <button type="button" disabled={view.paused || view.connection !== "connected"} onClick={step}>
              {stepLabel}
            </button>
          )}
          <button type="button" onClick={() => reset(role)}>重置演示</button>
        </div>
      </details>
      {openedBranch && (
        <p className="et-main-preview__notice" role="status">已触发观察入口的演示回调。</p>
      )}
      <MainStory
        view={{ ...view, traits: previewTraits(view.traits, traitMode) }}
        onChoose={choose}
        onViewBranch={() => setOpenedBranch(true)}
      />
    </div>
  );
}
