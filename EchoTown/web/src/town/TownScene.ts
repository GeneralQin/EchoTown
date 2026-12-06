import * as Phaser from 'phaser'
import type { TownCharacter } from './Town'

export const MAP_WIDTH = 720
export const MAP_HEIGHT = 360

interface MapView {
  characters: readonly TownCharacter[]
  locationIds: readonly string[]
  getLocationLabel: (id: string) => string
  selectedCharId?: string | null
  onSelect?: (charId: string) => void
}

interface Marker {
  location: string
  x: number
  y: number
  token: Phaser.GameObjects.Container
  dot: Phaser.GameObjects.Arc
  name: Phaser.GameObjects.Text
}

interface Block {
  x: number
  y: number
  width: number
  height: number
}

const nameStyle = { fontFamily: 'sans-serif', fontSize: '15px', color: '#f8f7ee' }
const placeStyle = { ...nameStyle, fontSize: '18px', color: '#e1ecd9' }

function tile(index: number, length: number): Block {
  const columns = Math.min(length, length > 6 ? 4 : 3)
  const rows = Math.ceil(length / columns)
  const gap = 18
  const width = (MAP_WIDTH - gap * (columns + 1)) / columns
  const height = (MAP_HEIGHT - gap * (rows + 1)) / rows
  return {
    x: gap + (index % columns) * (width + gap),
    y: gap + Math.floor(index / columns) * (height + gap),
    width,
    height,
  }
}

function fitLabel(label: string, maxLength: number) {
  const text = Array.from(label)
  return text.length <= maxLength ? label : `${text.slice(0, maxLength - 1).join('')}…`
}

export class TownScene extends Phaser.Scene {
  private view: MapView | undefined
  private background: Phaser.GameObjects.Graphics | undefined
  private readonly markerByCharacter = new Map<string, Marker>()
  private readonly locationLabels = new Map<string, Phaser.GameObjects.Text>()

  constructor() {
    super('echo-town')
  }

  create() {
    this.background = this.add.graphics()
    this.renderMap()
  }

  setMap(view: MapView) {
    this.view = view
    this.renderMap()
  }

  private renderMap() {
    const view = this.view
    const background = this.background
    if (!view || !background) return

    const occupied = view.characters.flatMap((character) => character.location ? [character.location] : [])
    const ids = Array.from(new Set([...view.locationIds, ...occupied.sort()]))
    background.clear()

    for (const [id, label] of this.locationLabels) {
      if (!ids.includes(id)) {
        label.destroy()
        this.locationLabels.delete(id)
      }
    }

    const mappedCharacters = new Set<string>()
    ids.forEach((id, index) => {
      const block = tile(index, ids.length)
      background.fillStyle(index % 2 ? 0x223b3c : 0x284239)
      background.fillRoundedRect(block.x, block.y, block.width, block.height, 14)
      background.lineStyle(1, 0x628476, 0.65)
      background.strokeRoundedRect(block.x, block.y, block.width, block.height, 14)

      let label = this.locationLabels.get(id)
      if (!label) {
        label = this.add.text(0, 0, '', placeStyle)
        this.locationLabels.set(id, label)
      }
      label.setPosition(block.x + 14, block.y + 11)
      label.setText(fitLabel(view.getLocationLabel(id), Math.floor((block.width - 28) / 18)))

      const here = view.characters.filter((character) => character.location === id)
      if (here.length === 0) return
      const columns = Math.min(here.length, Math.max(1, Math.floor(block.width / 82)))
      const rows = Math.ceil(here.length / columns)
      const markerHeight = (block.height - 37) / rows
      here.forEach((character, characterIndex) => {
        mappedCharacters.add(character.char_id)
        const x = block.x + (characterIndex % columns + 0.5) * block.width / columns
        const y = block.y + 37 + (Math.floor(characterIndex / columns) + 0.25) * markerHeight
        this.drawMarker(character, id, x, y)
      })
    })

    for (const [id, marker] of this.markerByCharacter) {
      if (!mappedCharacters.has(id)) {
        this.tweens.killTweensOf(marker.token)
        marker.token.destroy()
        this.markerByCharacter.delete(id)
      }
    }
  }

  private drawMarker(character: TownCharacter, location: string, x: number, y: number) {
    const { char_id: id, name, controller } = character
    let marker = this.markerByCharacter.get(id)
    if (!marker) {
      const dot = this.add.circle(0, 0, 11)
      const label = this.add.text(0, 14, '', nameStyle).setOrigin(0.5, 0)
      const token = this.add.container(x, y, [dot, label]).setDepth(1)
      token.setSize(68, 43)
      token.on('pointerup', () => this.view?.onSelect?.(id))
      marker = { location, x, y, token, dot, name: label }
      this.markerByCharacter.set(id, marker)
    }

    marker.name.setText(fitLabel(name, 4))
    marker.dot.setFillStyle(controller === 'ai' ? 0xeab178 : 0x99d6cf)
    marker.dot.setStrokeStyle(this.view?.selectedCharId === id ? 3 : 1, 0xfffbef)
    if (this.view?.onSelect) {
      if (!marker.token.input?.enabled) marker.token.setInteractive({ useHandCursor: true })
    } else if (marker.token.input?.enabled) {
      marker.token.disableInteractive()
    }

    if (marker.location === location && marker.x === x && marker.y === y) return
    const moved = marker.location !== location
    marker.location = location
    marker.x = x
    marker.y = y
    this.tweens.killTweensOf(marker.token)
    if (moved && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      this.tweens.add({ targets: marker.token, x, y, duration: 380, ease: 'Sine.easeInOut' })
    } else {
      marker.token.setPosition(x, y)
    }
  }
}
