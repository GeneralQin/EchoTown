import { useEffect, useRef } from 'react'
import * as Phaser from 'phaser'
import { MAP_HEIGHT, MAP_WIDTH, TownScene } from './TownScene'
import './town.css'

export interface TownCharacter {
  char_id: string
  name: string
  location: string | null
  controller: string
  action_now?: unknown
}

export interface TownLocation {
  id: string
  label: string
}

interface TownProps {
  characters: readonly TownCharacter[]
  locations?: readonly TownLocation[]
  selectedCharId?: string | null
  onSelect?: (charId: string) => void
}

const emptyLocations: readonly TownLocation[] = []
const locationLabels = new Map([
  ['plaza', '广场'],
  ['square', '广场'],
  ['archive', '旧档案馆'],
  ['archives', '旧档案馆'],
  ['clocktower', '钟楼'],
  ['clock_tower', '钟楼'],
  ['town_hall', '镇政府'],
  ['gate', '镇口'],
  ['school', '学校'],
  ['clinic', '诊所'],
])

function locationLabel(id: string | null, locations: readonly TownLocation[]) {
  if (!id) return '地点未同步'
  return locations.find((location) => location.id === id)?.label ?? locationLabels.get(id) ?? id
}

function actionSummary(action: unknown) {
  if (typeof action === 'string') return action
  if (action && typeof action === 'object' && 'result' in action && typeof action.result === 'string') {
    return action.result
  }
  return null
}

export default function Town({
  characters,
  locations = emptyLocations,
  selectedCharId,
  onSelect,
}: TownProps) {
  const canvas = useRef<HTMLDivElement>(null)
  const scene = useRef<TownScene | null>(null)

  useEffect(() => {
    const parent = canvas.current
    if (!parent) return

    const gameHost = document.createElement('div')
    gameHost.className = 'echo-town__game'
    parent.replaceChildren(gameHost)
    const town = new TownScene()
    scene.current = town
    const game = new Phaser.Game({
      type: Phaser.AUTO,
      parent: gameHost,
      backgroundColor: '#14252b',
      scale: {
        mode: Phaser.Scale.FIT,
        autoCenter: Phaser.Scale.CENTER_BOTH,
        width: MAP_WIDTH,
        height: MAP_HEIGHT,
      },
      scene: town,
    })

    return () => {
      scene.current = null
      game.destroy(true)
      gameHost.remove()
    }
  }, [])

  useEffect(() => {
    scene.current?.setMap({
      characters,
      locationIds: locations.map(({ id }) => id),
      getLocationLabel: (id) => locationLabel(id, locations),
      selectedCharId,
      onSelect,
    })
  }, [characters, locations, selectedCharId, onSelect])

  return (
    <section className="echo-town" aria-label="小镇地图">
      <h2>小镇地图</h2>
      <div ref={canvas} className="echo-town__canvas" aria-hidden="true" />
      <ul className="echo-town__residents" aria-label="小镇角色位置">
        {characters.map((character) => {
          const controller = character.controller === 'ai' ? 'AI' : '玩家'
          const detail = `${locationLabel(character.location, locations)} · ${controller}`
          const summary = actionSummary(character.action_now)
          const resident = (
            <>
              <strong>{character.name}</strong>
              <span>{detail}</span>
              {summary && <span>{summary}</span>}
            </>
          )

          return (
            <li key={character.char_id}>
              {onSelect ? (
                <button
                  type="button"
                  className="echo-town__resident"
                  aria-pressed={selectedCharId === character.char_id}
                  onClick={() => onSelect(character.char_id)}
                >
                  {resident}
                </button>
              ) : (
                <div className="echo-town__resident">{resident}</div>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
