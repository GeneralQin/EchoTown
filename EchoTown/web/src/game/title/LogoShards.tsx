// 窗口 T：Logo 碎片拼合。把粗体文字渲染成点阵，每个像素块从屏幕外旋转着飞到位置。
// 画布铺满整个标题页（碎片要从屏幕外飞来），目标位置取自 slotRef 元素的实际矩形。
import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'
import { clamp } from './hooks'

interface Props {
  slotRef: RefObject<HTMLElement | null>
  /** 变为 true 时立刻拼合完成 */
  skip: boolean
  /** 不播放动画，直接显示最终态（prefers-reduced-motion） */
  instant: boolean
  onAssembled: () => void
  /** 开场后多久开始飞入，秒 */
  startDelay?: number
  /** 从第一块开始飞到最后一块落位的总时长，秒 */
  duration?: number
}

type RGB = [number, number, number]
interface Cell { gx: number; gy: number; layer: 0 | 1 | 2; rgb: RGB }
interface Sheet { W: number; H: number; cs: number; ox: number; oy: number; cells: Cell[] }
interface Shard {
  tx: number; ty: number
  sx: number; sy: number
  swirl: number; spin: number
  delay: number; dur: number
  stretchX: number; stretchY: number; grow: number
  from: RGB; to: RGB; layer: 0 | 1 | 2
}

const FONT = '"Arial Black","Segoe UI Black",Impact,"Microsoft YaHei UI",sans-serif'
const FLIGHT: RGB[] = [[255, 93, 115], [255, 209, 102], [6, 214, 160], [76, 201, 240], [179, 136, 255], [255, 158, 74]]
const STOPS: { at: number; rgb: RGB }[] = [
  { at: 0, rgb: [255, 246, 214] }, { at: 0.35, rgb: [255, 211, 94] }, { at: 0.7, rgb: [255, 166, 61] }, { at: 1, rgb: [224, 102, 47] },
]
const OUTLINE: RGB = [26, 15, 58]
const SHADOW: RGB = [8, 6, 32]

const mix = (a: RGB, b: RGB, k: number): RGB => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k]
const css = (c: RGB) => `rgb(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])})`
function gradient(t: number): RGB {
  const k = clamp(t, 0, 1)
  for (let i = 1; i < STOPS.length; i++) {
    if (k <= STOPS[i].at) return mix(STOPS[i - 1].rgb, STOPS[i].rgb, (k - STOPS[i - 1].at) / (STOPS[i].at - STOPS[i - 1].at))
  }
  return STOPS[STOPS.length - 1].rgb
}

function rng(seed: number) {
  let s = seed | 0
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** 把「ECHO TOWN」渲染成点阵。宽屏单行，窄屏两行。 */
function buildSheet(slotW: number, slotH: number, dpr: number): Sheet | null {
  const W = Math.round(slotW * dpr)
  const H = Math.round(slotH * dpr)
  if (W < 24 || H < 12) return null
  const two = slotW / slotH < 3
  const lines = two ? ['ECHO', 'TOWN'] : ['ECHO TOWN']
  const cv = document.createElement('canvas')
  cv.width = W
  cv.height = H
  const ctx = cv.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  const lineH = H / lines.length
  let fs = lineH * 0.9
  ctx.font = `900 ${fs}px ${FONT}`
  const widest = Math.max(...lines.map((l) => ctx.measureText(l).width))
  if (widest > W * 0.96) fs *= (W * 0.96) / widest
  ctx.font = `900 ${fs}px ${FONT}`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'alphabetic'
  const asc = ctx.measureText('H').actualBoundingBoxAscent || fs * 0.72
  ctx.fillStyle = '#fff'
  ctx.strokeStyle = '#fff'
  ctx.lineJoin = 'round'
  ctx.lineWidth = fs * 0.05
  lines.forEach((line, i) => {
    const y = lineH * (i + 0.5) + asc / 2
    ctx.strokeText(line, W / 2, y)
    ctx.fillText(line, W / 2, y)
  })
  const px = ctx.getImageData(0, 0, W, H).data

  const cs = Math.max(2, Math.round(W / (two ? 62 : 132)))
  const cols = Math.floor(W / cs)
  const rows = Math.floor(H / cs)
  const ox = Math.round((W - cols * cs) / 2)
  const oy = Math.round((H - rows * cs) / 2)
  const lit = new Uint8Array(cols * rows)
  for (let gy = 0; gy < rows; gy++) {
    for (let gx = 0; gx < cols; gx++) {
      const sx = Math.min(W - 1, ox + gx * cs + (cs >> 1))
      const sy = Math.min(H - 1, oy + gy * cs + (cs >> 1))
      if (px[(sy * W + sx) * 4 + 3] > 120) lit[gy * cols + gx] = 1
    }
  }
  const isLit = (gx: number, gy: number) => gx >= 0 && gy >= 0 && gx < cols && gy < rows && lit[gy * cols + gx] === 1

  // 每行字各自做渐变，需要各组的行范围
  const mid = two ? rows / 2 : Infinity
  const rowMin = [Infinity, Infinity]
  const rowMax = [-Infinity, -Infinity]
  for (let gy = 0; gy < rows; gy++) {
    for (let gx = 0; gx < cols; gx++) {
      if (!isLit(gx, gy)) continue
      const g = gy < mid ? 0 : 1
      rowMin[g] = Math.min(rowMin[g], gy)
      rowMax[g] = Math.max(rowMax[g], gy)
    }
  }

  const cells: Cell[] = []
  for (let gy = 0; gy < rows; gy++) {
    for (let gx = 0; gx < cols; gx++) {
      if (isLit(gx, gy)) {
        const g = gy < mid ? 0 : 1
        let rgb = gradient((gy - rowMin[g]) / Math.max(1, rowMax[g] - rowMin[g]))
        if (!isLit(gx, gy - 1)) rgb = mix(rgb, [255, 255, 255], 0.4)
        else if (!isLit(gx, gy + 1)) rgb = mix(rgb, [58, 18, 68], 0.38)
        cells.push({ gx, gy, layer: 2, rgb })
        continue
      }
      let near = false
      for (let dy = -1; dy <= 1 && !near; dy++) for (let dx = -1; dx <= 1; dx++) if ((dx || dy) && isLit(gx + dx, gy + dy)) { near = true; break }
      if (near) { cells.push({ gx, gy, layer: 1, rgb: OUTLINE }); continue }
      if (isLit(gx - 2, gy - 2) || isLit(gx - 3, gy - 3) || isLit(gx - 2, gy - 3) || isLit(gx - 3, gy - 2)) cells.push({ gx, gy, layer: 0, rgb: SHADOW })
    }
  }
  cells.sort((a, b) => a.layer - b.layer)
  return { W, H, cs, ox, oy, cells }
}

function paintStill(sheet: Sheet): HTMLCanvasElement {
  const cv = document.createElement('canvas')
  cv.width = sheet.W
  cv.height = sheet.H
  const ctx = cv.getContext('2d')!
  for (const c of sheet.cells) {
    ctx.globalAlpha = c.layer === 0 ? 0.5 : 1
    ctx.fillStyle = css(c.rgb)
    ctx.fillRect(sheet.ox + c.gx * sheet.cs, sheet.oy + c.gy * sheet.cs, sheet.cs, sheet.cs)
  }
  return cv
}

const easeOut = (x: number) => 1 - Math.pow(1 - x, 3)

export default function LogoShards({ slotRef, skip, instant, onAssembled, startDelay = 0.7, duration = 2.5 }: Props) {
  const cvRef = useRef<HTMLCanvasElement>(null)
  const skipRef = useRef(skip)
  skipRef.current = skip
  const doneRef = useRef(onAssembled)
  doneRef.current = onAssembled

  useEffect(() => {
    const cv = cvRef.current!
    const ctx = cv.getContext('2d')!
    let dpr = 1
    let cw = 1
    let ch = 1
    let sheet: Sheet | null = null
    let still: HTMLCanvasElement | null = null
    let shards: Shard[] = []
    let key = ''
    let raf = 0
    let finished = false
    let doneAt = 0
    let t0 = performance.now()
    const spread = duration * 0.45
    const flight = duration - spread
    const endAt = startDelay + duration

    const rebuild = (slot: DOMRect) => {
      const k = `${Math.round(slot.width)}x${Math.round(slot.height)}@${dpr}`
      if (k === key) return
      key = k
      sheet = buildSheet(slot.width, slot.height, dpr)
      still = sheet ? paintStill(sheet) : null
      shards = []
      if (!sheet) return
      const rnd = rng(7131)
      const R = Math.hypot(cw, ch) / 2
      shards = sheet.cells.map((c) => {
        const ang = rnd() * Math.PI * 2
        const dist = R * (1.08 + rnd() * 0.5)
        return {
          tx: sheet!.ox + c.gx * sheet!.cs + sheet!.cs / 2,
          ty: sheet!.oy + c.gy * sheet!.cs + sheet!.cs / 2,
          sx: cw / 2 + Math.cos(ang) * dist, sy: ch / 2 + Math.sin(ang) * dist,
          swirl: (rnd() - 0.5) * 0.7,
          spin: (rnd() < 0.5 ? -1 : 1) * Math.PI * (2 + rnd() * 5),
          delay: rnd() * spread, dur: flight * (0.85 + rnd() * 0.3),
          stretchX: 0.6 + rnd() * 1.1, stretchY: 0.6 + rnd() * 1.1, grow: 0.6 + rnd() * 1.8,
          from: FLIGHT[Math.floor(rnd() * FLIGHT.length)], to: c.rgb, layer: c.layer,
        }
      })
    }

    const layout = () => {
      dpr = Math.min(2, window.devicePixelRatio || 1)
      cw = Math.max(1, Math.round(cv.clientWidth * dpr))
      ch = Math.max(1, Math.round(cv.clientHeight * dpr))
      if (cv.width !== cw || cv.height !== ch) { cv.width = cw; cv.height = ch }
    }

    const draw = (t: number) => {
      layout()
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, cw, ch)
      const slotEl = slotRef.current
      if (!slotEl) return
      const sr = slotEl.getBoundingClientRect()
      const cr = cv.getBoundingClientRect()
      rebuild(sr)
      if (!sheet || !still) return
      const offX = Math.round((sr.left - cr.left) * dpr)
      const offY = Math.round((sr.top - cr.top) * dpr)
      const assembled = t >= endAt
      const lt = t - startDelay

      if (assembled || instant) {
        // 暖色光晕
        const gx = offX + sheet.W / 2
        const gy = offY + sheet.H / 2
        const since = instant ? 99 : t - doneAt
        const pulse = 0.9 + 0.1 * Math.sin(t * 1.4)
        ctx.globalCompositeOperation = 'lighter'
        const g = ctx.createRadialGradient(gx, gy, 0, gx, gy, sheet.W * 0.5)
        g.addColorStop(0, `rgba(255,170,70,${(0.1 * pulse * Math.min(1, since + 0.2)).toFixed(3)})`)
        g.addColorStop(1, 'rgba(255,170,70,0)')
        ctx.setTransform(1, 0, 0, 0.42, 0, gy * 0.58)
        ctx.fillStyle = g
        ctx.fillRect(gx - sheet.W * 0.5, gy - sheet.W * 0.5, sheet.W, sheet.W)
        ctx.setTransform(1, 0, 0, 1, 0, 0)
        ctx.globalCompositeOperation = 'source-over'
        ctx.imageSmoothingEnabled = false
        ctx.drawImage(still, offX, offY)
        if (instant) return
        // 落位闪光 + 周期性的扫光
        let flash = 0
        if (since < 0.45) flash = 0.6 * (1 - since / 0.45)
        const cyc = 6
        const ph = (since - 1.2) % cyc
        const sweeping = since > 1.2 && ph >= 0 && ph < 1.2
        if (flash > 0 || sweeping) {
          const p = sweeping ? -0.15 + (ph / 1.2) * 1.3 : 0
          const span = sheet.W + sheet.H * 0.6
          for (const c of sheet.cells) {
            if (c.layer !== 2) continue
            let a = flash
            if (sweeping) {
              const u = (c.gx * sheet.cs + c.gy * sheet.cs * 0.6) / span
              a = Math.max(a, Math.max(0, 1 - Math.abs(u - p) / 0.07) * 0.6)
            }
            if (a < 0.02) continue
            ctx.fillStyle = `rgba(255,255,255,${a.toFixed(3)})`
            ctx.fillRect(offX + sheet.ox + c.gx * sheet.cs, offY + sheet.oy + c.gy * sheet.cs, sheet.cs, sheet.cs)
          }
        }
        return
      }

      if (lt < 0) return
      const cs = sheet.cs
      for (const s of shards) {
        const raw = clamp((lt - s.delay) / s.dur, 0, 1)
        const e = easeOut(raw)
        const left = 1 - e
        const alpha = s.layer === 0 ? 0.5 : 1
        ctx.globalAlpha = alpha
        if (raw >= 1) {
          ctx.fillStyle = css(s.to)
          ctx.fillRect(offX + s.tx - cs / 2, offY + s.ty - cs / 2, cs, cs)
          continue
        }
        const x = s.sx + (offX + s.tx - s.sx) * e
        const y = s.sy + (offY + s.ty - s.sy) * e
        const bend = Math.sin(Math.PI * e) * s.swirl
        const px = x + (offY + s.ty - s.sy) * -bend * 0.35
        const py = y + (offX + s.tx - s.sx) * bend * 0.35
        const grow = 1 + s.grow * left
        const w = cs * grow * (1 + (s.stretchX - 1) * left)
        const h = cs * grow * (1 + (s.stretchY - 1) * left)
        const col = s.layer === 0 ? s.to : mix(s.from, s.to, clamp((e - 0.55) / 0.45, 0, 1))
        ctx.fillStyle = css(col)
        ctx.save()
        ctx.translate(px, py)
        ctx.rotate(s.spin * left)
        ctx.fillRect(-w / 2, -h / 2, w, h)
        ctx.restore()
      }
      ctx.globalAlpha = 1
    }

    const finish = (t: number) => {
      if (finished) return
      finished = true
      doneAt = t
      doneRef.current()
    }

    layout()
    if (instant) {
      draw(endAt)
      const ro = new ResizeObserver(() => draw(endAt))
      ro.observe(cv)
      return () => ro.disconnect()
    }

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame)
      let t = (now - t0) / 1000
      if (skipRef.current && t < endAt) { t0 -= (endAt - t) * 1000; t = endAt }
      if (t >= endAt) finish(t)
      draw(t)
    }
    raf = requestAnimationFrame(frame)
    return () => cancelAnimationFrame(raf)
  }, [instant, slotRef, startDelay, duration])

  return <canvas ref={cvRef} className="tt-logo-canvas" aria-hidden="true" />
}
