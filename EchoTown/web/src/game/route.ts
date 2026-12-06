// 在道路图上找最短路（Dijkstra）。
import { EDGES, NODES, PLACES, SLOT } from './townPlaces'
import type { Pt } from './townPlaces'

const adjacency = new Map<string, string[]>()
for (const [a, b] of EDGES) {
  adjacency.set(a, [...(adjacency.get(a) ?? []), b])
  adjacency.set(b, [...(adjacency.get(b) ?? []), a])
}

const dist = (a: Pt, b: Pt) => Math.hypot(a[0] - b[0], a[1] - b[1])

export function nearestNode(p: Pt) {
  let best = 'HUB'
  let bestD = Infinity
  for (const [id, pt] of Object.entries(NODES)) {
    const d = dist(p, pt)
    if (d < bestD) { bestD = d; best = id }
  }
  return best
}

function shortest(from: string, to: string): string[] {
  const d = new Map<string, number>([[from, 0]])
  const prev = new Map<string, string>()
  const open = new Set<string>([from])
  while (open.size) {
    let cur = ''
    let curD = Infinity
    for (const id of open) if ((d.get(id) ?? Infinity) < curD) { cur = id; curD = d.get(id)! }
    open.delete(cur)
    if (cur === to) break
    for (const next of adjacency.get(cur) ?? []) {
      const nd = curD + dist(NODES[cur], NODES[next])
      if (nd < (d.get(next) ?? Infinity)) { d.set(next, nd); prev.set(next, cur); open.add(next) }
    }
  }
  const out = [to]
  while (out[0] !== from && prev.has(out[0])) out.unshift(prev.get(out[0])!)
  return out
}

export const slotFor = (spriteId: string): Pt => SLOT[spriteId] ?? [0, 0]

/** 终点（含个人站位偏移） */
export function destination(place: string, spriteId: string): Pt {
  const def = PLACES[place]
  const node = NODES[def?.node ?? 'PLZ']
  const [dx, dy] = slotFor(spriteId)
  const k = def?.spread ?? 1
  const [bx, by] = def?.bias ?? [0, 0]
  return [node[0] + dx * k + bx, node[1] + dy * k + by]
}

/** 从当前位置走到某地点的折线路径。第一个点是离当前位置最近的路网节点，调用方不要丢掉它，否则站在路边的角色会斜穿建筑。 */
export function routeTo(from: Pt, place: string, spriteId: string): Pt[] {
  const target = PLACES[place]?.node ?? 'PLZ'
  const ids = shortest(nearestNode(from), target)
  return [...ids.map((id) => NODES[id] as Pt), destination(place, spriteId)]
}
