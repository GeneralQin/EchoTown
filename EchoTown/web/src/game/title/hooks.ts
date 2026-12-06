// 窗口 T：标题页与选角页共用的小工具。
import { useLayoutEffect, useState } from 'react'
import type { RefObject } from 'react'

export interface Box { w: number; h: number }

/** 跟踪元素的内容尺寸（挂载时同步读取一次，之后随 ResizeObserver 更新）。 */
export function useBox(ref: RefObject<HTMLElement | null>): Box {
  const [box, setBox] = useState<Box>({ w: 0, h: 0 })
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const read = () => {
      const w = el.clientWidth
      const h = el.clientHeight
      setBox((old) => (old.w === w && old.h === h ? old : { w, h }))
    }
    read()
    const ro = new ResizeObserver(read)
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref])
  return box
}

export const prefersReducedMotion = () =>
  typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
