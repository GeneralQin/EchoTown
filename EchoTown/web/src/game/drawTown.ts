// 小镇静态底图：480x288 原生像素，一次绘制后缓存。程序化绘制，无外部素材。
import { MAP_H, MAP_W, LAMPS, BOARD, CLOCK } from './townPlaces'
import type { Pt } from './townPlaces'

type Ctx = CanvasRenderingContext2D
export interface LightSpot { x: number; y: number; r: number; color: string; strength: number; flicker?: boolean }

const px = (c: Ctx, x: number, y: number, w: number, h: number, col: string) => {
  c.fillStyle = col
  c.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h))
}

function rng(seed: number) {
  let s = seed >>> 0
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296 }
}

function shade(hex: string, amount: number) {
  const n = parseInt(hex.slice(1), 16)
  const f = (v: number) => Math.max(0, Math.min(255, Math.round(v + amount)))
  return `#${[(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => f(v).toString(16).padStart(2, '0')).join('')}`
}

function ring(c: Ctx, cx: number, cy: number, rx: number, ry: number, col: string) {
  const steps = Math.ceil(Math.max(rx, ry) * 7)
  for (let i = 0; i < steps; i++) {
    const a = (i / steps) * Math.PI * 2
    px(c, cx + Math.cos(a) * rx, cy + Math.sin(a) * ry, 1, 1, col)
  }
}

function disc(c: Ctx, cx: number, cy: number, r: number, col: string) {
  for (let y = -r; y <= r; y++) {
    const w = Math.floor(Math.sqrt(r * r - y * y))
    px(c, cx - w, cy + y, w * 2 + 1, 1, col)
  }
}

/** '#rrggbb' → 'r,g,b'，供 TownStage 拼 rgba() 使用 */
const rgb = (hex: string) => {
  const n = parseInt(hex.slice(1), 16)
  return `${(n >> 16) & 255},${(n >> 8) & 255},${n & 255}`
}

export const staticLights: LightSpot[] = []
interface Obj { y: number; draw: (c: Ctx) => void }

interface Building {
  x: number; y: number; w: number; h: number
  wall: string; roof: string; roofH: number
  wins: Pt[]; lit?: number[]; litColor?: string
  door: number; doorW?: number; doorLit?: boolean
  winW?: number; winH?: number
}

function building(c: Ctx, b: Building) {
  const { x, y, w, h, roofH } = b
  px(c, x + 3, y + h - 3, w + 6, 6, 'rgba(0,0,0,.4)')
  // 墙
  px(c, x, y + roofH, w, h - roofH, b.wall)
  for (let yy = y + roofH + 3; yy < y + h; yy += 4) px(c, x, yy, w, 1, shade(b.wall, -16))
  px(c, x + w - 4, y + roofH, 4, h - roofH, shade(b.wall, -22))
  px(c, x, y + h - 2, w, 2, shade(b.wall, -34))
  // 屋顶
  px(c, x - 3, y, w + 6, roofH, b.roof)
  for (let r = 3; r < roofH; r += 3) px(c, x - 3, y + r, w + 6, 1, shade(b.roof, -20))
  px(c, x - 3, y, w + 6, 1, shade(b.roof, 34))
  px(c, x - 3, y + 1, w + 6, 1, shade(b.roof, 14))
  px(c, x - 3, y + roofH - 2, w + 6, 2, '#0a0e1c')
  px(c, x + w, y, 3, roofH, shade(b.roof, -18))
  // 窗
  const ww = b.winW ?? 6
  const wh = b.winH ?? 7
  b.wins.forEach(([wx, wy], i) => {
    px(c, wx - 1, wy - 1, ww + 2, wh + 2, '#0b0f1d')
    const lit = b.lit?.includes(i)
    px(c, wx, wy, ww, wh, lit ? (b.litColor ?? '#ffd27a') : '#222c46')
    if (lit) {
      px(c, wx + Math.floor(ww / 2), wy, 1, wh, '#7a4a22')
      px(c, wx, wy + Math.floor(wh / 2), ww, 1, '#7a4a22')
      staticLights.push({ x: wx + ww / 2, y: wy + wh / 2 + 1, r: 26, color: rgb(b.litColor ?? '#ffb454'), strength: 0.55 })
    } else {
      px(c, wx + 1, wy + 1, 2, 1, '#3b4b73')
    }
  })
  // 门
  const dw = b.doorW ?? 10
  const dx = b.door - dw / 2
  px(c, dx - 1, y + h - 15, dw + 2, 15, '#0b0f1d')
  px(c, dx, y + h - 14, dw, 14, b.doorLit ? '#d9a050' : '#3a2820')
  px(c, dx + dw - 3, y + h - 7, 1, 2, '#e8d6a0')
  px(c, dx - 2, y + h, dw + 4, 3, '#4a5268')
  if (b.doorLit) staticLights.push({ x: b.door, y: y + h + 2, r: 24, color: rgb('#ffbf66'), strength: 0.5 })
}

function pine(c: Ctx, x: number, y: number, s: number) {
  px(c, x - 7 * s, y - 2, 14 * s, 4, 'rgba(0,0,0,.3)')
  px(c, x - 1, y - 5, 3, 6, '#2d211b')
  for (let t = 0; t < 3; t++) {
    const baseY = y - 4 - t * 7 * s
    const w = (13 - t * 3) * s
    const h = Math.round(10 * s)
    for (let r = 0; r < h; r++) {
      const hw = Math.max(1, Math.round((w / 2) * (r + 1) / h))
      const yy = baseY - h + r
      px(c, x - hw, yy, hw * 2, 1, '#0d261b')
      px(c, x - hw, yy, Math.max(1, Math.round(hw * 0.55)), 1, '#16402b')
      if (r % 3 === 0) px(c, x - hw, yy, 1, 1, '#2a6a47')
    }
  }
}

function oak(c: Ctx, x: number, y: number, r: number) {
  px(c, x - r, y - 2, r * 2, 4, 'rgba(0,0,0,.3)')
  px(c, x - 1, y - r - 1, 3, r + 2, '#2d211b')
  disc(c, x, y - r - 4, r, '#10301f')
  disc(c, x - 2, y - r - 6, Math.max(2, r - 3), '#1a4a30')
  disc(c, x - 3, y - r - 7, Math.max(1, r - 6), '#25603f')
}

function lampPost(c: Ctx, x: number, y: number) {
  px(c, x - 3, y, 6, 2, 'rgba(0,0,0,.35)')
  px(c, x, y - 12, 1, 12, '#0d1018')
  px(c, x - 2, y - 15, 5, 4, '#0d1018')
  px(c, x - 1, y - 14, 3, 2, '#ffe9a8')
}

function crate(c: Ctx, x: number, y: number, w = 8, h = 7) {
  px(c, x + 1, y + h - 1, w, 2, 'rgba(0,0,0,.35)')
  px(c, x, y, w, h, '#6b4a2e')
  px(c, x, y, w, 1, '#8a6240')
  px(c, x + w / 2, y, 1, h, '#3f2b1b')
  px(c, x, y + h / 2, w, 1, '#3f2b1b')
}

function barrel(c: Ctx, x: number, y: number) {
  px(c, x - 1, y + 7, 9, 2, 'rgba(0,0,0,.35)')
  px(c, x, y, 7, 8, '#5a3b27')
  px(c, x, y + 2, 7, 1, '#2a2a30')
  px(c, x, y + 5, 7, 1, '#2a2a30')
  px(c, x + 1, y, 2, 8, '#7a5236')
}

function bench(c: Ctx, x: number, y: number) {
  px(c, x - 1, y + 5, 20, 2, 'rgba(0,0,0,.35)')
  px(c, x, y, 18, 3, '#5d4128')
  px(c, x, y + 3, 18, 1, '#3a2818')
  px(c, x + 1, y + 4, 2, 3, '#2a1c12')
  px(c, x + 15, y + 4, 2, 3, '#2a1c12')
}

export const BLOCKED: [number, number, number, number][] = [
  [14, 54, 108, 64], [56, 112, 26, 90], [180, 0, 120, 114], [364, 54, 112, 64], [408, 112, 26, 90],
  [90, 146, 78, 58], [322, 146, 76, 58], [8, 158, 52, 46], [0, 192, 480, 30], [224, 100, 32, 190],
  [162, 134, 156, 116], [34, 226, 66, 46], [332, 228, 64, 44], [404, 230, 60, 42], [0, 264, 480, 24],
  [186, 160, 40, 36], [168, 232, 26, 24], [272, 222, 32, 18],
]

const blocked = (x: number, y: number, pad = 0) =>
  BLOCKED.some(([bx, by, bw, bh]) => x > bx - pad && x < bx + bw + pad && y > by - pad && y < by + bh + pad)

let cached: HTMLCanvasElement | null = null

export function renderTownBase() {
  if (cached) return cached
  staticLights.length = 0
  const canvas = document.createElement('canvas')
  canvas.width = MAP_W
  canvas.height = MAP_H
  const c = canvas.getContext('2d')!
  const rand = rng(20261205)

  // ---- 地面 ----
  px(c, 0, 0, MAP_W, MAP_H, '#14202b')
  const greens = ['#182735', '#101b25', '#1b2d3a', '#12202a']
  for (let i = 0; i < 3200; i++) px(c, rand() * MAP_W, rand() * MAP_H, 2, 1, greens[Math.floor(rand() * greens.length)])
  for (let i = 0; i < 520; i++) {
    const x = rand() * MAP_W, y = rand() * MAP_H
    if (blocked(x, y)) continue
    px(c, x, y - 2, 1, 2, '#27414a'); px(c, x + 2, y - 3, 1, 3, '#223a44'); px(c, x + 4, y - 1, 1, 1, '#27414a')
  }
  for (let i = 0; i < 70; i++) {
    const x = rand() * MAP_W, y = rand() * MAP_H
    if (blocked(x, y)) continue
    px(c, x, y, 1, 1, ['#7f93c4', '#b98aa8', '#8aa0d8'][Math.floor(rand() * 3)])
  }

  // ---- 小溪 ----
  px(c, 0, 266, MAP_W, 3, '#1b2f2a')
  px(c, 0, 269, MAP_W, 14, '#173a57')
  px(c, 0, 269, MAP_W, 1, '#2b5a7f')
  px(c, 0, 283, MAP_W, 2, '#102a40')
  for (let i = 0; i < 90; i++) px(c, rand() * MAP_W, 270 + rand() * 12, 3 + rand() * 4, 1, '#1f4d70')
  px(c, 0, 285, MAP_W, 3, '#14202b')

  // ---- 道路 ----
  const road = '#2d3547'
  px(c, 0, 198, MAP_W, 20, road)
  px(c, 230, 100, 20, 168, road)
  px(c, 62, 112, 12, 86, road)
  px(c, 414, 112, 12, 86, road)
  const cobbles = ['#364058', '#262d3e', '#3b4660']
  for (let i = 0; i < 1500; i++) {
    const x = rand() * MAP_W, y = rand() * MAP_H
    const onRoad = (y > 198 && y < 218) || (x > 230 && x < 250 && y > 100 && y < 266) || (x > 62 && x < 74 && y > 112 && y < 198) || (x > 414 && x < 426 && y > 112 && y < 198)
    if (onRoad) px(c, x, y, 3, 2, cobbles[Math.floor(rand() * 3)])
  }
  px(c, 0, 198, MAP_W, 1, '#3d4862'); px(c, 0, 217, MAP_W, 1, '#1b2130')

  // ---- 广场 ----
  px(c, 168, 140, 144, 106, '#36405a')
  for (let i = 0; i < 520; i++) {
    const x = 168 + rand() * 142, y = 140 + rand() * 104
    px(c, x, y, 3, 2, cobbles[Math.floor(rand() * 3)])
  }
  px(c, 166, 138, 148, 3, '#4a5675'); px(c, 166, 244, 148, 3, '#202638'); px(c, 166, 138, 3, 109, '#44506d'); px(c, 311, 138, 3, 109, '#202638')
  ring(c, 240, 190, 12, 7, '#4f5f84'); ring(c, 240, 190, 24, 14, '#465678'); ring(c, 240, 190, 38, 22, '#3f4d6e')
  px(c, 238, 188, 5, 4, '#5c6e98')

  // ---- 物件（按底边排序）----
  const objs: Obj[] = []
  const add = (y: number, draw: (c: Ctx) => void) => objs.push({ y, draw })

  // 钟楼 + 镇政府
  add(108, (g) => {
    building(g, { x: 188, y: 64, w: 104, h: 44, wall: '#656c88', roof: '#493f69', roofH: 22,
      wins: [[198, 90], [214, 90], [262, 90], [278, 90]], lit: [0, 3], litColor: '#ffd27a', door: 240, doorW: 14, doorLit: true })
    px(g, 232, 102, 16, 2, '#7a84a3'); px(g, 230, 104, 20, 2, '#6a7491')
    // 旗杆
    px(g, 192, 52, 1, 14, '#0d1018'); px(g, 193, 52, 7, 4, '#a63a3a')
    px(g, 284, 52, 1, 14, '#0d1018'); px(g, 285, 52, 7, 4, '#a63a3a')
  })
  add(70, (g) => {
    px(g, 224, 66, 36, 6, 'rgba(0,0,0,.35)')
    px(g, 222, 14, 36, 56, '#59607c')
    for (let yy = 17; yy < 70; yy += 4) px(g, 222, yy, 36, 1, '#4a516b')
    px(g, 252, 14, 6, 56, '#454b64')
    px(g, 222, 14, 2, 56, '#6f7898')
    // 塔尖
    for (let r = 0; r < 14; r++) {
      const hw = Math.round(2 + (r * 18) / 14)
      px(g, 240 - hw, 2 + r, hw * 2, 1, r % 3 === 0 ? '#3a3257' : '#463c69')
    }
    px(g, 239, -4, 2, 8, '#0d1018')
    // 表盘
    disc(g, CLOCK.x, CLOCK.y, CLOCK.r + 2, '#1a1d2b')
    disc(g, CLOCK.x, CLOCK.y, CLOCK.r, '#e8e2c8')
    disc(g, CLOCK.x, CLOCK.y, CLOCK.r - 1, '#d6d0b0')
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2
      px(g, CLOCK.x + Math.cos(a) * (CLOCK.r - 2), CLOCK.y + Math.sin(a) * (CLOCK.r - 2), 1, 1, '#2a2a38')
    }
    // 钟室
    px(g, 232, 46, 16, 14, '#12151f'); px(g, 233, 47, 14, 2, '#1d2132')
    disc(g, 240, 54, 3, '#a98a3c'); px(g, 239, 49, 2, 3, '#0d1018')
  })
  // 旧档案馆
  add(112, (g) => {
    building(g, { x: 22, y: 60, w: 92, h: 52, wall: '#5a4a48', roof: '#2d3752', roofH: 22,
      wins: [[32, 86], [50, 86], [80, 86], [96, 86]], lit: [], door: 68, doorW: 14 })
    // 封条
    for (let i = 0; i < 28; i++) {
      const col = i % 4 < 2 ? '#e6b422' : '#1a1a1a'
      px(g, 56 + i * 0.9, 100 - i * 0.55 + 8, 2, 2, col)
      px(g, 80 - i * 0.9, 100 - i * 0.55 + 8, 2, 2, col)
    }
    // 告示
    px(g, 40, 100, 8, 9, '#cfc7a8'); px(g, 41, 102, 6, 1, '#6a6450'); px(g, 41, 104, 6, 1, '#6a6450'); px(g, 41, 106, 4, 1, '#6a6450')
    // 路锥
    for (const cx of [50, 86]) { px(g, cx, 114, 5, 4, '#d86a2a'); px(g, cx + 1, 112, 3, 2, '#f08a3a'); px(g, cx + 1, 115, 3, 1, '#f4efe6') }
  })
  // 学校
  add(112, (g) => {
    building(g, { x: 372, y: 62, w: 96, h: 50, wall: '#87684f', roof: '#5f3638', roofH: 20,
      wins: [[382, 86], [400, 86], [440, 86], [454, 86]], lit: [1], door: 420, doorW: 14, doorLit: false })
    // 钟楼小塔
    px(g, 408, 44, 24, 20, '#7a5f48'); px(g, 405, 40, 30, 6, '#5f3638'); px(g, 412, 48, 16, 10, '#13161f'); px(g, 419, 51, 3, 5, '#c8a040')
    px(g, 460, 36, 1, 28, '#0d1018'); px(g, 461, 36, 8, 5, '#c24a4a')
  })
  // 杂货铺
  add(198, (g) => {
    building(g, { x: 96, y: 154, w: 64, h: 44, wall: '#7b604a', roof: '#33564a', roofH: 18,
      wins: [[104, 176], [142, 176]], lit: [0], door: 128, doorW: 12 })
    for (let i = 0; i < 8; i++) px(g, 98 + i * 7, 170, 4, 5, i % 2 ? '#8a4040' : '#c9b890')
    px(g, 148, 182, 10, 6, '#4a3626'); px(g, 149, 183, 8, 4, '#cdbf94')
    crate(g, 162, 188); crate(g, 168, 184, 7, 6); barrel(g, 84, 190)
  })
  // 诊所
  add(198, (g) => {
    building(g, { x: 328, y: 154, w: 62, h: 44, wall: '#9ba6bb', roof: '#35626f', roofH: 18,
      wins: [[336, 176], [374, 176]], lit: [0, 1], litColor: '#bff4ff', door: 359, doorW: 12, doorLit: true })
    px(g, 356, 166, 7, 2, '#d9453a'); px(g, 358, 164, 3, 8, '#d9453a')
    staticLights.push({ x: 359, y: 168, r: 24, color: rgb('#ff6a5a'), strength: 0.35 })
  })
  // 岗亭
  add(198, (g) => {
    building(g, { x: 14, y: 166, w: 40, h: 32, wall: '#46526b', roof: '#2d3752', roofH: 13,
      wins: [[20, 180], [42, 180]], lit: [0], door: 34, doorW: 10 })
    px(g, 56, 188, 2, 10, '#0d1018'); px(g, 54, 186, 6, 4, '#0d1018'); px(g, 55, 187, 4, 2, '#ffe9a8')
    staticLights.push({ x: 57, y: 189, r: 30, color: rgb('#ffbf66'), strength: 0.6 })
  })
  // 镇口栏杆
  add(226, (g) => {
    px(g, 0, 190, 8, 10, '#566078'); px(g, 0, 190, 8, 2, '#76809a')
    px(g, 0, 218, 8, 10, '#566078'); px(g, 0, 218, 8, 2, '#76809a')
    for (let i = 0; i < 12; i++) px(g, 8 + i * 1, 204 + (190 - 204) * 0 - i * 0.9, 2, 2, i % 4 < 2 ? '#cf3a3a' : '#e8e8ee')
  })
  // 南边房屋
  const houses: Building[] = [
    { x: 40, y: 232, w: 54, h: 34, wall: '#6a5a58', roof: '#3a4a6a', roofH: 14, wins: [[48, 248], [78, 248]], lit: [1], door: 62, doorW: 10 },
    { x: 338, y: 234, w: 52, h: 32, wall: '#5e6a5a', roof: '#6a3a44', roofH: 13, wins: [[346, 249], [374, 249]], lit: [0], door: 360, doorW: 10, doorLit: true },
    { x: 410, y: 236, w: 46, h: 30, wall: '#6a5f74', roof: '#35505a', roofH: 12, wins: [[418, 250], [440, 250]], lit: [], door: 433, doorW: 10 },
  ]
  for (const h of houses) add(h.y + h.h, (g) => {
    building(g, h)
    px(g, h.x + h.w - 12, h.y - 6, 5, 8, '#4a3f4a')
  })
  // 水井
  add(246, (g) => {
    px(g, 170, 246, 22, 3, 'rgba(0,0,0,.3)')
    disc(g, 181, 242, 7, '#5a6078'); disc(g, 181, 242, 5, '#0d1b2b')
    px(g, 173, 232, 1, 10, '#3a2a1e'); px(g, 189, 232, 1, 10, '#3a2a1e'); px(g, 172, 230, 19, 3, '#4a2f30')
  })
  // 公告栏
  add(BOARD.y + BOARD.h, (g) => {
    px(g, BOARD.x + 2, BOARD.y + BOARD.h - 2, BOARD.w, 3, 'rgba(0,0,0,.35)')
    px(g, BOARD.x + 2, BOARD.y + 12, 2, 12, '#2a1c12'); px(g, BOARD.x + BOARD.w - 4, BOARD.y + 12, 2, 12, '#2a1c12')
    px(g, BOARD.x, BOARD.y, BOARD.w, 16, '#4a3322'); px(g, BOARD.x + 1, BOARD.y + 1, BOARD.w - 2, 14, '#6a4a30')
    px(g, BOARD.x + 3, BOARD.y + 3, 8, 10, '#d9d2b4'); px(g, BOARD.x + 5, BOARD.y + 6, 4, 1, '#7a2a2a')
    px(g, BOARD.x + 5, BOARD.y + 8, 4, 1, '#6a6450'); px(g, BOARD.x + 5, BOARD.y + 10, 3, 1, '#6a6450')
    px(g, BOARD.x + 13, BOARD.y + 4, 7, 8, '#c8c0a0'); px(g, BOARD.x + 14, BOARD.y + 7, 5, 1, '#6a6450')
  })
  bench0(objs, add)

  // 树：随机撒点，避开建筑与道路
  const spots: [number, number, number][] = []
  let guard = 0
  while (spots.length < 78 && guard++ < 4000) {
    const x = 4 + rand() * (MAP_W - 8)
    const y = 14 + rand() * (MAP_H - 24)
    if (blocked(x, y, 7)) continue
    if (spots.some(([sx, sy]) => Math.hypot(sx - x, (sy - y) * 1.3) < 15)) continue
    spots.push([x, y, rand()])
  }
  for (const [x, y, k] of spots) add(y, k < 0.72 ? (g) => pine(g, Math.round(x), Math.round(y), k < 0.2 ? 1.25 : k < 0.5 ? 1 : 0.8) : (g) => oak(g, Math.round(x), Math.round(y), 5 + Math.floor(k * 6) % 3))

  // 路灯杆
  for (const [lx, ly] of LAMPS) add(ly, (g) => lampPost(g, lx, ly))

  objs.sort((a, b) => a.y - b.y)
  for (const o of objs) o.draw(c)

  // ---- 桥（盖在溪流之上）----
  px(c, 226, 264, 28, 22, '#3a4258')
  px(c, 226, 264, 28, 2, '#5a6480'); px(c, 226, 284, 28, 2, '#1b2130')
  for (let yy = 267; yy < 284; yy += 3) px(c, 228, yy, 24, 1, '#2d3447')
  px(c, 224, 262, 4, 26, '#4a526c'); px(c, 252, 262, 4, 26, '#4a526c')
  px(c, 224, 262, 4, 2, '#7a84a3'); px(c, 252, 262, 4, 2, '#7a84a3')
  staticLights.push({ x: 226, y: 262, r: 22, color: rgb('#8fb4ff'), strength: 0.25 }, { x: 254, y: 262, r: 22, color: rgb('#8fb4ff'), strength: 0.25 })

  cached = canvas
  return canvas
}

function bench0(_objs: Obj[], add: (y: number, draw: (c: Ctx) => void) => void) {
  add(236, (g) => bench(g, 190, 230))
  add(236, (g) => bench(g, 272, 230))
}
