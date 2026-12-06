// 游戏页：地图铺满作背景，影院式对话框压在下方，HUD 在四角，透视镜与演示控制是可关闭的抽屉。
// 窗口 G 维护。App.tsx 负责数据与命令，这里只负责布局与舞台编排。
import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import TownStage from '../TownStage'
import type { StageLines } from '../TownStage'
import { ackLine, branchActors, planFor } from '../choreography'
import type { Beat } from '../choreography'
import { MainStory } from '../../main/MainStory'
import type { MainStoryView, StoryBeat, StoryChoice } from '../../main/index'
import type { Connection, Player, World } from '../../network'

const Observer = lazy(() => import('../../adapters/lens'))

const phaseNames = { waiting: '大厅', main: '主线', branch: '分任务', finished: '本局结束' }
const linkNames = { connected: '已连接', reconnecting: '正在重连', disconnected: '连接已断开' }
const CAST_IDS = ['mayor', 'guard', 'resident', 'teacher', 'doctor']

export interface StoryPlayerProps {
  world: World
  connection: Connection
  /** 本机座位；没有座位就是观战者，只读 */
  player?: Player
  /** 本机主线视图；观战者或大厅为 null */
  view: MainStoryView | null
  onChoose: (choice: StoryChoice) => Promise<void>
  /** 服务端数据且处于 branch / finished：透视镜才允许出现 */
  canObserve: boolean
  observing: { run: string; charId?: string } | null
  onObserve: (charId?: string) => void
  onCloseObserver: () => void
  onCommand: (path: string, data?: object) => void
  working: boolean
}

type Panel = 'none' | 'traits' | 'controls'

/** 观战者没有阅读进度，用服务端当前节点推算地图节奏。 */
function spectatorBeat(nodeId: string | null): Beat {
  const round = Number(/(\d)$/.exec(nodeId ?? '')?.[1])
  return round >= 1 && round <= 5 ? (round as 1 | 2 | 3 | 4 | 5) : 'intro'
}

export default function StoryPlayer({ world, connection, player, view, onChoose, canObserve, observing,
  onObserve, onCloseObserver, onCommand, working }: StoryPlayerProps) {
  const [beat, setBeat] = useState<StoryBeat | null>('intro')
  const [panel, setPanel] = useState<Panel>('none')
  const [dialogHeight, setDialogHeight] = useState(0)
  const [ack, setAck] = useState<{ key: string; round: number; charId: string; text: string } | null>(null)
  const dialog = useRef<HTMLDivElement>(null)
  const onBeat = useCallback((next: StoryBeat | null) => setBeat(next), [])

  // 对话框高度 → 镜头避让
  useLayoutEffect(() => {
    const box = dialog.current
    if (!box) { setDialogHeight(0); return }
    const measure = () => setDialogHeight(Math.round(box.getBoundingClientRect().height))
    measure()
    const watcher = new ResizeObserver(measure)
    watcher.observe(box)
    return () => watcher.disconnect()
  }, [Boolean(view)])

  // 提交被确认后，自己的角色头上冒一句氛围短句
  const status = view?.submission.status
  const nodeId = view?.node?.nodeId
  const round = view?.node?.roundIndex
  useEffect(() => {
    if (!view || (status !== 'accepted' && status !== 'waiting_peer') || !nodeId || !round) return
    const text = ackLine(round, view.player.charId)
    if (text) setAck({ key: `ack:${view.runId}:${nodeId}`, round, charId: view.player.charId, text })
  }, [status, nodeId, round, view?.runId])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      if (observing) onCloseObserver()
      else setPanel('none')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [observing, onCloseObserver])

  const inBranch = world.phase === 'branch' || world.phase === 'finished'
  let stageBeat: Beat | null
  if (view) stageBeat = inBranch ? (typeof beat === 'number' ? 'epilogue' : beat) : beat ?? 'intro'
  else stageBeat = inBranch ? null : spectatorBeat(world.main_node_id)

  const cast = world.characters.map((row) => ({
    id: row.char_id, name: row.name, mine: row.char_id === player?.char_id, location: row.location ?? null,
  }))
  const plan = stageBeat === null ? null : planFor(stageBeat, cast)
  const actors = plan ? plan.actors : branchActors(cast)
  const ackLines: StageLines | undefined = ack && ack.key.startsWith(`ack:${world.run_id}:`) && stageBeat === ack.round
    ? { key: ack.key, items: [{ aid: ack.charId, text: ack.text, delay: 150, ms: 3200 }] } : undefined
  const lines = ackLines ?? plan?.lines

  const togglePanel = (next: Panel) => setPanel((current) => (current === next ? 'none' : next))
  const enabled = connection === 'connected' && !working
  const mode = world.branch_ready ? (world.mode === 'live' ? '模型决策' : '规则决策') : null

  return (
    <main className="gx-game" aria-label="游戏页" data-phase={world.phase}>
      <TownStage className="gx-game__stage" actors={actors} camera={plan ? plan.camera : { mode: 'pan' }}
        reserve={{ right: 0, bottom: view ? Math.min(dialogHeight, 420) : 0 }} interactive shadow={plan?.shadow ?? false}
        selectedId={observing?.charId ?? null} lines={lines}
        onActorClick={canObserve ? (id) => { if (CAST_IDS.includes(id)) onObserve(id) } : undefined} />
      <div className="gx-game__vignette" aria-hidden="true" />

      <header className="gx-hud">
        <div className="gx-hud__brand">
          <h1>回声小镇</h1>
          <span className="gx-chip" data-tone="phase">{phaseNames[world.phase]}</span>
          <span className="gx-chip" data-link={connection}>{linkNames[connection]}</span>
          {world.data_source === 'fixture' && <span className="gx-chip" data-tone="warn">技术接线样例</span>}
          {world.data_source === 'server' && world.branch_source === 'fixture' && <span className="gx-chip" data-tone="warn">分任务联调样例</span>}
          {mode && <span className="gx-chip">{mode}</span>}
          {!player && <span className="gx-chip" data-tone="warn">观战中</span>}
        </div>
        <div className="gx-hud__tools">
          {view && <button type="button" className="gx-btn" aria-expanded={panel === 'traits'} onClick={() => togglePanel('traits')}>
            角色性格
          </button>}
          {canObserve && !observing && <button type="button" className="gx-btn" data-primary="true" onClick={() => onObserve()}>
            打开 AI 透视镜
          </button>}
          <button type="button" className="gx-btn" data-danger="true" disabled={!enabled}
            onClick={() => { if (window.confirm('重新开始？两台电脑的本局都会回到选角页，已做的选择清空。')) onCommand('/world/reset') }}>
            重新开始
          </button>
          <button type="button" className="gx-btn" aria-expanded={panel === 'controls'} aria-controls="gx-controls"
            onClick={() => togglePanel('controls')}>
            演示控制
          </button>
        </div>
      </header>

      {panel === 'controls' && <section id="gx-controls" className="gx-drawer" aria-label="演示控制面板">
        <h2>演示控制</h2>
        {world.decision_pending && <p role="status" className="gx-drawer__note">角色决策中…</p>}
        <div className="gx-drawer__buttons">
          <button type="button" className="gx-btn" disabled={!enabled}
            onClick={() => onCommand(`/world/${world.paused ? 'resume' : 'pause'}`)}>
            {world.paused ? '恢复' : '暂停'}
          </button>
          {world.branch_ready && world.phase === 'branch' && <button type="button" className="gx-btn"
            disabled={!enabled || !world.paused || !!world.decision_pending} onClick={() => onCommand('/world/step')}>单步</button>}
          {world.branch_ready && <button type="button" className="gx-btn" disabled={!enabled}
            onClick={() => onCommand('/mode', { mode: world.mode === 'live' ? 'rules' : 'live' })}>
            {world.mode === 'live' ? '切到规则' : '预检并开始模型决策'}
          </button>}
          <button type="button" className="gx-btn" data-danger="true" disabled={!enabled} onClick={() => onCommand('/world/reset')}>重置本局</button>
        </div>
      </section>}

      {view && <div className="gx-dialog" ref={dialog}>
        <MainStory view={view} onChoose={onChoose} onBeat={onBeat} variant="cinema"
          traitsOpen={panel === 'traits'} onTraitsClose={() => setPanel('none')}
          onViewBranch={canObserve ? () => onObserve() : undefined} />
      </div>}

      {canObserve && observing && <div className="gx-lens">
        <button type="button" className="gx-btn gx-lens__close" onClick={onCloseObserver}>关闭透视镜</button>
        <div className="gx-lens__body">
          <Suspense fallback={<p role="status" className="gx-lens__wait">正在加载透视镜…</p>}>
            <Observer key={`${world.run_id}:${observing.charId ?? ''}`} world={world} connection={connection}
              initialCharId={observing.charId} />
          </Suspense>
        </div>
      </div>}
    </main>
  )
}
