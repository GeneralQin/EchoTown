import { useEffect, useRef, useState } from 'react'
import { LensWorkspace } from '../lens/index'
import type { ChainView, EventRecord, LensView } from '../lens/types'
import { api } from '../network'
import type { Connection, World } from '../network'

interface Observation {
  lenses: Record<string, LensView>
  events: EventRecord[]
}

export default function Observer({ world, connection, initialCharId }: {
  world: World
  connection: Connection
  initialCharId?: string
}) {
  const [observation, setObservation] = useState<Observation | null>(null)
  const last = useRef<Observation | null>(null)
  const [topic, setTopic] = useState('')
  const [chain, setChain] = useState<ChainView | null>(null)
  const [loadError, setLoadError] = useState('')
  const [chainError, setChainError] = useState('')
  const { run_id: run, revision } = world
  const characterIds = world.characters.map(({ char_id }) => char_id).join(',')

  useEffect(() => {
    if (connection !== 'connected') return
    const abort = new AbortController()
    const previous = last.current?.events ?? []
    const since = previous.at(-1)?.seq ?? 0
    const fetchCharacter = (id: string) => api<LensView>(
      `/lens/character/${encodeURIComponent(id)}`, undefined, abort.signal)
    Promise.all([
      Promise.all(characterIds.split(',').filter(Boolean).map(fetchCharacter)),
      api<EventRecord[]>(`/log?run_id=${encodeURIComponent(run)}&since=${since}`, undefined, abort.signal),
    ]).then(([views, events]) => {
      if (abort.signal.aborted || views.some((view) => view.run_id !== run)) return
      const next = {
        lenses: Object.fromEntries(views.map((view) => [view.char.char_id, view])),
        events: [...previous, ...events],
      }
      last.current = next
      setObservation(next)
      setLoadError('')
    }).catch((error: Error) => { if (!abort.signal.aborted) setLoadError(error.message) })
    return () => abort.abort()
  }, [run, revision, characterIds, connection])

  useEffect(() => {
    if (!topic || connection !== 'connected') return
    const abort = new AbortController()
    api<ChainView>(`/lens/chain/${encodeURIComponent(topic)}`, undefined, abort.signal)
      .then((value) => {
        if (abort.signal.aborted || value.run_id !== run) return
        setChain(value)
        setChainError('')
      }).catch((error: Error) => { if (!abort.signal.aborted) setChainError(error.message) })
    return () => abort.abort()
  }, [topic, run, revision, connection])

  const topics = new Map<string, string>()
  for (const { type, payload } of observation?.events ?? []) {
    const id = type === 'message' ? payload.root_fact : type === 'observe' ? payload.fact_id : null
    if (typeof id !== 'string' || topics.has(id)) continue
    const claim = payload.claim
    const object = claim && typeof claim === 'object' && 'object' in claim ? claim.object : null
    topics.set(id, typeof object === 'string' ? object : id)
  }
  const currentChain = chain?.run_id === run && (chain.main_claim_id ?? chain.fact?.fact_id) === topic ? chain : null
  const snapshot = { ...world, llm_ok: world.llm_ok ? 'ok' : null }

  return (
    <section className="echo-panel" aria-label="AI 透视镜">
      {loadError && <p role="alert">{loadError}</p>}
      {topics.size > 0 && <label>
        查看传播链{' '}
        <select value={topic} onChange={(event) => { setTopic(event.target.value); setChainError('') }}>
          <option value="">选择一条线索</option>
          {[...topics].map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>}
      {chainError && <p role="alert">{chainError}</p>}
      {observation ? <LensWorkspace snapshot={snapshot} chain={currentChain} lenses={observation.lenses}
        events={observation.events} traitSchema={world.trait_schema} initialCharId={initialCharId} />
        : <p role="status">正在读取角色记录…</p>}
    </section>
  )
}
