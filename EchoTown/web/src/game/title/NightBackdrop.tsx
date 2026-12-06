// 窗口 T：夜色背景。小镇地图（慢速平移）+ 天空/月亮/星/雾/落叶/萤火/闪电/钟声光晕 + 噪点与暗角。
// 父级用 position:absolute; inset:0 的容器放置本组件即可，本组件自身撑满父级。
import { useEffect, useRef } from 'react'
import TownStage from '../TownStage'
import { prefersReducedMotion } from './hooks'

interface Props {
  /** 为 true 时整体淡入（标题页开场用），默认 true */
  shown?: boolean
  /** 额外压暗 0–1（选角页用） */
  dim?: number
  /** 是否出现偶发闪电与钟声光晕，默认 true */
  effects?: boolean
  /** 值变化时立刻触发一次钟声光晕（Logo 拼合完成时用） */
  bellKey?: number
}

let noiseUrl = ''
function noiseTile() {
  if (noiseUrl) return noiseUrl
  const cv = document.createElement('canvas')
  cv.width = 96
  cv.height = 96
  const ctx = cv.getContext('2d')
  if (!ctx) return ''
  const img = ctx.createImageData(96, 96)
  for (let i = 0; i < img.data.length; i += 4) {
    const v = Math.random() < 0.5 ? 0 : 255
    img.data[i] = img.data[i + 1] = img.data[i + 2] = v
    img.data[i + 3] = Math.random() * 70
  }
  ctx.putImageData(img, 0, 0)
  noiseUrl = cv.toDataURL('image/png')
  return noiseUrl
}

function mulberry(seed: number) {
  let s = seed | 0
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function glowSprite(rgb: string, size = 64) {
  const cv = document.createElement('canvas')
  cv.width = cv.height = size
  const ctx = cv.getContext('2d')!
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2)
  g.addColorStop(0, `rgba(${rgb},1)`)
  g.addColorStop(0.25, `rgba(${rgb},.45)`)
  g.addColorStop(1, `rgba(${rgb},0)`)
  ctx.fillStyle = g
  ctx.fillRect(0, 0, size, size)
  return cv
}

function fogSprite() {
  const cv = document.createElement('canvas')
  cv.width = 256
  cv.height = 128
  const ctx = cv.getContext('2d')!
  ctx.save()
  ctx.translate(128, 64)
  ctx.scale(1, 0.5)
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, 128)
  g.addColorStop(0, 'rgba(170,178,236,.55)')
  g.addColorStop(0.5, 'rgba(150,160,222,.22)')
  g.addColorStop(1, 'rgba(140,150,215,0)')
  ctx.fillStyle = g
  ctx.fillRect(-128, -128, 256, 256)
  ctx.restore()
  return cv
}

// 像素月亮：25×25 格，左上受光，带几处环形山。
const MOON_R = 12
function moonSprite() {
  const n = MOON_R * 2 + 1
  const cv = document.createElement('canvas')
  cv.width = cv.height = n
  const ctx = cv.getContext('2d')!
  const craters: [number, number, number][] = [[-4, -4, 3], [4, 2, 4], [-2, 6, 2], [6, -5, 2], [-7, 2, 2]]
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const dx = x - MOON_R
      const dy = y - MOON_R
      const d = Math.hypot(dx, dy)
      if (d > MOON_R + 0.2) continue
      const lit = 1 - (dx * 0.55 + dy * 0.45 + MOON_R) / (MOON_R * 2) // 0（右下）~1（左上）
      let col = lit > 0.62 ? '#f3f6ff' : lit > 0.42 ? '#d6dffa' : lit > 0.22 ? '#b2bfea' : '#8795cc'
      if (d > MOON_R - 1.2 && lit < 0.5) col = '#7684bd'
      for (const [cx, cy, cr] of craters) {
        const cd = Math.hypot(dx - cx, dy - cy)
        if (cd < cr) col = cd > cr - 1.1 ? '#9fb0e0' : '#aab8e6'
      }
      ctx.fillStyle = col
      ctx.fillRect(x, y, 1, 1)
    }
  }
  return cv
}

export default function NightBackdrop({ shown = true, dim = 0, effects = true, bellKey = 0 }: Props) {
  const cvRef = useRef<HTMLCanvasElement>(null)
  const fx = useRef<{ bell: () => void } | null>(null)
  const reduce = prefersReducedMotion()

  useEffect(() => {
    const cv = cvRef.current!
    const ctx = cv.getContext('2d')!
    const rnd = mulberry(20261205)
    const moon = moonSprite()
    const fog = fogSprite()
    const warm = glowSprite('255,226,120')
    let w = 1
    let h = 1
    let dpr = 1
    let raf = 0

    const stars = Array.from({ length: 96 }, () => ({ x: rnd(), y: Math.pow(rnd(), 1.5) * 0.4, p: rnd() * 6, big: rnd() < 0.18 }))
    const fogs = Array.from({ length: 6 }, (_, i) => ({ x: rnd(), y: 0.1 + i * 0.15 + rnd() * 0.05, sc: 0.8 + rnd() * 0.9, v: (5 + rnd() * 9) * (i % 3 === 1 ? -1 : 1), a: 0.18 + rnd() * 0.14 }))
    const flies = Array.from({ length: 22 }, () => ({ x: rnd(), y: 0.4 + rnd() * 0.55, f1: 0.3 + rnd() * 0.5, f2: 0.25 + rnd() * 0.45, p: rnd() * 6, q: rnd() * 6, g: 0.8 + rnd() * 1.4, amp: 18 + rnd() * 34, vx: (rnd() - 0.5) * 6 }))
    const leaves = Array.from({ length: 24 }, () => ({ x: rnd(), y: rnd(), vx: 20 + rnd() * 26, vy: 14 + rnd() * 20, p: rnd() * 6, c: ['#7a4a2a', '#9a6a34', '#5e3a22', '#6b5a2e', '#a05a2c'][Math.floor(rnd() * 5)] }))

    let nextFlash = 5.5
    let nextBell = 11.5
    let flashAt = -99
    let bellAt = -99
    let bolt: { x: number; y: number }[] = []

    const makeBolt = () => {
      const pts = [{ x: w * (0.1 + rnd() * 0.8), y: 0 }]
      const endY = h * (0.34 + rnd() * 0.16)
      while (pts[pts.length - 1].y < endY) {
        const last = pts[pts.length - 1]
        pts.push({ x: last.x + (rnd() - 0.5) * w * 0.05, y: last.y + h * (0.02 + rnd() * 0.035) })
      }
      return pts
    }
    const flash = (t: number) => { flashAt = t; bolt = makeBolt() }
    const bell = (t: number) => { bellAt = t }
    let now0 = performance.now()
    fx.current = { bell: () => bell((performance.now() - now0) / 1000) }

    const render = (t: number, still: boolean) => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)
      ctx.imageSmoothingEnabled = false

      // 星
      for (const s of stars) {
        const fade = 1 - s.y / 0.42
        const tw = still ? 0.8 : 0.55 + 0.45 * Math.sin(t * 1.3 + s.p)
        ctx.fillStyle = `rgba(214,224,255,${(0.75 * fade * tw).toFixed(3)})`
        const sz = s.big ? 2 : 1
        ctx.fillRect(Math.round(s.x * w), Math.round(s.y * h), sz, sz)
      }

      // 月亮与光晕
      const px = Math.max(3, Math.round(Math.min(w, h) / 130))
      const mx = w * (w < 600 ? 0.8 : 0.86)
      const my = h * (w < 600 ? 0.1 : 0.17)
      const halo = px * MOON_R * 5
      ctx.globalCompositeOperation = 'lighter'
      const hg = ctx.createRadialGradient(mx, my, px * MOON_R * 0.6, mx, my, halo)
      hg.addColorStop(0, 'rgba(150,170,245,.26)')
      hg.addColorStop(1, 'rgba(150,170,245,0)')
      ctx.fillStyle = hg
      ctx.fillRect(mx - halo, my - halo, halo * 2, halo * 2)
      ctx.globalCompositeOperation = 'source-over'
      const size = (MOON_R * 2 + 1) * px
      ctx.drawImage(moon, Math.round(mx - size / 2), Math.round(my - size / 2), size, size)

      // 雾（含从月亮前飘过的一两团）
      for (const f of fogs) {
        const bw = 420 * f.sc * (w < 600 ? 0.7 : 1)
        const bh = bw / 2
        const span = w + bw
        const x = still ? f.x * span - bw : (((f.x * span + t * f.v) % span) + span) % span - bw
        ctx.globalAlpha = f.a
        ctx.drawImage(fog, x, f.y * h - bh / 2, bw, bh)
      }
      ctx.globalAlpha = 1

      // 落叶
      for (const l of leaves) {
        const x = still ? l.x * w : (((l.x * w + t * l.vx) % (w + 20)) + w + 20) % (w + 20) - 10
        const y = still ? l.y * h : (((l.y * h + t * l.vy) % (h + 20)) + h + 20) % (h + 20) - 10 + Math.sin(t * 2 + l.p) * 5
        ctx.fillStyle = l.c
        if (Math.floor(t * 3 + l.p) % 2 === 0) ctx.fillRect(Math.round(x), Math.round(y), 4, 2)
        else ctx.fillRect(Math.round(x), Math.round(y), 2, 3)
      }

      // 萤火
      ctx.globalCompositeOperation = 'lighter'
      for (const f of flies) {
        const x = (((f.x * w + t * f.vx) % w) + w) % w + Math.sin(t * f.f1 + f.p) * f.amp
        const y = f.y * h + Math.cos(t * f.f2 + f.q) * f.amp * 0.6
        const a = still ? 0.6 : Math.pow(0.5 + 0.5 * Math.sin(t * f.g + f.p), 2)
        if (a < 0.03) continue
        ctx.globalAlpha = a * 0.85
        ctx.drawImage(warm, x - 12, y - 12, 24, 24)
        ctx.globalAlpha = a
        ctx.fillStyle = '#fff2a8'
        ctx.fillRect(Math.round(x) - 1, Math.round(y) - 1, 2, 2)
      }
      ctx.globalAlpha = 1

      if (!still) {
        // 钟声光晕：几圈暖色涟漪向外扩散
        const bt = t - bellAt
        if (bt >= 0 && bt < 4.2) {
          const cx = w * 0.5
          const cy = h * 0.3
          const reach = Math.max(w, h) * 0.7
          const wash = ctx.createRadialGradient(cx, cy, 0, cx, cy, reach * 0.8)
          wash.addColorStop(0, `rgba(255,205,130,${(0.14 * Math.max(0, 1 - bt / 2.4)).toFixed(3)})`)
          wash.addColorStop(1, 'rgba(255,205,130,0)')
          ctx.fillStyle = wash
          ctx.fillRect(0, 0, w, h)
          for (let k = 0; k < 3; k++) {
            const rt = bt - k * 0.5
            if (rt < 0 || rt > 3.2) continue
            const e = 1 - Math.pow(1 - rt / 3.2, 2)
            ctx.strokeStyle = `rgba(255,214,150,${(0.42 * Math.pow(1 - rt / 3.2, 1.5)).toFixed(3)})`
            ctx.lineWidth = 4 - 3 * e
            ctx.beginPath()
            ctx.arc(cx, cy, e * reach, 0, Math.PI * 2)
            ctx.stroke()
          }
        }
        // 闪电：远处一道细闪 + 两次天光
        const ft = t - flashAt
        if (ft >= 0 && ft < 1) {
          const a1 = Math.exp(-ft * 10)
          const a2 = ft > 0.2 ? 0.7 * Math.exp(-(ft - 0.2) * 9) : 0
          const k = Math.min(1, a1 + a2)
          const g = ctx.createLinearGradient(0, 0, 0, h)
          g.addColorStop(0, `rgba(196,210,255,${(0.42 * k).toFixed(3)})`)
          g.addColorStop(1, `rgba(150,170,240,${(0.12 * k).toFixed(3)})`)
          ctx.fillStyle = g
          ctx.fillRect(0, 0, w, h)
          if (ft < 0.3 && bolt.length > 1) {
            ctx.save()
            ctx.strokeStyle = `rgba(240,246,255,${(1 - ft / 0.3).toFixed(3)})`
            ctx.shadowColor = 'rgba(170,195,255,1)'
            ctx.shadowBlur = 16
            ctx.lineWidth = 2
            ctx.lineJoin = 'round'
            ctx.beginPath()
            bolt.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)))
            ctx.stroke()
            ctx.restore()
          }
        }
      }
      ctx.globalCompositeOperation = 'source-over'
    }

    const resize = () => {
      dpr = Math.min(2, window.devicePixelRatio || 1)
      w = cv.clientWidth || 1
      h = cv.clientHeight || 1
      cv.width = Math.round(w * dpr)
      cv.height = Math.round(h * dpr)
      if (reduce) render(0, true)
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(cv)

    if (!reduce) {
      now0 = performance.now()
      const frame = (now: number) => {
        raf = requestAnimationFrame(frame)
        const t = (now - now0) / 1000
        if (effects && t >= nextFlash) { flash(t); nextFlash = t + 13 + rnd() * 14 }
        if (effects && t >= nextBell) { bell(t); nextBell = t + 19 + rnd() * 12 }
        render(t, false)
      }
      raf = requestAnimationFrame(frame)
    }
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      fx.current = null
    }
  }, [effects, reduce])

  useEffect(() => { if (bellKey > 0) fx.current?.bell() }, [bellKey])

  return (
    <div className="nt-root" data-shown={shown ? 'true' : 'false'} aria-hidden="true">
      <div className="nt-map">
        <TownStage actors={[]} camera={reduce ? { mode: 'overview' } : { mode: 'pan' }} />
      </div>
      <div className="nt-sky" />
      <canvas ref={cvRef} className="nt-atmo" data-role="atmosphere" />
      <div className="nt-tint" />
      {dim > 0 && <div className="nt-dim" style={{ opacity: dim }} />}
      <div className="nt-grain" style={{ backgroundImage: `url(${noiseTile()})` }} />
      <div className="nt-vignette" />
    </div>
  )
}
