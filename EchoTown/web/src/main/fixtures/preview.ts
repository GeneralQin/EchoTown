import { storyContent, storyNodes, traitSchema } from "../content/story";
import type { MainStoryView, TraitKey } from "../types";

export type PreviewRole = "resident" | "teacher";
export type PreviewTraitMode = "demo" | "partial" | "unknown";

const previewPlayers: Record<PreviewRole, MainStoryView["player"]> = {
  resident: {
    playerId: "preview-player",
    charId: "resident",
    name: "居民",
    role: "居民",
  },
  teacher: {
    playerId: "preview-player",
    charId: "teacher",
    name: "教师",
    role: "教师",
  },
};

const demoBase = { A: 0.5, R: 0.5, T: 0.5, D: 0.5, C: 0.5, E: 0.5 };

// Fixed samples for checking rendering only. They do not depend on the option selected.
const demoChanges: readonly { key: TraitKey; after: number }[] = [
  { key: "A", after: 0.56 },
  { key: "R", after: 0.45 },
  { key: "T", after: 0.58 },
  { key: "D", after: 0.41 },
  { key: "C", after: 0.62 },
];

export function createPreviewView(runNumber: number, role: PreviewRole): MainStoryView {
  return {
    runId: `preview-${runNumber}`,
    revision: 0,
    phase: "main",
    paused: false,
    dataSource: "fixture",
    player: previewPlayers[role],
    node: storyNodes[0] ?? null,
    submission: { status: "idle", selectedOptionId: null, error: null },
    traits: {
      schema: traitSchema,
      base: demoBase,
      current: demoBase,
      changes: [],
      configStatus: "pending",
    },
    content: storyContent,
    branchReady: false,
    connection: "connected",
  };
}

export function acceptPreviewChoice(view: MainStoryView): MainStoryView {
  const node = view.node;
  if (!node || view.submission.status !== "submitting") return view;

  const accepted: MainStoryView = {
    ...view,
    revision: view.revision + 1,
    submission: { ...view.submission, status: "accepted" },
  };
  const sample = demoChanges[node.roundIndex - 1];
  if (!sample) return accepted;

  const traits = view.traits;
  const current = traits.current ?? demoBase;
  return {
    ...accepted,
    traits: {
      ...traits,
      current: { ...current, [sample.key]: sample.after },
      changes: [
        ...traits.changes,
        {
          choiceId: `${view.runId}-${node.nodeId}`,
          nodeId: node.nodeId,
          key: sample.key,
          before: current[sample.key] ?? demoBase[sample.key],
          after: sample.after,
        },
      ],
    },
  };
}

export function advancePreviewStory(view: MainStoryView): MainStoryView {
  if (!view.node || view.submission.status !== "waiting_peer") return view;

  const nextNode = storyNodes[view.node.roundIndex] ?? null;
  return {
    ...view,
    revision: view.revision + 1,
    phase: nextNode ? "main" : "branch",
    node: nextNode,
    submission: { status: "idle", selectedOptionId: null, error: null },
  };
}

export function previewTraits(
  traits: MainStoryView["traits"],
  mode: PreviewTraitMode,
): MainStoryView["traits"] {
  if (mode === "unknown") return { ...traits, base: null, current: null, changes: [] };
  if (mode === "demo") return traits;

  return {
    ...traits,
    base: { A: traits.base?.A ?? demoBase.A, T: traits.base?.T ?? demoBase.T },
    current: { A: traits.current?.A ?? demoBase.A, T: traits.current?.T ?? demoBase.T },
    changes: traits.changes.filter(({ key }) => key === "A" || key === "T"),
  };
}
