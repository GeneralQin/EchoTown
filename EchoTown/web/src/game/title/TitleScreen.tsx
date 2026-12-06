// 窗口 T：标题页。黑屏 → 碎片飞入拼成像素 Logo → 小镇夜景淡入 → 菜单出现。
// 根节点为 position: fixed 铺满视口（z-index 20），不依赖父容器尺寸。
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { TitleScreenProps } from '../flow'
import PoseLineup from '../PoseLineup'
import NightBackdrop from './NightBackdrop'
import LogoShards from './LogoShards'
import { clamp, prefersReducedMotion, useBox } from './hooks'
import './title.css'

const LINEUP = ['mayor', 'guard', 'resident', 'teacher', 'doctor'].map((id) => ({ id }))
const ITEMS = ['开始游戏', '退出游戏'] as const

const LINK_TEXT = {
  reconnecting: '正在重连服务…',
  disconnected: '服务未连接，仍可点击继续',
} as const

export default function TitleScreen({ onStart, connection }: TitleScreenProps) {
  const reduce = useMemo(prefersReducedMotion, [])
  const rootRef = useRef<HTMLElement>(null)
  const slotRef = useRef<HTMLDivElement>(null)
  const btnRefs = useRef<(HTMLButtonElement | null)[]>([])
  const backRef = useRef<HTMLButtonElement>(null)
  const [skip, setSkip] = useState(false)
  const [assembled, setAssembled] = useState(reduce)
  const [bgShown, setBgShown] = useState(reduce)
  const [bell, setBell] = useState(0)
  const [sel, setSel] = useState(0)
  const [exited, setExited] = useState(false)
  const box = useBox(rootRef)

  // 背景在 Logo 拼到一半时开始淡入；跳过时立刻淡入
  useEffect(() => {
    if (bgShown) return
    const id = window.setTimeout(() => setBgShown(true), skip ? 60 : 1900)
    return () => window.clearTimeout(id)
  }, [bgShown, skip])

  const onAssembled = useCallback(() => {
    setAssembled(true)
    setBgShown(true)
    setBell((n) => n + 1)
  }, [])

  const activate = useCallback((index: number) => {
    if (index === 0) onStart()
    else setExited(true)
  }, [onStart])

  // 键盘：开场期间任意键跳过；之后上下选择、回车确认；彩蛋页 Esc 返回
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return
      if (exited) {
        if (event.key === 'Escape') { event.preventDefault(); setExited(false) }
        return
      }
      if (!assembled) {
        if (['Shift', 'Tab', 'Control', 'Alt', 'Meta'].includes(event.key)) return
        event.preventDefault()
        setSkip(true)
        return
      }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault()
        const next = (sel + (event.key === 'ArrowDown' ? 1 : ITEMS.length - 1)) % ITEMS.length
        setSel(next)
        btnRefs.current[next]?.focus({ preventScroll: true })
      } else if (event.key === 'Enter' || event.key === ' ') {
        const focused = document.activeElement
        if (focused && btnRefs.current.includes(focused as HTMLButtonElement)) return // 按钮自己会处理
        event.preventDefault()
        activate(sel)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [activate, assembled, exited, sel])

  // 进入彩蛋页后把焦点放到「回到标题」
  useEffect(() => {
    if (exited) backRef.current?.focus({ preventScroll: true })
  }, [exited])

  const closeEgg = () => {
    setExited(false)
    setSel(1)
    window.setTimeout(() => btnRefs.current[1]?.focus({ preventScroll: true }), 0)
  }

  // 前景角色的放大倍数：随视口高/宽自适应
  // 手机上五个角色之间让出 4px 重叠（见 title.css），所以每人按 122px 估宽
  const scale = clamp(Math.min(Math.floor((box.h - 400) / 37), Math.floor((box.w - 16) / (box.w <= 600 ? 122 : 132))), 2, 6)

  return (
    <main
      ref={rootRef}
      className="tt-root"
      data-assembled={assembled ? 'true' : 'false'}
      onPointerDown={() => { if (!assembled) setSkip(true) }}
    >
      <NightBackdrop shown={bgShown} bellKey={bell} />
      <div className="tt-veil" aria-hidden="true" />
      <LogoShards slotRef={slotRef} skip={skip} instant={reduce} onAssembled={onAssembled} />

      <div className="tt-stage" inert={exited}>
        <div className="tt-top">
          <h1 className="tt-sr">Echo Town 回声小镇</h1>
          <div ref={slotRef} className="tt-logo-slot" aria-hidden="true" />
          <p className="tt-sub" data-on={assembled ? 'true' : 'false'} aria-hidden="true">回 声 小 镇</p>
          <nav className="tt-menu" data-on={assembled ? 'true' : 'false'} aria-label="主菜单">
            {ITEMS.map((label, i) => (
              <button
                key={label}
                ref={(el) => { btnRefs.current[i] = el }}
                type="button"
                className="tt-btn"
                data-sel={sel === i ? 'true' : 'false'}
                tabIndex={assembled ? 0 : -1}
                onMouseEnter={() => setSel(i)}
                onFocus={() => setSel(i)}
                onClick={() => activate(i)}
              >
                <span>{label}</span>
              </button>
            ))}
          </nav>
        </div>
        <PoseLineup
          actors={LINEUP}
          scale={scale}
          className={`tt-cast${assembled ? ' is-on' : ''}`}
        />
      </div>
      <div className="tt-ground" aria-hidden="true" />

      <p className="tt-hint" aria-hidden="true">
        {assembled ? <><span className="tt-hint__keys">↑ ↓ 选择　Enter 确认</span><span className="tt-hint__touch">轻触选择</span></> : '点击任意处跳过'}
      </p>

      {connection && connection !== 'connected' && (
        <div className="tt-link" role="status" data-state={connection}>
          <i aria-hidden="true" />{LINK_TEXT[connection]}
        </div>
      )}

      {exited && (
        <div className="tt-egg" role="dialog" aria-modal="true" aria-label="回声仍在继续">
          <div className="tt-egg__echo" aria-hidden="true">
            <span>回声仍在继续……</span><span>回声仍在继续……</span><span>回声仍在继续……</span>
          </div>
          <p className="tt-egg__text">回声仍在继续……</p>
          <button ref={backRef} type="button" className="tt-btn tt-egg__back" data-sel="true" onClick={closeEgg}>
            <span>回到标题</span>
          </button>
        </div>
      )}
    </main>
  )
}
