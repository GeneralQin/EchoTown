import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import type { StoryChoice } from './main/index'
import { mainStoryView } from './adapters/mainStory'
import type { CharacterLens, CurrentChoice, Submission } from './adapters/mainStory'
import { api, ApiError, useWorld } from './network'
import type { World } from './network'
import type { Screen } from './game/flow'
import './app.css'
import './game/game.css'

// 三个画面都按需加载：标题页、选角页（窗口 T）和游戏页（窗口 G）。
const TitleScreen = lazy(() => import('./game/title/TitleScreen'))
const CharacterSelect = lazy(() => import('./game/title/CharacterSelect'))
const StoryPlayer = lazy(() => import('./game/story/StoryPlayer'))
const Preview = import.meta.env.DEV
  ? lazy(() => import('./main/index').then((module) => ({ default: module.MainStoryPreview }))) : null

const FALLBACK_SELECTABLE = ['resident', 'teacher']

function newId() {
  // Plain HTTP on the local network supports getRandomValues but not randomUUID.
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5')
}

function playerId() {
  const key = 'echotown-player-id'
  const old = sessionStorage.getItem(key)
  if (old) return old
  const id = newId()
  sessionStorage.setItem(key, id)
  return id
}

function Loading({ text = '正在加载…' }: { text?: string }) {
  return <div className="gx-loading" role="status">{text}</div>
}

function Game() {
  const [identity] = useState(playerId)
  const { world, connection } = useWorld(identity)
  const [screen, setScreen] = useState<Screen>('title')
  const player = world?.players.find((row) => row.player_id === identity)
  const [choice, setChoice] = useState<CurrentChoice | null>(null)
  const [lens, setLens] = useState<CharacterLens | null>(null)
  const [observing, setObserving] = useState<{ run: string; charId?: string } | null>(null)
  const [attempt, setAttempt] = useState<Submission | null>(null)
  const attempts = useRef<Submission | null>(null)
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)
  const run = world?.run_id
  const revision = world?.revision
  const phase = world?.phase
  const ownChar = player?.char_id
  const seated = Boolean(player)
  const canObserve = world?.data_source === 'server' && (world.phase === 'branch' || world.phase === 'finished')
  const selected = canObserve && observing?.run === run ? observing : null
  const openObserver = (charId = ownChar) => { if (run) setObserving({ run, charId }) }

  // 画面切换：刷新时已在对局中直接进游戏页；开局时选角页自动进入；重置回到选角页。
  const firstWorld = useRef(true)
  useEffect(() => {
    if (!phase) return
    if (firstWorld.current) {
      firstWorld.current = false
      if (phase !== 'waiting') setScreen('game')
      return
    }
    setScreen((current) => {
      if (phase === 'waiting') return current === 'game' ? 'select' : current
      if (current === 'select' || (current === 'title' && seated)) return 'game'
      return current
    })
  }, [phase, seated])

  useEffect(() => {
    if (!run || !ownChar || connection !== 'connected') return
    const abort = new AbortController()
    if (phase === 'main' && world?.socketChoice === undefined) {
      api<CurrentChoice | null>(`/player/choice?player_id=${encodeURIComponent(identity)}`, undefined, abort.signal)
      .then((data) => { if (!abort.signal.aborted) setChoice(data) })
      .catch((failure) => { if (!abort.signal.aborted) setError(failure.message) })
    }
    api<CharacterLens>(`/lens/character/${encodeURIComponent(ownChar)}`, undefined, abort.signal)
      .then((data) => { if (!abort.signal.aborted) setLens(data) })
      .catch((failure) => { if (!abort.signal.aborted) setError(failure.message) })
    return () => abort.abort()
  }, [run, revision, ownChar, identity, connection])

  async function command(path: string, data: object = {}) {
    if (working || connection !== 'connected') return
    setWorking(true)
    setError('')
    try { await api<World>(path, data) }
    catch (failure) { setError(failure instanceof Error ? failure.message : '操作失败。') }
    finally { setWorking(false) }
  }

  async function choose({ nodeId, optionId }: StoryChoice) {
    if (!world || !player || connection !== 'connected' || world.paused || world.main_node_id !== nodeId) {
      throw new Error('当前无法提交选项。')
    }
    const previous = attempts.current
    if (previous?.status === 'submitting' && previous.runId === world.run_id && previous.nodeId === nodeId) return
    const requestId = previous?.runId === world.run_id && previous.nodeId === nodeId && previous.optionId === optionId
      ? previous.requestId : newId()
    const operation: Submission = { runId: world.run_id, nodeId, optionId, requestId, status: 'submitting', error: null }
    const record = (state: Submission) => {
      attempts.current = state
      setAttempt(state)
    }
    record(operation)
    const payload = { player_id: identity, run_id: world.run_id, request_id: requestId, node_id: nodeId, option_id: optionId }
    try {
      try { await api<World>('/player/choice', { ...payload, expected_revision: world.revision }) }
      catch (failure) {
        if (!(failure instanceof ApiError) || failure.code !== 'stale_revision') throw failure
        const latest = await api<World>('/world/state')
        if (latest.run_id !== world.run_id || latest.main_node_id !== nodeId || latest.paused || !latest.pending_players.includes(identity)) {
          throw new Error('本轮状态已更新，请按当前页面操作。')
        }
        await api<World>('/player/choice', { ...payload, expected_revision: latest.revision })
      }
      if (attempts.current === operation) record({ ...operation, status: 'accepted' })
    } catch (failure) {
      if (attempts.current === operation) record({ ...operation, status: 'error', error: failure instanceof Error ? failure.message : '提交失败。' })
      throw failure
    }
  }

  const onStart = () => setScreen(world && world.phase !== 'waiting' ? 'game' : 'select')
  const seatOwner: Record<string, 'me' | 'other'> = {}
  for (const row of world?.players ?? []) seatOwner[row.char_id] = row.player_id === identity ? 'me' : 'other'

  let content
  if (screen === 'game' && world) {
    const view = player && world.phase !== 'waiting' ? mainStoryView(world, player, world.socketChoice === undefined ? choice : world.socketChoice, lens, attempt, connection) : null
    content = (
      <Suspense fallback={<Loading text="正在进入小镇…" />}>
        <StoryPlayer world={world} connection={connection} player={player} view={view} onChoose={choose}
          canObserve={canObserve} observing={selected} onObserve={openObserver} onCloseObserver={() => setObserving(null)}
          onCommand={(path, data) => {
            void command(path, data)
            // 重新开始：回到标题页，从头展示
            if (path === '/world/reset') setScreen('title')
          }} working={working} />
      </Suspense>
    )
  } else if (screen === 'select' || screen === 'game') {
    content = (
      <Suspense fallback={<Loading />}>
        <CharacterSelect
          selectableIds={world?.player_character_ids ?? FALLBACK_SELECTABLE}
          seatOwner={seatOwner}
          readyCount={world?.players.filter((row) => row.ready).length ?? 0}
          requiredPlayers={world?.required_players ?? 2}
          meReady={Boolean(player?.ready)}
          busy={working || !world || world.paused || connection !== 'connected'}
          connection={connection}
          error={error || undefined}
          onPick={(charId) => void command('/player/join', { player_id: identity, char_id: charId })}
          onReady={() => { if (world && player) void command('/player/ready', { player_id: identity, run_id: world.run_id }) }}
          onLeave={() => void command('/player/leave', { player_id: identity })}
          onBack={() => setScreen('title')} />
      </Suspense>
    )
  } else {
    content = (
      <Suspense fallback={<Loading />}>
        <TitleScreen onStart={onStart} connection={connection} />
      </Suspense>
    )
  }

  return (
    <div className="gx-root" data-screen={screen}>
      {content}
      {error && screen !== 'select' && <p role="alert" className="gx-toast">{error}</p>}
    </div>
  )
}

export default function App() {
  if (location.pathname === '/preview/main') {
    if (!Preview) return <main className="echo-app"><a href="/">返回游戏</a><p>该入口仅在开发服务开放。</p></main>
    return <main className="echo-app"><a href="/">返回游戏</a><Suspense fallback={<p>主线预览加载中…</p>}><Preview /></Suspense></main>
  }
  return <Game />
}
