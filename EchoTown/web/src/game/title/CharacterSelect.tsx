// 窗口 T：选角页。五张角色卡，只有 selectableIds 里的可选；其余置灰、标「后续开放」。
// 可访问名称约定（server/browser-check.cjs 依赖）：居民卡 =「居民」，教师卡 =「教师」，按钮 =「准备」，文本「x / y 已准备」。
import { useMemo, useRef } from 'react'
import type { CharacterSelectProps } from '../flow'
import { CAST } from '../cast'
import PoseLineup from '../PoseLineup'
import NightBackdrop from './NightBackdrop'
import { useBox } from './hooks'
import './title.css'

function Lock() {
  return (
    <svg viewBox="0 0 11 12" aria-hidden="true" shapeRendering="crispEdges">
      <path fill="currentColor" d="M3 0h5v1h1v4h2v7H0V5h2V1h1zm1 2v3h3V2z" fillRule="evenodd" />
    </svg>
  )
}

export default function CharacterSelect({
  selectableIds, seatOwner, readyCount, requiredPlayers, meReady, busy, connection, error, onPick, onReady, onBack, onLeave,
}: CharacterSelectProps) {
  const rootRef = useRef<HTMLElement>(null)
  const box = useBox(rootRef)
  const narrow = box.w > 0 && box.w < 640
  const scale = narrow || (box.h > 0 && box.h < 460) ? 2 : box.h > 0 && box.h < 700 ? 4 : 6

  const online = connection === 'connected'
  const locked = busy || !online
  const hasSeat = useMemo(() => Object.values(seatOwner).includes('me'), [seatOwner])
  const canReady = hasSeat && !meReady && !locked

  let hint = ''
  let warn = false
  if (!online) { hint = connection === 'reconnecting' ? '正在重连服务，暂时不能操作…' : '服务未连接，暂时不能操作'; warn = true }
  else if (busy) hint = '处理中，请稍候…'
  else if (meReady) hint = '已准备，等待另一位玩家'
  else if (!hasSeat) hint = '先选择一个角色，再点击准备'
  else hint = '确认后点击准备，两位玩家都准备好才会开始'

  const need = Math.max(0, requiredPlayers)
  const filled = Math.min(need, Math.max(0, readyCount))

  return (
    <main ref={rootRef} className="cs-root">
      <NightBackdrop dim={0.34} />
      <div className="cs-scroll">
        <header className="cs-head">
          <p className="cs-eyebrow">ECHO TOWN</p>
          <h1 className="cs-title">选择你的角色</h1>
          <p className="cs-lead">今晚，小镇上有五个人，两个人由你们来扮演。</p>
        </header>

        <ul className="cs-cards" aria-label="角色">
          {CAST.map((c) => {
            const open = selectableIds.includes(c.id)
            const owner = seatOwner[c.id]
            const mine = open && owner === 'me'
            const taken = open && owner === 'other'
            const lockedRole = !open
            const status = lockedRole ? '后续开放' : mine ? '已选择' : taken ? '已占用' : '点击选择'
            const kind = lockedRole ? 'locked' : mine ? 'me' : taken ? 'other' : 'free'
            const descId = `cs-desc-${c.id}`
            const disabled = lockedRole || taken || locked
            return (
              <li key={c.id}>
                <button
                  type="button"
                  className="cs-card"
                  style={{ ['--accent' as string]: c.accent }}
                  data-char={c.id}
                  data-locked={lockedRole ? 'true' : undefined}
                  data-owner={mine ? 'me' : taken ? 'other' : undefined}
                  aria-label={lockedRole ? `${c.name}（后续开放）` : c.name}
                  aria-describedby={descId}
                  aria-pressed={open ? mine : undefined}
                  disabled={disabled}
                  onClick={() => { if (!mine && !disabled) onPick(c.id) }}
                >
                  <span className="cs-portrait" aria-hidden="true">
                    <PoseLineup className="cs-fig" actors={[{ id: c.id, pose: mine ? 'wave' : c.pose }]} scale={scale} />
                  </span>
                  <span className="cs-info" aria-hidden="true">
                    <span className="cs-name">{c.name}</span>
                    <span className="cs-role">{c.role}</span>
                    <span className="cs-tag">{c.tagline}</span>
                  </span>
                  <span className="cs-chip" data-kind={kind} aria-hidden="true">
                    {lockedRole && <Lock />}{status}
                  </span>
                  <span id={descId} hidden>{c.role}，{c.tagline}。{status}。</span>
                </button>
              </li>
            )
          })}
        </ul>

        <footer className="cs-foot">
          <div className="cs-actions">
            <button type="button" className="cs-btn" disabled={locked} onClick={onBack}>返回</button>
            {onLeave && hasSeat && !meReady && <button type="button" className="cs-btn" disabled={locked} onClick={onLeave}>取消选择</button>}
          </div>
          <div className="cs-foot__mid">
            <span className="cs-count">
              <span className="cs-pips" aria-hidden="true">
                {Array.from({ length: need }, (_, i) => <i key={i} data-on={i < filled ? 'true' : 'false'} />)}
              </span>
              <span>{`${readyCount} / ${requiredPlayers} 已准备`}</span>
            </span>
            <span className="cs-hint" data-warn={warn ? 'true' : 'false'} role="status">{hint}</span>
            {error ? <p className="cs-alert" role="alert">{error}</p> : null}
          </div>
          <div className="cs-actions cs-actions--end">
            <button type="button" className="cs-btn cs-btn--go" data-done={meReady ? 'true' : 'false'} disabled={!canReady} onClick={onReady}>
              {meReady ? '已准备' : '准备'}
            </button>
          </div>
        </footer>
      </div>
    </main>
  )
}
