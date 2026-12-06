// 主线节奏 → 地图上谁在哪、镜头对准哪里、说什么。
// 主线阶段服务端所有角色都停在 square，所以主线里的走动由前端按轮次编排；
// 分任务阶段（branch / finished）才使用服务端下发的 location，见 branchActors。
// 台词只是氛围文案，不是团队确认的正式剧情。归窗口 M 维护。
import type { StageActor, StageCamera, StageLines } from './TownStage'
import { placeOf } from './townPlaces'

export type Beat = 'intro' | 'prologue' | 1 | 2 | 3 | 4 | 5 | 'epilogue'
export interface CastRow { id: string; name: string; mine?: boolean }
export interface StagePlan { actors: StageActor[]; camera: StageCamera; shadow: boolean; lines: StageLines }

type Where = Record<string, string>
const HOME: Where = { mayor: 'hall', guard: 'guard', doctor: 'clinic' }

const PLACES_BY_BEAT: Record<string, Where> = {
  intro: { mayor: 'hall', guard: 'guard', resident: 'plaza', teacher: 'plaza', doctor: 'clinic' },
  prologue: { mayor: 'hall', guard: 'plaza', resident: 'plaza', teacher: 'plaza', doctor: 'clinic' },
  1: { mayor: 'plaza', guard: 'plaza', resident: 'plaza', teacher: 'plaza', doctor: 'plaza' },
  2: { mayor: 'hall', guard: 'road_e', resident: 'road_w', teacher: 'road_w', doctor: 'clinic', elder: 'road_w' },
  3: { mayor: 'hall', guard: 'plaza', resident: 'archive', teacher: 'archive', doctor: 'clinic' },
  4: { mayor: 'archive', guard: 'archive', resident: 'archive', teacher: 'archive', doctor: 'plaza', youth: 'archive' },
  5: { mayor: 'hall', guard: 'guard', resident: 'plaza', teacher: 'plaza', doctor: 'clinic' },
  epilogue: { mayor: 'plaza', guard: 'plaza', resident: 'plaza', teacher: 'plaza', doctor: 'plaza' },
}

const FOCUS: Record<string, StageCamera> = {
  intro: { mode: 'overview' }, prologue: { mode: 'overview' }, 1: { mode: 'focus', place: 'plaza' },
  2: { mode: 'focus', place: 'road_w' }, 3: { mode: 'focus', place: 'archive' }, 4: { mode: 'focus', place: 'archive' },
  5: { mode: 'focus', place: 'bridge' }, epilogue: { mode: 'overview' },
}

const LINES: Record<string, { aid?: string; at?: [number, number]; text: string; delay: number; ms?: number }[]> = {
  prologue: [{ aid: 'mayor', text: '请不要传播未经证实的信息。', delay: 900 }],
  1: [{ aid: 'guard', text: '钟声没响……你听见了吗？', delay: 800, ms: 2400 }, { aid: 'doctor', text: '今晚镇上太安静了。', delay: 3300, ms: 2600 },
    { aid: 'mayor', text: '各位，请回家休息。', delay: 6100, ms: 3600 }],
  2: [{ aid: 'elder', text: '年轻人，先帮我把东西送回商店！', delay: 900 }, { aid: 'guard', text: '东街那边，刚才有人影。', delay: 3400 }],
  3: [{ aid: 'teacher', text: '签名日期是明天？这不对。', delay: 1400 }, { aid: 'resident', text: '电脑里……有一份加密录音。', delay: 3600 }],
  4: [{ aid: 'mayor', text: '这件事，到此为止。', delay: 800 }, { aid: 'youth', text: '我知道他们在隐瞒什么。', delay: 2800 },
    { aid: 'guard', text: '……我只是执行命令。', delay: 4800 }],
  5: [{ at: [240, 236], text: '你已经知道得足够多了。', delay: 2200, ms: 4200 }],
  epilogue: [{ aid: 'doctor', text: '欢迎入住回声镇。', delay: 1000 }],
}

/** 玩家提交选择被确认后，自己角色头顶冒一句短气泡。只渲染氛围，不暗示选了哪一项。 */
const ACK: Record<number, Record<'resident' | 'teacher', string>> = {
  1: { resident: '钟楼那边……好安静。', teacher: '先看看周围的人怎么说。' },
  2: { resident: '风里有股潮湿的味道。', teacher: '时间不多了，走吧。' },
  3: { resident: '这些文件……不太对劲。', teacher: '日期对不上，一定有问题。' },
  4: { resident: '所有人都在看着我。', teacher: '深呼吸，别慌。' },
  5: { resident: '桥下……有什么在动。', teacher: '真相，到底该交给谁？' },
}

export function ackLine(round: number, charId: string): string | null {
  const row = ACK[round]
  if (!row) return null
  return charId === 'teacher' ? row.teacher : row.resident
}

const EXTRA_NAMES: Record<string, string> = { elder: '老人', youth: '年轻居民' }

export function planFor(beat: Beat, cast: readonly CastRow[]): StagePlan {
  const where = PLACES_BY_BEAT[String(beat)] ?? PLACES_BY_BEAT.intro
  const rows = new Map(cast.map((row) => [row.id, row]))
  const actors: StageActor[] = []
  for (const id of ['mayor', 'guard', 'resident', 'teacher', 'doctor']) {
    const row = rows.get(id)
    actors.push({ id, name: row?.name ?? id, place: where[id] ?? HOME[id] ?? 'plaza', mine: row?.mine })
  }
  for (const id of ['elder', 'youth']) {
    actors.push({ id, name: EXTRA_NAMES[id], place: where[id] ?? 'plaza', hidden: !where[id] })
  }
  const lines = LINES[String(beat)] ?? []
  return {
    actors, camera: FOCUS[String(beat)] ?? { mode: 'overview' }, shadow: beat === 5,
    lines: { key: `beat:${beat}`, items: lines },
  }
}

/** 分任务 / 结束阶段：直接用服务端 location。 */
export function branchActors(cast: readonly (CastRow & { location: string | null })[]): StageActor[] {
  const rows: StageActor[] = cast.map((row) => ({ id: row.id, name: row.name, place: placeOf(row.location), mine: row.mine }))
  for (const id of ['elder', 'youth']) rows.push({ id, name: EXTRA_NAMES[id], place: 'plaza', hidden: true })
  return rows
}
