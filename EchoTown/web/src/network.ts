import { useEffect, useState } from 'react'
import type { CurrentChoice } from './adapters/mainStory'
import type { Snapshot, TraitSchemaItem } from './lens/types'

export type Player = Snapshot['players'][number]
export interface World extends Omit<Snapshot, 'llm_ok'> {
  socketChoice?: CurrentChoice | null
  branch_ready: boolean; branch_source: 'pending' | 'fixture' | 'server'; llm_ok: boolean
  data_source: 'fixture' | 'server'; trait_config_status?: 'pending' | 'confirmed'
  trait_schema?: (TraitSchemaItem & { left_pole?: string; right_pole?: string })[]
  player_character_ids: string[]
  characters: (Snapshot['characters'][number] & { role?: string })[]
}
export type Connection = 'connected' | 'reconnecting' | 'disconnected'

export class ApiError extends Error {
  constructor(public code: string, message: string) { super(message) }
}

export async function api<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body), signal,
  })
  if (!response.ok) {
    const result = await response.json().catch(() => null)
    throw new ApiError(result?.error?.code ?? 'network', result?.error?.message ?? '服务暂时不可用。')
  }
  return response.json() as Promise<T>
}

export function useWorld(playerId: string) {
  const [world, setWorld] = useState<World | null>(null)
  const [connection, setConnection] = useState<Connection>('reconnecting')
  useEffect(() => {
    let active = true
    let connected = false
    let socket: WebSocket | undefined
    let retry: number | undefined
    let last: World | null = null
    function open() {
      if (!active) return
      setConnection('reconnecting')
      const protocol = location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${protocol}://${location.host}/ws?player_id=${encodeURIComponent(playerId)}`)
      socket.onmessage = ({ data }) => {
        const message = JSON.parse(data) as { type: string; data: World; choice?: CurrentChoice | null }
        if (!active || message.type !== 'snapshot') return
        const incoming = { ...message.data, socketChoice: message.choice }
        if (last?.run_id === incoming.run_id && last.revision > incoming.revision) return
        last = incoming
        setWorld(incoming)
        connected = true
        setConnection('connected')
      }
      socket.onclose = () => {
        if (!active) return
        setConnection(connected ? 'reconnecting' : 'disconnected')
        connected = false
        retry = window.setTimeout(open, 1250)
      }
    }
    open()
    return () => {
      active = false
      window.clearTimeout(retry)
      if (socket?.readyState === WebSocket.CONNECTING) socket.onopen = () => socket?.close()
      else socket?.close()
    }
  }, [playerId])
  return { world, connection }
}
