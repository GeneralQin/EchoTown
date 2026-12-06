import { storyContent, storyNodes, traitSchema } from '../main/index'
import type { MainStoryView, TraitChange, TraitKey } from '../main/index'
import type { Connection, Player, World } from '../network'

type Values = Partial<Record<TraitKey, number>>
export interface CurrentChoice {
  run_id: string; revision: number; node_id: string
  round_index: number; round_total: number; title: string; prompt: string
  options: { option_id: string; label: string }[]
  submitted: boolean; selected_option_id?: string | null; waiting_for_players: string[]
}
export interface CharacterLens {
  run_id: string
  char: { char_id: string; role: string; name: string; base_traits: Values | null; traits: Values | null }
  own_choices: { choice_id: string; node_id: string }[]
  trait_changes: { choice_id: string; node_id?: string; before: Values; after: Values }[]
}

export interface Submission {
  runId: string; nodeId: string; optionId: string; requestId: string
  status: 'submitting' | 'accepted' | 'error'; error: string | null
}

export function mainStoryView(world: World, player: Player, choice: CurrentChoice | null,
  lens: CharacterLens | null, attempt: Submission | null, connection: Connection): MainStoryView {
  const schema = traitSchema.map((trait) => {
    const serverTrait = world.trait_schema?.find((row) => row.key === trait.key)
    return serverTrait ? { key: trait.key, label: serverTrait.name ?? serverTrait.label ?? trait.label,
      leftPole: serverTrait.low ?? serverTrait.left_pole ?? trait.leftPole,
      rightPole: serverTrait.high ?? serverTrait.right_pole ?? trait.rightPole } : trait
  })
  const character = world.characters.find((row) => row.char_id === player.char_id)
  const current = choice?.run_id === world.run_id && choice.revision <= world.revision && choice.node_id === world.main_node_id
    ? choice : null
  // Same-round text remains valid across peer submissions. The latest world snapshot owns readiness.
  const submitted = world.phase === 'main' && !world.pending_players.includes(player.player_id)
  const history = lens?.run_id === world.run_id && lens.char.char_id === player.char_id ? lens : null
  const pending = attempt?.runId === world.run_id && attempt.nodeId === world.main_node_id ? attempt : null
  const changes: TraitChange[] = []
  const nodes = new Map(history?.own_choices.map((row) => [row.choice_id, row.node_id]))
  for (const change of history?.trait_changes ?? []) {
    const nodeId = change.node_id ?? nodes.get(change.choice_id)
    if (nodeId === undefined) continue
    for (const { key } of schema) {
      const before = change.before[key]
      const after = change.after[key]
      if (before !== undefined && after !== undefined && before !== after) {
        changes.push({ choiceId: change.choice_id, nodeId, key, before, after })
      }
    }
  }
  return {
    runId: world.run_id, revision: world.revision, phase: world.phase, paused: world.paused,
    dataSource: world.data_source, branchReady: world.branch_ready === true, connection,
    player: { playerId: player.player_id, charId: player.char_id,
      name: history?.char.name ?? character?.name ?? player.char_id,
      role: history?.char.role ?? character?.role ?? character?.name ?? player.char_id },
    node: current ? { nodeId: current.node_id, roundIndex: current.round_index, roundTotal: current.round_total,
      title: world.data_source === 'server' ? storyNodes[current.round_index - 1]?.title ?? current.title : current.title,
      prompt: current.prompt,
      options: current.options.map((row) => ({ optionId: row.option_id, label: row.label })) } : null,
    submission: {
      status: submitted ? (world.pending_players.length ? 'waiting_peer' : 'accepted') : pending?.status ?? 'idle',
      selectedOptionId: current?.selected_option_id ?? pending?.optionId ?? null,
      error: pending?.error ?? null,
    },
    traits: { schema, base: history?.char.base_traits ?? null, current: history?.char.traits ?? null,
      changes, configStatus: world.trait_config_status ?? 'pending' },
    content: storyContent,
  }
}
