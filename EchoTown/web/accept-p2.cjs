// 临时验收脚本（窗口 V），验收完成后必须删除。驱动「玩家二」。
// 用法：node web/accept-p2.cjs <cmd> [args]   环境变量 BASE 默认 http://127.0.0.1:8000
//   state                     打印阶段 / 修订号 / 当前节点 / 待选玩家
//   reset                     重置本局
//   join [char_id]            加入（默认 teacher）
//   ready                     准备
//   choose <A|B|C|D>          为玩家二提交当前节点的选项（自动取当前修订号，重复调用会再次提交同一请求）
//   choose-twice <A|B|C|D>    连发两次相同 request_id 测幂等
//   traits                    打印玩家二角色的性格与变化
const BASE = process.env.BASE || 'http://127.0.0.1:8000'
const PID = process.env.P2 || 'accept-player-two'
const CHAR = process.env.CHAR || 'teacher'

async function call(path, body) {
  const res = await fetch(`${BASE}/api${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const text = await res.text()
  let json
  try { json = JSON.parse(text) } catch { json = text }
  return { status: res.status, json }
}
const brief = (w) => ({
  phase: w.phase, rev: w.revision, node: w.main_node_id, pending: w.pending_players, paused: w.paused,
  players: (w.players || []).map((p) => `${p.char_id}:${p.player_id.slice(0, 8)}:${p.ready ? 'ready' : 'wait'}`),
  run: w.run_id.slice(0, 8), loc: Object.fromEntries((w.characters || []).map((c) => [c.char_id, c.location])),
})

async function main() {
  const [cmd, arg] = process.argv.slice(2)
  const world = async () => (await call('/world/state')).json
  if (cmd === 'state') return console.log(JSON.stringify(brief(await world())))
  if (cmd === 'reset') { const r = await call('/world/reset', {}); return console.log(r.status, JSON.stringify(brief(r.json))) }
  if (cmd === 'join') {
    const r = await call('/player/join', { player_id: PID, char_id: arg || CHAR })
    return console.log(r.status, r.status === 200 ? JSON.stringify(brief(r.json)) : JSON.stringify(r.json))
  }
  if (cmd === 'ready') {
    const w = await world()
    const r = await call('/player/ready', { player_id: PID, run_id: w.run_id })
    return console.log(r.status, r.status === 200 ? JSON.stringify(brief(r.json)) : JSON.stringify(r.json))
  }
  if (cmd === 'choose' || cmd === 'choose-twice') {
    const w = await world()
    const c = (await call(`/player/choice?player_id=${PID}`)).json
    if (!c || !c.options) return console.log('no current choice', JSON.stringify(c))
    const idx = 'ABCD'.indexOf((arg || 'A').toUpperCase())
    const option = c.options[idx]
    const body = { player_id: PID, run_id: w.run_id, request_id: `acc-${Date.now()}-${c.node_id}`,
      node_id: c.node_id, option_id: option.option_id, expected_revision: w.revision }
    const r = await call('/player/choice', body)
    console.log(cmd, c.node_id, option.option_id, option.label.slice(0, 20), '->', r.status, r.status === 200 ? JSON.stringify(brief(r.json)) : JSON.stringify(r.json))
    if (cmd === 'choose-twice') {
      const w2 = await world()
      const r2 = await call('/player/choice', { ...body, expected_revision: w2.revision })
      console.log('  repeat ->', r2.status, JSON.stringify(r2.status === 200 ? brief(r2.json) : r2.json))
    }
    return
  }
  if (cmd === 'traits') {
    const r = await call(`/lens/character/${CHAR}`)
    const j = r.json
    return console.log(r.status, JSON.stringify({ base: j.char?.base_traits, now: j.char?.traits, changes: (j.trait_changes || []).length }))
  }
  console.log('unknown command')
}
main().catch((e) => { console.error(e); process.exitCode = 1 })
