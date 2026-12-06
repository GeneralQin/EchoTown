// 角色摆姿势：不带地图，把精灵按整数倍放大排成一排，带轻微呼吸动画。供标题页/选角页使用。
// 归窗口 M 维护。精灵 id 见 sprites.ts（mayor guard resident teacher doctor elder youth）。
import { useEffect, useRef } from 'react'
import { castById } from './cast'
import type { PoseName } from './cast'
import { SPRITE_H, SPRITE_W, spriteCanvas } from './sprites'
import type { SpriteId } from './sprites'
import './stage.css'

export interface PoseLineupProps {
  actors: { id: string; pose?: PoseName }[]
  /** 整数放大倍数，默认 6 */
  scale?: number
  className?: string
}

const SHADOW_ROWS = 3

function Figure({ id, pose, scale, index }: { id: string; pose?: PoseName; scale: number; index: number }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current!
    const ctx = cv.getContext('2d')!
    const reduce = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches
    const usePose = pose ?? castById(id)?.pose ?? 'idle'
    const phase = index * 0.7
    let shown = -1
    let raf = 0
    const draw = (frame: number) => {
      ctx.clearRect(0, 0, cv.width, cv.height)
      ctx.imageSmoothingEnabled = false
      // 脚下影子
      ctx.fillStyle = 'rgba(0,0,0,.4)'
      ctx.beginPath()
      ctx.ellipse((SPRITE_W / 2) * scale, (SPRITE_H - 3) * scale + scale, 9 * scale, 2.4 * scale, 0, 0, Math.PI * 2)
      ctx.fill()
      ctx.drawImage(spriteCanvas(id as SpriteId, usePose, frame, false), 0, 0, SPRITE_W * scale, SPRITE_H * scale)
    }
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick)
      const frame = reduce ? 0 : Math.floor((now / 1000) * 1.6 + phase) % 4
      if (frame !== shown) { shown = frame; draw(frame) }
    }
    draw(0)
    shown = 0
    if (!reduce) raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [id, pose, scale, index])
  return (
    <canvas
      ref={ref}
      className="gx-pose__fig"
      width={SPRITE_W * scale}
      height={(SPRITE_H + SHADOW_ROWS) * scale}
      style={{ width: SPRITE_W * scale, height: (SPRITE_H + SHADOW_ROWS) * scale }}
    />
  )
}

export default function PoseLineup({ actors, scale = 6, className }: PoseLineupProps) {
  const k = Math.max(1, Math.round(scale))
  return (
    <div className={`gx-pose ${className ?? ''}`} aria-hidden="true">
      {actors.map((a, i) => <Figure key={a.id} id={a.id} pose={a.pose} scale={k} index={i} />)}
    </div>
  )
}
