export type TraitKey = "A" | "R" | "T" | "D" | "C" | "E";

export interface TraitDefinition {
  key: TraitKey;
  label: string;
  leftPole: string;
  rightPole: string;
}

export interface StoryOption {
  optionId: string;
  label: string;
}

export interface StoryNode {
  nodeId: string;
  roundIndex: number;
  roundTotal: number;
  title: string;
  prompt: string;
  options: StoryOption[];
}

export interface StoryChoice {
  nodeId: string;
  optionId: string;
}

export interface TraitChange {
  choiceId: string;
  nodeId: string;
  key: TraitKey;
  before: number;
  after: number;
}

export interface MainStoryView {
  runId: string;
  revision: number;
  phase: "waiting" | "main" | "branch" | "finished";
  paused: boolean;
  dataSource: "server" | "fixture";
  player: {
    playerId: string;
    charId: string;
    name: string;
    role: string;
  };
  node: StoryNode | null;
  submission: {
    status: "idle" | "submitting" | "accepted" | "waiting_peer" | "error";
    selectedOptionId: string | null;
    error: string | null;
  };
  traits: {
    schema: TraitDefinition[];
    base: Partial<Record<TraitKey, number>> | null;
    current: Partial<Record<TraitKey, number>> | null;
    changes: TraitChange[];
    configStatus: "pending" | "confirmed";
  };
  content: {
    intro: string;
    prologue: string;
    epilogue: string;
  };
  branchReady: boolean;
  connection: "connected" | "reconnecting" | "disconnected";
}

/** 主线阅读节奏：引入、序章、五轮选择、尾声。窗口 G 用它给地图选站位与镜头。 */
export type StoryBeat = "intro" | "prologue" | 1 | 2 | 3 | 4 | 5 | "epilogue";

export interface MainStoryProps {
  view: MainStoryView;
  onChoose: (choice: StoryChoice) => Promise<void>;
  onViewBranch?: () => void;
  /** 阅读页或轮次变化时回调。null 表示当前不在阅读主线（等待开场、主线完成、本局结束）。 */
  onBeat?: (beat: StoryBeat | null) => void;
  /** page（默认）：整页版，性格栏常驻右侧，开发预览使用。cinema：压在地图下方的影院式对话框，性格栏改成抽屉。 */
  variant?: "page" | "cinema";
  /** 仅 cinema：性格抽屉是否展开（受控，默认收起）。 */
  traitsOpen?: boolean;
  /** 仅 cinema：抽屉内点关闭时回调。 */
  onTraitsClose?: () => void;
}
