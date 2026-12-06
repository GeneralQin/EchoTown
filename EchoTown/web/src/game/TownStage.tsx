// 小镇舞台：Canvas 2D 绘制的夜景像素小镇。底图静态缓存，角色沿道路图行走，
// 夜色用「暗幕 + 挖光」实现，名牌和气泡用 HTML 叠加以保持文字清晰。
import { useEffect, useRef, useState } from 'react'
import { BOARD, CAT, CLOCK, LAMPS, MAP_H, MAP_W, NODES, PLACES, SHADOW_AT, TOWER } from './townPlaces'
import type { Pt } from './townPlaces'
import { renderTownBase, staticLights } from './drawTown'
import { FEET_X, FEET_Y, SPRITE_H, SPRITE_W, spriteCanvas } from './sprites'
import type { SpriteId } from './sprites'
import { destination, routeTo } from './route'
import { castById } from './cast'
import './stage.css'

export interface StageActor { id: string; name: string; place: string; mine?: boolean; hidden?: boolean }
export type StageCamera = { mode: 'pan' } | { mode: 'overview' } | { mode: 'focus'; place: string }
export interface StageLines { key: string; items: { aid?: string; at?: Pt; text: string; delay: number; ms?: number }[] }

interface StageProps {
  actors: StageActor[]
  camera: StageCamera
  reserve?: { right: number; bottom: number }
  interactive?: boolean
  shadow?: boolean
  selectedId?: string | null
  lines?: StageLines
  onActorClick?: (id: string) => void
  className?: string
}

interface Mover { pos: Pt; path: Pt[]; place: string; alpha: number; want: number; face: 1 | -1; phase: number; name: string; mine: boolean }
interface Bubble { key: number; aid?: string; at?: Pt; text: string }

const SPEED = 46
/** 角色在地图上的缩放（相对精灵原生像素），让人物与门窗比例协调；HEAD 为脚底到头顶（地图单位），名牌与气泡据此定位 */
const SPR = 0.75
const HEAD = 30 * SPR + 2
const boardNotes = ['公告：请勿传播未经证实的信息。', '寻物启事：钟楼管理员的怀表。', '钟声例行检修时间：21:00（已被涂改）', '角落里有一行小字：他们在隐瞒。']
const WARM = '255,196,107'

const poseFor = (id: string, walking: boolean) =>
  walking ? 'idle' : id === 'guard' ? 'lantern' : id === 'resident' || id === 'teacher' ? 'hold' : id === 'mayor' ? 'cross' : 'idle'

const ease = (a: number, b: number, k: number) => a + (b - a) * Math.min(1, k)

export default function TownStage(props: StageProps) {
  const host = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const live = useRef(props)
  live.current = props
  const movers = useRef(new Map<string, Mover>())
  const view = useRef({ s: 1, dx: 0, dy: 0, w: 1, h: 1 })
  const bellUntil = useRef(0)
  const noteIndex = useRef(0)
  const catHopUntil = useRef(0)
  const [bubbles, setBubbles] = useState<Bubble[]>([])
  const bubbleId = useRef(0)
  const timers = useRef<number[]>([])
  const reduced = useRef(typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches)

  const say = (text: string, aid?: string, at?: Pt, ms = 3200) => {
    const key = ++bubbleId.current
    setBubbles((rows) => [...rows.filter((row) => (aid ? row.aid !== aid : row.at?.join() !== at?.join())), { key, aid, at, text }])
    timers.current.push(window.setTimeout(() => setBubbles((rows) => rows.filter((row) => row.key !== key)), ms))
  }

  // 同步角色位置：新角色直接出现，换地点则沿路走过去
  const actorKey = props.actors.map((a) => `${a.id}:${a.place}:${a.hidden ? 1 : 0}`).join('|')
  useEffect(() => {
    const seen = new Set<string>()
    for (const actor of live.current.actors) {
      seen.add(actor.id)
      const dest = destination(actor.place, actor.id)
      let mover = movers.current.get(actor.id)
      if (!mover) {
        mover = { pos: [...dest], path: [], place: actor.place, alpha: 0, want: actor.hidden ? 0 : 1, face: 1, phase: Math.random() * 6, name: actor.name, mine: !!actor.mine }
        movers.current.set(actor.id, mover)
      }
      mover.name = actor.name
      mover.mine = !!actor.mine
      mover.want = actor.hidden ? 0 : 1
      if (mover.place !== actor.place) {
        if (actor.hidden || mover.alpha < 0.05 || reduced.current) { mover.pos = [...dest]; mover.path = [] }
        else mover.path = routeTo(mover.pos, actor.place, actor.id)
        mover.place = actor.place
      }
    }
    for (const [id, mover] of movers.current) if (!seen.has(id)) mover.want = 0
  }, [actorKey])

  // 剧情台词
  const linesKey = props.lines?.key
  useEffect(() => {
    const lines = live.current.lines
    if (!lines) return
    const handles = lines.items.map((item) => window.setTimeout(() => say(item.text, item.aid, item.at, item.ms ?? 3600), item.delay))
    return () => handles.forEach(window.clearTimeout)
  }, [linesKey])

  useEffect(() => () => timers.current.forEach(window.clearTimeout), [])

  useEffect(() => {
    const cv = canvas.current!
    const box = host.current!
    const ctx = cv.getContext('2d')!
    const base = renderTownBase()
    const mask = document.createElement('canvas')
    mask.width = MAP_W
    mask.height = MAP_H
    const mctx = mask.getContext('2d')!
    // 预渲染的光斑贴图：挖光洞、暖色光晕（按颜色缓存）、雾。每帧只做 drawImage，不再每帧建渐变。
    const holeTex = document.createElement('canvas')
    holeTex.width = holeTex.height = 64
    {
      const g = holeTex.getContext('2d')!
      const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32)
      grad.addColorStop(0, 'rgba(0,0,0,1)'); grad.addColorStop(0.45, 'rgba(0,0,0,.5)'); grad.addColorStop(1, 'rgba(0,0,0,0)')
      g.fillStyle = grad; g.fillRect(0, 0, 64, 64)
    }
    const glowTex = new Map<string, HTMLCanvasElement>()
    const glowFor = (color: string) => {
      let tex = glowTex.get(color)
      if (!tex) {
        tex = document.createElement('canvas')
        tex.width = tex.height = 64
        const g = tex.getContext('2d')!
        const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32)
        grad.addColorStop(0, `rgba(${color},.16)`); grad.addColorStop(1, `rgba(${color},0)`)
        g.fillStyle = grad; g.fillRect(0, 0, 64, 64)
        glowTex.set(color, tex)
      }
      return tex
    }
    const fogTex = document.createElement('canvas')
    fogTex.width = 128; fogTex.height = 64
    {
      const g = fogTex.getContext('2d')!
      const grad = g.createRadialGradient(64, 32, 0, 64, 32, 64)
      grad.addColorStop(0, 'rgba(150,170,215,.10)'); grad.addColorStop(1, 'rgba(150,170,215,0)')
      g.fillStyle = grad; g.fillRect(0, 0, 128, 64)
    }
    const cam = { x: 240, y: 150, z: 1.15 }
    let dpr = 1
    const resize = () => {
      const w = box.clientWidth || 1
      const h = box.clientHeight || 1
      // 像素预算：高分屏上不必按 2 倍渲染，否则暗幕合成吃不消
      dpr = Math.max(1, Math.min(2, window.devicePixelRatio || 1, Math.sqrt(1.7e6 / (w * h))))
      cv.width = Math.round(w * dpr)
      cv.height = Math.round(h * dpr)
      view.current.w = w
      view.current.h = h
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(box)

    const leaves = Array.from({ length: 30 }, () => ({ x: Math.random() * MAP_W, y: Math.random() * MAP_H, v: 6 + Math.random() * 10, p: Math.random() * 6, c: ['#7a4a2a', '#5a3a22', '#8a6a3a', '#4a5a30'][Math.floor(Math.random() * 4)] }))
    const start = performance.now()
    let last = start
    let raf = 0

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame)
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const t = (now - start) / 1000
      const { camera, reserve, shadow } = live.current
      const w = view.current.w
      const h = view.current.h
      const cover = Math.max(w / MAP_W, h / MAP_H)
      const fcx = (w - (reserve?.right ?? 0)) / 2
      const fcy = (h - (reserve?.bottom ?? 0)) / 2

      // 相机
      let tz = cover
      let tx = MAP_W / 2
      let ty = MAP_H / 2
      if (camera.mode === 'pan') { tz = cover * 1.2; tx = 240 + 105 * Math.sin(t / 19); ty = 150 + 18 * Math.sin(t / 13) }
      else if (camera.mode === 'focus') {
        tz = cover * 1.5
        const node = NODES[PLACES[camera.place]?.node ?? 'PLZ']
        tx = node[0]; ty = node[1] - 22
      }
      const k = reduced.current ? 1 : dt * 2.4
      cam.x = ease(cam.x, tx, k); cam.y = ease(cam.y, ty, k)
      cam.z = ease(cam.z, tz, k)
      const s = Math.max(cam.z, cover)
      // reserve 区域（被浮层遮住的部分）允许露出地图外的深色背景，地图下/右沿可以上抬到浮层边缘；reserve 为 0 时与原先一致
      const minX = fcx / s, maxX = MAP_W + (reserve?.right ?? 0) / s - (w - fcx) / s
      const minY = fcy / s, maxY = MAP_H + (reserve?.bottom ?? 0) / s - (h - fcy) / s
      const cx = minX <= maxX ? Math.min(maxX, Math.max(minX, cam.x)) : MAP_W / 2
      const cy = minY <= maxY ? Math.min(maxY, Math.max(minY, cam.y)) : MAP_H / 2
      const dx = Math.round(fcx - cx * s)
      const dy = Math.round(fcy - cy * s)
      view.current.s = s; view.current.dx = dx; view.current.dy = dy
      const X = (x: number) => dx + x * s
      const Y = (y: number) => dy + y * s

      // 移动
      for (const [id, m] of movers.current) {
        m.alpha = ease(m.alpha, m.want, dt * 4)
        if (m.path.length) {
          const [tx2, ty2] = m.path[0]
          const ddx = tx2 - m.pos[0], ddy = ty2 - m.pos[1]
          const dist = Math.hypot(ddx, ddy)
          const step = SPEED * dt
          if (dist <= step) { m.pos = [tx2, ty2]; m.path.shift() }
          else { m.pos = [m.pos[0] + (ddx / dist) * step, m.pos[1] + (ddy / dist) * step] }
          if (Math.abs(ddx) > 0.5) m.face = ddx > 0 ? 1 : -1
        }
        if (m.want === 0 && m.alpha < 0.02 && !live.current.actors.some((a) => a.id === id)) movers.current.delete(id)
      }

      // ---- 绘制 ----
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.imageSmoothingEnabled = false
      ctx.fillStyle = '#0a0e1c'
      ctx.fillRect(0, 0, w, h)
      ctx.drawImage(base, 0, 0, MAP_W, MAP_H, dx, dy, MAP_W * s, MAP_H * s)
      const rect = (x: number, y: number, rw: number, rh: number, col: string) => {
        ctx.fillStyle = col
        ctx.fillRect(Math.round(X(x)), Math.round(Y(y)), Math.ceil(rw * s), Math.ceil(rh * s))
      }

      // 钟面指针：21:02，被敲击后抖动
      const jitter = now < bellUntil.current ? Math.sin(t * 40) * 0.25 : 0
      const hand = (ang: number, len: number, col: string) => {
        const a = ang - Math.PI / 2 + jitter
        for (let i = 0; i <= len; i++) rect(CLOCK.x + Math.cos(a) * i, CLOCK.y + Math.sin(a) * i, 1, 1, col)
      }
      hand((9.03 / 12) * Math.PI * 2, 4, '#1a1d2b')
      hand((2 / 60) * Math.PI * 2, 7, '#1a1d2b')

      // 落叶（在暗幕之前，被夜色压暗）
      const wind = 16 + 10 * Math.sin(t * 0.37)
      for (const lf of leaves) {
        lf.x += wind * dt * (0.6 + lf.v / 20); lf.y += Math.sin(t * 2 + lf.p) * 4 * dt + lf.v * dt * 0.35
        if (lf.x > MAP_W + 4) lf.x = -4
        if (lf.y > MAP_H + 4) lf.y = -4
        rect(lf.x, lf.y, 2, 1, lf.c)
      }

      // 猫
      const cat = (() => {
        const hop = now < catHopUntil.current ? -Math.abs(Math.sin((catHopUntil.current - now) / 90)) * 3 : 0
        const [cxm, cym] = CAT
        rect(cxm - 1, cym + 4, 10, 2, 'rgba(0,0,0,.4)')
        rect(cxm, cym + hop, 7, 4, '#16161e'); rect(cxm + 5, cym - 3 + hop, 4, 4, '#16161e')
        rect(cxm + 5, cym - 5 + hop, 1, 2, '#16161e'); rect(cxm + 8, cym - 5 + hop, 1, 2, '#16161e')
        const wag = Math.sin(t * 3) > 0 ? 0 : 1
        rect(cxm - 2, cym - 2 + wag + hop, 2, 5, '#16161e')
        const blink = Math.sin(t * 0.9) > 0.96
        if (!blink) { rect(cxm + 6, cym - 2 + hop, 1, 1, '#e8f060'); rect(cxm + 8, cym - 2 + hop, 1, 1, '#e8f060') }
        return true
      })()
      void cat

      // 桥下的影子（第五轮）
      if (shadow) {
        const [sx, sy] = SHADOW_AT
        const flick = Math.sin(t * 5) > 0.2
        rect(sx - 5, sy - 22, 10, 3, '#05060c'); rect(sx - 3, sy - 26, 6, 5, '#05060c')
        rect(sx - 6, sy - 19, 12, 17, '#05060c'); rect(sx - 8, sy - 17, 3, 14, '#05060c'); rect(sx + 5, sy - 17, 3, 14, '#05060c')
        if (flick) { rect(sx - 2, sy - 23, 1, 1, '#ff4a4a'); rect(sx + 1, sy - 23, 1, 1, '#ff4a4a') }
      }

      // 角色（按纵坐标排序）
      const order = [...movers.current.entries()].sort((a, b) => a[1].pos[1] - b[1].pos[1])
      for (const [id, m] of order) {
        if (m.alpha < 0.03) continue
        const walking = m.path.length > 0
        const frame2 = walking ? Math.floor(t * 7 + m.phase) % 2 : Math.floor(t * 1.6 + m.phase) % 4
        const spriteId = id as SpriteId
        const sprite = spriteCanvas(spriteId, poseFor(id, walking) as never, frame2, walking)
        const bob = walking && frame2 % 2 === 1 ? -0.6 : 0
        const ks = s * SPR
        const px0 = Math.round(X(m.pos[0])), py0 = Math.round(Y(m.pos[1] + bob))
        ctx.save()
        ctx.globalAlpha = m.alpha
        ctx.fillStyle = 'rgba(0,0,0,.42)'
        ctx.beginPath(); ctx.ellipse(px0, Math.round(Y(m.pos[1])), 8 * ks, 2.6 * ks, 0, 0, Math.PI * 2); ctx.fill()
        ctx.translate(px0, py0)
        if (m.face === -1) ctx.scale(-1, 1)
        ctx.drawImage(sprite, -FEET_X * ks, -FEET_Y * ks, SPRITE_W * ks, SPRITE_H * ks)
        ctx.restore()
      }

      // ---- 夜色：暗幕 + 挖光 ----
      mctx.globalCompositeOperation = 'source-over'
      mctx.clearRect(0, 0, MAP_W, MAP_H)
      mctx.fillStyle = 'rgba(4,7,24,0.64)'
      mctx.fillRect(0, 0, MAP_W, MAP_H)
      mctx.globalCompositeOperation = 'destination-out'
      const spots: { x: number; y: number; r: number; color: string; a: number }[] = []
      staticLights.forEach((l, i) => spots.push({ x: l.x, y: l.y, r: l.r, color: l.color, a: l.strength * (1 + 0.1 * Math.sin(t * 6 + i * 1.7)) }))
      LAMPS.forEach(([lx, ly], i) => spots.push({ x: lx, y: ly - 13, r: 36 + 2 * Math.sin(t * 4 + i), color: WARM, a: 0.85 }))
      spots.push({ x: CLOCK.x, y: CLOCK.y, r: 22, color: '255,240,200', a: 0.55 })
      for (const [id, m] of movers.current) {
        if (m.alpha < 0.1) continue
        if (id === 'guard') spots.push({ x: m.pos[0] + 7 * m.face, y: m.pos[1] - 5, r: 34, color: WARM, a: 0.9 * m.alpha })
        else if (m.mine) spots.push({ x: m.pos[0], y: m.pos[1] - 9, r: 16, color: '140,210,255', a: 0.45 * m.alpha })
        else spots.push({ x: m.pos[0], y: m.pos[1] - 9, r: 11, color: '200,210,240', a: 0.18 * m.alpha })
      }
      mctx.imageSmoothingEnabled = true
      for (const sp of spots) {
        mctx.globalAlpha = Math.min(1, sp.a)
        mctx.drawImage(holeTex, sp.x - sp.r, sp.y - sp.r, sp.r * 2, sp.r * 2)
      }
      mctx.globalAlpha = 1
      ctx.imageSmoothingEnabled = true
      ctx.drawImage(mask, 0, 0, MAP_W, MAP_H, dx, dy, MAP_W * s, MAP_H * s)
      // 暖色光晕
      ctx.globalCompositeOperation = 'lighter'
      for (const sp of spots) {
        if (sp.color === '140,210,255' || sp.a < 0.2) continue
        const r = sp.r * s * 0.8
        ctx.globalAlpha = Math.min(1, sp.a)
        ctx.drawImage(glowFor(sp.color), X(sp.x) - r, Y(sp.y) - r, r * 2, r * 2)
      }
      ctx.globalAlpha = 1
      ctx.globalCompositeOperation = 'source-over'
      // 雾
      for (let i = 0; i < 4; i++) {
        const fx = ((t * (5 + i * 2) + i * 140) % (MAP_W + 240)) - 120
        const fy = 180 + i * 28 + Math.sin(t / 5 + i) * 6
        const r = 120 * s
        ctx.drawImage(fogTex, X(fx) - r, Y(fy) - r * 0.5, r * 2, r)
      }

      // ---- HTML 叠加位置 ----
      for (const el of box.querySelectorAll<HTMLElement>('[data-aid]')) {
        const m = movers.current.get(el.dataset.aid!)
        if (!m || m.alpha < 0.1) { el.style.opacity = '0'; continue }
        const kind = el.dataset.kind
        // 名牌贴着头顶，气泡在名牌之上（没有名牌时紧贴头顶）
        const lift = HEAD * s + 3 + (kind === 'bubble' ? (live.current.interactive ? 24 : 4) : 0)
        el.style.opacity = String(m.alpha)
        el.style.transform = `translate(${X(m.pos[0]).toFixed(1)}px, ${(Y(m.pos[1]) - lift).toFixed(1)}px)`
      }
      for (const el of box.querySelectorAll<HTMLElement>('[data-at]')) {
        const [ax, ay] = el.dataset.at!.split(',').map(Number)
        el.style.transform = `translate(${X(ax).toFixed(1)}px, ${(Y(ay)).toFixed(1)}px)`
      }
    }
    raf = requestAnimationFrame(frame)
    return () => { cancelAnimationFrame(raf); ro.disconnect() }
  }, [])

  // ---- 点击与彩蛋 ----
  const pick = (clientX: number, clientY: number) => {
    const r = canvas.current!.getBoundingClientRect()
    const { s, dx, dy } = view.current
    const mx = (clientX - r.left - dx) / s
    const my = (clientY - r.top - dy) / s
    const rows = [...movers.current.entries()].filter(([, m]) => m.alpha > 0.3).sort((a, b) => b[1].pos[1] - a[1].pos[1])
    for (const [id, m] of rows) if (Math.abs(mx - m.pos[0]) < 8 && my > m.pos[1] - 25 && my < m.pos[1] + 2) return { type: 'actor' as const, id }
    if (live.current.shadow && Math.abs(mx - SHADOW_AT[0]) < 9 && my > SHADOW_AT[1] - 27 && my < SHADOW_AT[1]) return { type: 'shadow' as const }
    if (Math.abs(mx - CAT[0] - 4) < 8 && my > CAT[1] - 6 && my < CAT[1] + 6) return { type: 'cat' as const }
    if (mx > TOWER.x && mx < TOWER.x + TOWER.w && my > TOWER.y && my < TOWER.y + TOWER.h) return { type: 'tower' as const }
    if (mx > BOARD.x && mx < BOARD.x + BOARD.w && my > BOARD.y && my < BOARD.y + BOARD.h) return { type: 'board' as const }
    return null
  }

  const onClick = (event: React.PointerEvent) => {
    if (!live.current.interactive) return
    const hit = pick(event.clientX, event.clientY)
    if (!hit) return
    if (hit.type === 'actor') {
      live.current.onActorClick?.(hit.id)
      const lines = castById(hit.id)?.lines
      if (lines) say(lines[Math.floor(Math.random() * lines.length)], hit.id)
      else say('……', hit.id)
    } else if (hit.type === 'tower') {
      bellUntil.current = performance.now() + 1800
      say('……钟声没有响。', undefined, [TOWER.x + TOWER.w / 2, 52], 3000)
    } else if (hit.type === 'board') {
      say(boardNotes[noteIndex.current++ % boardNotes.length], undefined, [BOARD.x + BOARD.w / 2, BOARD.y - 2], 3600)
    } else if (hit.type === 'cat') {
      catHopUntil.current = performance.now() + 450
      say(Math.random() < 0.3 ? '喵……（它似乎在看着档案馆）' : '喵？', undefined, [CAT[0] + 4, CAT[1] - 8], 2200)
    } else {
      say('你已经知道得足够多了。', undefined, SHADOW_AT.map((v, i) => (i ? v - 30 : v)) as Pt, 3600)
    }
  }

  const onMove = (event: React.PointerEvent) => {
    if (!live.current.interactive) return
    canvas.current!.style.cursor = pick(event.clientX, event.clientY) ? 'pointer' : 'default'
  }

  const names = props.actors.filter((a) => !a.hidden)
  return (
    <div ref={host} className={`gx-stage ${props.className ?? ''}`}>
      <canvas ref={canvas} className="gx-stage__canvas" onPointerUp={onClick} onPointerMove={onMove} aria-hidden="true" />
      <div className="gx-stage__overlay" aria-hidden="true">
        {props.interactive && names.map((a) => {
          const accent = castById(a.id)?.accent ?? '#cfd9f2'
          return (
            <div key={a.id} data-aid={a.id} data-kind="tag" className="gx-anchor" style={{ opacity: 0 }}>
              <span className="gx-tag" data-mine={a.mine ? 'true' : undefined} data-selected={props.selectedId === a.id ? 'true' : undefined}
                style={{ ['--accent' as string]: accent }}>{a.mine ? '▼ ' : ''}{a.name}</span>
            </div>
          )
        })}
        {bubbles.map((b) => b.aid
          ? <div key={b.key} data-aid={b.aid} data-kind="bubble" className="gx-anchor" style={{ opacity: 0 }}><span className="gx-bubble">{b.text}</span></div>
          : <div key={b.key} data-at={b.at!.join(',')} className="gx-anchor"><span className="gx-bubble">{b.text}</span></div>)}
      </div>
    </div>
  )
}
