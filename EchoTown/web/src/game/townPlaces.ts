// 小镇布局数据（原生分辨率 480x288 像素）。
// 地点 id 对应 content/mainline.json 的 locations，另有几处只做氛围的建筑。
export const MAP_W = 480
export const MAP_H = 288
export type Pt = [number, number]

/** 道路图节点：角色沿这些节点之间的路走，不会穿墙。 */
export const NODES: Record<string, Pt> = {
  W0: [36, 208], W1: [68, 208], W2: [102, 208], W3: [135, 208],
  HUB: [240, 208], E1: [300, 208], E2: [359, 208], E3: [390, 208], E4: [420, 208],
  PLZ: [240, 186], S: [240, 262],
  guard: [36, 201], archive: [68, 119], shop: [135, 200], hall: [240, 113], clinic: [359, 200], school: [420, 119],
}

export const EDGES: [string, string][] = [
  ['W0', 'W1'], ['W1', 'W2'], ['W2', 'W3'], ['W3', 'HUB'], ['HUB', 'E1'], ['E1', 'E2'], ['E2', 'E3'], ['E3', 'E4'],
  ['W0', 'guard'], ['W1', 'archive'], ['W3', 'shop'], ['HUB', 'PLZ'], ['PLZ', 'hall'], ['E2', 'clinic'], ['E4', 'school'], ['HUB', 'S'],
]

/** spread：站位横纵偏移的缩放（桥面窄）；bias：整体平移（岗亭让守卫站到门前） */
export interface PlaceDef { label: string; node: string; spread?: number; bias?: Pt }

/** 舞台地点 → 路网节点 */
export const PLACES: Record<string, PlaceDef> = {
  plaza: { label: '钟楼广场', node: 'PLZ' },
  hall: { label: '镇政府', node: 'hall' },
  archive: { label: '旧档案馆', node: 'archive' },
  shop: { label: '杂货铺', node: 'shop' },
  clinic: { label: '诊所', node: 'clinic' },
  school: { label: '学校', node: 'school' },
  guard: { label: '镇口岗亭', node: 'guard', bias: [20, 0] },
  road_w: { label: '西街', node: 'W2' },
  road_e: { label: '东街', node: 'E1' },
  bridge: { label: '石桥', node: 'S', spread: 0.35 },
}

/** 地图上的名牌（仅真实建筑） */
export const TAGS: { place: string; at: Pt }[] = [
  { place: 'hall', at: [240, 58] }, { place: 'archive', at: [68, 54] }, { place: 'school', at: [420, 44] },
  { place: 'shop', at: [128, 140] }, { place: 'clinic', at: [359, 140] }, { place: 'guard', at: [34, 156] },
]

/** 每个角色固定的站位偏移，保证同一地点多人时不重叠 */
export const SLOT: Record<string, Pt> = {
  mayor: [1, 2], guard: [-22, 1], resident: [-13, 9], teacher: [13, 9], doctor: [24, 0], elder: [-32, 7], youth: [32, 7],
}

/** 引擎地点 id → 舞台地点 */
const ALIAS: Record<string, string> = {
  square: 'plaza', plaza: 'plaza', clocktower: 'plaza', clock_tower: 'plaza',
  archive: 'archive', archives: 'archive', town_hall: 'hall', gate: 'guard', guard_post: 'guard',
  clinic: 'clinic', school: 'school', shop: 'shop',
}
export const placeOf = (locationId: string | null | undefined) => ALIAS[locationId ?? ''] ?? 'plaza'

export const LAMPS: Pt[] = [
  [52, 196], [100, 224], [180, 194], [300, 224], [398, 194], [212, 150], [268, 150],
  [212, 238], [268, 238], [440, 224], [226, 120], [254, 120],
]

/** 钟楼表盘 */
export const CLOCK = { x: 240, y: 32, r: 10 }
/** 可点击的彩蛋区域（地图坐标） */
export const BOARD = { x: 194, y: 166, w: 24, h: 24 }
export const TOWER = { x: 222, y: 2, w: 36, h: 66 }
export const CAT: Pt = [92, 124]
export const SHADOW_AT: Pt = [240, 270]
