// 程序化像素角色：24x32 的格子，外加 1px 描边，支持 6 种姿势与行走帧。
// 全部用代码绘制，不依赖任何外部素材文件。
import type { PoseName } from './cast'

export type SpriteId = 'mayor' | 'guard' | 'resident' | 'teacher' | 'doctor' | 'elder' | 'youth'
export const SPRITE_W = 26
export const SPRITE_H = 34
/** 脚底锚点（精灵画布内） */
export const FEET_X = 13
export const FEET_Y = 31

const OUTLINE = '#0a0e1c'
const SKIN = '#f0c9a0'
const SKIN_SHADE = '#d9a77c'
const DARK = '#1b1a26'

type Paint = (x: number, y: number, w: number, h: number, color: string) => void

function shade(hex: string, amount: number) {
  const n = parseInt(hex.slice(1), 16)
  const f = (v: number) => Math.max(0, Math.min(255, Math.round(v + amount)))
  return `#${[(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => f(v).toString(16).padStart(2, '0')).join('')}`
}

interface Look {
  skin?: string
  hair: string
  top: string
  bottom: string
  shoes: string
}

const LOOKS: Record<SpriteId, Look> = {
  mayor: { hair: '#9a9aa8', top: '#5b3a78', bottom: '#2a2236', shoes: '#14111c' },
  guard: { hair: '#3a2a22', top: '#3a527d', bottom: '#2b3347', shoes: '#14161f' },
  resident: { hair: '#4a3226', top: '#e07a3f', bottom: '#34476e', shoes: '#e8e8ee' },
  teacher: { hair: '#1f1a24', top: '#2f8f8a', bottom: '#3d4254', shoes: '#4a3022' },
  doctor: { hair: '#d8b277', top: '#eef2f8', bottom: '#4a5a78', shoes: '#22262f' },
  elder: { hair: '#d8d8e0', top: '#7a5a3a', bottom: '#4a4038', shoes: '#2a2018', skin: '#e2b894' },
  youth: { hair: '#2b2118', top: '#4f9a62', bottom: '#2c3a4e', shoes: '#cfcfd8' },
}

function drawBody(p: Paint, id: SpriteId, pose: PoseName, anim: number, walking: boolean) {
  const look = LOOKS[id]
  const skin = look.skin ?? SKIN
  const dy = walking ? anim % 2 : anim >= 2 ? 1 : 0
  const step = walking && anim % 2 === 1
  const topShade = shade(look.top, -34)
  const longCoat = id === 'doctor' || id === 'mayor'

  // 腿与鞋
  const lh = step ? 4 : 5
  const rh = walking && !step ? 4 : 5
  const lx = step ? 7 : 8
  const rx = step ? 13 : 12
  p(lx, 24, 4, lh, look.bottom)
  p(rx, 24, 4, rh, look.bottom)
  p(lx - 0, 24 + lh - 2, 4, 2, look.shoes)
  p(rx, 24 + rh - 2, 4, 2, look.shoes)
  if (longCoat) {
    p(6, 22 + dy, 12, 5, id === 'doctor' ? '#dfe5ee' : shade(look.top, -22))
    p(6, 26 + dy, 12, 1, id === 'doctor' ? '#b9c3d2' : shade(look.top, -50))
  }

  // 躯干
  p(7, 14 + dy, 10, 10, look.top)
  p(15, 14 + dy, 2, 10, topShade)
  p(7, 22 + dy, 10, 1, topShade)

  // 手臂（姿势）
  const arm = (x: number, y: number, h: number) => { p(x, y, 2, h, look.top); p(x, y + h - 1, 2, 1, topShade) }
  const hand = (x: number, y: number) => p(x, y, 2, 2, skin)
  const wave = anim % 2 === 0 ? 0 : 1
  switch (pose) {
    case 'wave':
      // 右臂先向外抬起再竖直上举，离开头部，挥手时手掌左右晃
      arm(5, 15 + dy, 7); hand(5, 22 + dy)
      p(17, 14 + dy, 4, 2, look.top); p(19, 8 + dy, 2, 7, look.top); p(19, 14 + dy, 2, 1, topShade)
      hand(19 + wave, 6 + dy)
      break
    case 'think':
      // 右手托下巴，左臂自然下垂
      arm(5, 15 + dy, 7); hand(5, 22 + dy)
      arm(17, 15 + dy, 4); p(11, 18 + dy, 8, 2, look.top); p(11, 20 + dy, 8, 1, topShade); p(11, 15 + dy, 2, 3, look.top)
      break
    case 'salute':
      // 右臂屈肘抬起，手到眉梢（手掌在 front 层画到脸上）
      arm(5, 15 + dy, 7); hand(5, 22 + dy)
      p(17, 13 + dy, 3, 3, look.top); p(19, 6 + dy, 2, 8, look.top); p(15, 4 + dy, 6, 2, look.top)
      break
    case 'phone':
      // 双手举手机到胸口偏上，屏幕光映在脸上
      arm(5, 15 + dy, 5); arm(17, 15 + dy, 5)
      p(5, 19 + dy, 4, 2, look.top); p(15, 19 + dy, 4, 2, look.top)
      break
    case 'read':
      // 双手托着一本摊开的书
      arm(5, 15 + dy, 5); arm(17, 15 + dy, 5)
      p(5, 19 + dy, 3, 2, look.top); p(16, 19 + dy, 3, 2, look.top)
      break
    case 'hold':
      arm(5, 15 + dy, 5); arm(17, 15 + dy, 5)
      p(5, 19 + dy, 7, 2, look.top); p(12, 19 + dy, 7, 2, look.top)
      hand(10, 19 + dy); hand(12, 19 + dy)
      break
    case 'cross':
      arm(5, 15 + dy, 4)
      p(5, 18 + dy, 14, 3, topShade)
      hand(6, 20 + dy); hand(16, 20 + dy)
      break
    case 'lantern':
      arm(5, 15 + dy, 7); hand(5, 22 + dy)
      arm(17, 15 + dy, 5); hand(18, 20 + dy)
      break
    case 'point':
      arm(5, 15 + dy, 7); hand(5, 22 + dy)
      p(17, 15 + dy, 5, 2, look.top); hand(22, 14 + dy)
      break
    default:
      arm(5, 15 + dy, 7); hand(5, 22 + dy)
      arm(17, 15 + dy, 7); hand(17, 22 + dy)
  }

  // 头部
  p(7, 5 + dy, 10, 8, skin)
  p(6, 8 + dy, 1, 2, skin); p(17, 8 + dy, 1, 2, skin)
  p(10, 13 + dy, 4, 1, SKIN_SHADE)
  p(9, 8 + dy, 1, 2, DARK); p(14, 8 + dy, 1, 2, DARK)
  p(8, 10 + dy, 1, 1, '#f0a090'); p(15, 10 + dy, 1, 1, '#f0a090')
  p(11, 11 + dy, 2, 1, SKIN_SHADE)

  decorate(p, id, pose, dy, anim)
  front(p, id, pose, dy, anim, skin)
}

function decorate(p: Paint, id: SpriteId, pose: PoseName, dy: number, anim: number) {
  const look = LOOKS[id]
  switch (id) {
    case 'mayor': {
      p(6, 6 + dy, 2, 4, look.hair); p(16, 6 + dy, 2, 4, look.hair)
      p(9, 10 + dy, 6, 1, look.hair)
      p(8, 0 + dy, 8, 5, '#14121c'); p(8, 3 + dy, 8, 1, '#d6a93a'); p(5, 4 + dy, 14, 2, '#14121c')
      p(10, 14 + dy, 4, 2, '#f4f0e6')
      p(11, 16 + dy, 1, 1, '#d6a93a'); p(11, 19 + dy, 1, 1, '#d6a93a')
      for (let i = 0; i < 7; i++) p(8 + i, 15 + dy + i, 2, 1, '#d6a93a')
      break
    }
    case 'guard': {
      p(6, 2 + dy, 12, 4, '#8c97a8'); p(6, 5 + dy, 12, 1, '#5d6678'); p(11, 5 + dy, 2, 4, '#8c97a8')
      p(11, 0 + dy, 2, 3, '#c0392b')
      p(5, 14 + dy, 4, 3, '#9aa6b8'); p(15, 14 + dy, 4, 3, '#9aa6b8')
      p(7, 21 + dy, 10, 1, '#5a4030'); p(11, 21 + dy, 2, 1, '#d6a93a')
      p(11, 17 + dy, 2, 2, '#9aa6b8')
      break
    }
    case 'resident': {
      p(6, 3 + dy, 12, 3, look.hair); p(6, 5 + dy, 2, 4, look.hair); p(16, 5 + dy, 2, 4, look.hair)
      p(9, 2 + dy, 5, 1, look.hair); p(14, 4 + dy, 2, 2, look.hair)
      p(7, 13 + dy, 10, 2, '#b85d2c')
      p(10, 15 + dy, 1, 3, '#f0efe9'); p(13, 15 + dy, 1, 3, '#f0efe9')
      p(9, 19 + dy, 6, 3, '#c4682f')
      if (pose === 'hold') {
        p(10, 16 + dy, 4, 6, '#1d2433'); p(11, 17 + dy, 2, 4, anim % 4 < 3 ? '#8ae8ff' : '#5fb7d6')
      }
      break
    }
    case 'teacher': {
      p(6, 3 + dy, 12, 3, look.hair); p(6, 5 + dy, 2, 7, look.hair); p(16, 5 + dy, 2, 7, look.hair)
      p(10, 1 + dy, 4, 3, look.hair)
      p(10, 14 + dy, 4, 3, '#f4f4f0'); p(11, 15 + dy, 2, 8, '#f4f4f0')
      for (const gx of [8, 13]) {
        p(gx, 7 + dy, 4, 1, '#cfe9ee'); p(gx, 10 + dy, 4, 1, '#cfe9ee')
        p(gx, 7 + dy, 1, 4, '#cfe9ee'); p(gx + 3, 7 + dy, 1, 4, '#cfe9ee')
      }
      p(12, 8 + dy, 1, 1, '#cfe9ee')
      if (pose === 'hold') {
        p(8, 16 + dy, 8, 6, '#8b4a3a'); p(9, 17 + dy, 6, 4, '#efe4cc'); p(12, 17 + dy, 1, 4, '#c8b894')
      }
      break
    }
    case 'doctor': {
      p(6, 3 + dy, 12, 3, look.hair); p(6, 5 + dy, 5, 2, look.hair); p(16, 5 + dy, 2, 3, look.hair)
      p(11, 3 + dy, 4, 3, '#cfd6e0'); p(12, 4 + dy, 2, 1, '#ffffff')
      p(10, 14 + dy, 4, 2, '#3fb7b0')
      p(16, 16 + dy, 1, 3, '#d9402f'); p(15, 17 + dy, 3, 1, '#d9402f')
      p(9, 14 + dy, 1, 4, '#4a5568'); p(14, 14 + dy, 1, 4, '#4a5568'); p(10, 18 + dy, 4, 1, '#4a5568')
      break
    }
    case 'elder': {
      p(6, 3 + dy, 12, 3, look.hair); p(6, 5 + dy, 2, 6, look.hair); p(16, 5 + dy, 2, 6, look.hair)
      p(8, 11 + dy, 8, 3, look.hair); p(10, 11 + dy, 4, 1, SKIN_SHADE)
      p(19, 16 + dy, 1, 14, '#7a5a3a')
      break
    }
    case 'youth': {
      p(6, 3 + dy, 12, 3, look.hair); p(6, 5 + dy, 2, 4, look.hair); p(16, 5 + dy, 2, 3, look.hair)
      p(7, 13 + dy, 10, 2, '#3f7a50')
      break
    }
  }
  // 提灯（守卫 lantern 姿势）
  if (pose === 'lantern') {
    p(18, 22 + dy, 5, 7, '#2a2530'); p(19, 23 + dy, 3, 5, anim % 3 === 0 ? '#ffe9a8' : '#ffcf70')
    p(19, 21 + dy, 3, 1, '#2a2530')
  }
}


/** 画在最上层的姿势细节（手遮脸、手机、书），在服装与配饰之后绘制 */
function front(p: Paint, id: SpriteId, pose: PoseName, dy: number, anim: number, skin: string) {
  const hand = (x: number, y: number) => p(x, y, 2, 2, skin)
  if (pose === 'think') {
    hand(11, 13 + dy)
  } else if (pose === 'salute') {
    p(12, 5 + dy, 3, 2, skin)
    p(12, 7 + dy, 1, 1, SKIN_SHADE)
  } else if (pose === 'phone') {
    p(10, 14 + dy, 4, 6, '#1d2433'); p(11, 15 + dy, 2, 4, anim % 4 < 3 ? '#8ae8ff' : '#5fb7d6')
    hand(8, 19 + dy); hand(14, 19 + dy)
    p(8, 10 + dy, 1, 1, '#a8e8f4'); p(15, 10 + dy, 1, 1, '#a8e8f4')
  } else if (pose === 'read') {
    p(6, 15 + dy, 12, 7, '#8b4a3a'); p(7, 16 + dy, 5, 5, '#efe4cc'); p(12, 16 + dy, 5, 5, '#efe4cc'); p(11, 16 + dy, 2, 5, '#c8b894')
    p(8, 17 + dy, 3, 1, '#a89a78'); p(13, 17 + dy, 3, 1, '#a89a78'); p(8, 19 + dy, 3, 1, '#a89a78'); p(13, 19 + dy, 3, 1, '#a89a78')
    hand(5, 20 + dy); hand(17, 20 + dy)
  }
}

const cache = new Map<string, HTMLCanvasElement>()

/** 取得带描边的精灵画布（缓存）。anim: 0..3，walking: 是否行走帧。 */
export function spriteCanvas(id: SpriteId, pose: PoseName = 'idle', anim = 0, walking = false) {
  const key = `${id}|${pose}|${anim}|${walking}`
  const hit = cache.get(key)
  if (hit) return hit

  const body = document.createElement('canvas')
  body.width = SPRITE_W; body.height = SPRITE_H
  const bctx = body.getContext('2d')!
  const paint: Paint = (x, y, w, h, color) => { bctx.fillStyle = color; bctx.fillRect(x + 1, y + 1, w, h) }
  drawBody(paint, id, pose, anim, walking)

  const out = document.createElement('canvas')
  out.width = SPRITE_W; out.height = SPRITE_H
  const octx = out.getContext('2d')!
  const edge = document.createElement('canvas')
  edge.width = SPRITE_W; edge.height = SPRITE_H
  const ectx = edge.getContext('2d')!
  for (const [ox, oy] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) ectx.drawImage(body, ox, oy)
  ectx.globalCompositeOperation = 'source-in'
  ectx.fillStyle = OUTLINE
  ectx.fillRect(0, 0, SPRITE_W, SPRITE_H)
  octx.drawImage(edge, 0, 0)
  octx.drawImage(body, 0, 0)
  cache.set(key, out)
  return out
}
