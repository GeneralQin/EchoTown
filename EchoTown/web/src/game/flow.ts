// 三个并行窗口共用的接口约定。只允许新增可选字段，不允许改名或删字段。
// 窗口 T（标题与选角）实现 TitleScreen / CharacterSelect，窗口 G（游戏页与整合）在 App.tsx 中挂载。
export type Screen = 'title' | 'select' | 'game'
export type LinkState = 'connected' | 'reconnecting' | 'disconnected'

export interface TitleScreenProps {
  /** 点「开始游戏」 */
  onStart: () => void
  /** 服务连接状态，仅作小提示，不阻止点击 */
  connection?: LinkState
}

export interface CharacterSelectProps {
  /** 服务端 player_character_ids，只有这些角色可选，其余五个角色里的剩余者只展示、禁选 */
  selectableIds: readonly string[]
  /** 已被占用的座位：char_id → 'me' 或 'other' */
  seatOwner: Readonly<Record<string, 'me' | 'other'>>
  readyCount: number
  requiredPlayers: number
  meReady: boolean
  /** 请求进行中，或未连接、已暂停：按钮全部禁用 */
  busy: boolean
  connection: LinkState
  error?: string
  onPick: (charId: string) => void
  onReady: () => void
  onBack: () => void
  /** 可选：取消已选角色（释放座位，仅 waiting 阶段有效） */
  onLeave?: () => void
}

/** 舞台地点 id（townPlaces.ts 的 PLACES）：plaza hall archive shop clinic school guard road_w road_e bridge */
/** 精灵 id（sprites.ts）：mayor guard resident teacher doctor elder youth */
