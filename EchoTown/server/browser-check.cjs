// Run against a dedicated local test service. Pass Playwright, Edge and optionally the origin.
const assert = require('node:assert/strict')

const [playwrightPath, executablePath, origin = 'http://127.0.0.1:5173'] = process.argv.slice(2)

// Entry flow: a fresh load or reload lands on the title page, so press 开始游戏 to reach the seat/ready screen.
// If the run is already in progress the app goes straight to the game page and the button never exists.
async function startGame(page) {
  const start = page.getByRole('button', { name: '开始游戏', exact: true })
  const anyButton = page.getByRole('button')
  for (let attempt = 0; attempt < 12; attempt += 1) {
    if (await start.count()) {
      // The title menu only becomes clickable after the logo animation (about 4s), so retry short clicks.
      try { await start.click({ timeout: 2000 }); return } catch { /* still animating, or the page just switched */ }
    } else if (await anyButton.count()) {
      return // page rendered without the title menu: the run is already in progress
    } else {
      await page.waitForTimeout(300) // lazy chunk still loading
    }
  }
  throw new Error('startGame: 开始游戏 never became clickable and no game page appeared')
}

// The new UI folds 暂停/恢复/单步/重置本局 into a drawer that starts collapsed; open it before using them.
// The AI lens overlay sits above that drawer, so close the lens first if it is open (openLens below reopens it).
async function openControls(page) {
  const closeLens = page.getByRole('button', { name: '关闭透视镜', exact: true })
  if (await closeLens.count()) await closeLens.click()
  const toggle = page.getByRole('button', { name: '演示控制', exact: true })
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click()
}

async function openLens(page) {
  if (await page.getByRole('region', { name: 'AI 透视镜' }).count()) return
  await page.getByRole('button', { name: '打开 AI 透视镜', exact: true }).click()
}

async function main() {
  const { chromium } = require(playwrightPath)
  const browser = await chromium.launch({ executablePath, headless: true, args: ['--disable-gpu'] })
  try {
    const contexts = await Promise.all([browser.newContext(), browser.newContext()])
    const pages = await Promise.all(contexts.map((context) => context.newPage()))
    const errors = []
    let sockets = 0
    const preview = await contexts[0].newPage()
    await preview.setViewportSize({ width: 390, height: 840 })
    preview.on('pageerror', (error) => errors.push(error.message))
    await preview.goto(`${origin}/preview/main`)
    await preview.getByRole('button', { name: '阅读序章' }).click()
    await preview.getByRole('button', { name: '查看本轮选择' }).click()
    assert.equal(await preview.getByRole('list', { name: '本轮选项' }).getByRole('button').count(), 4)
    await preview.close()
    for (const page of pages) {
      page.on('pageerror', (error) => errors.push(error.message))
      page.on('websocket', (socket) => { if (new URL(socket.url()).pathname === '/ws') sockets += 1 })
      page.setDefaultTimeout(7000)
      await page.goto(origin)
      await page.locator('canvas').first().waitFor()
      assert((await page.locator('canvas').first().evaluate((canvas) => canvas.width)) > 0)
    }

    const api = contexts[0].request
    const status = async () => (await api.get(`${origin}/api/world/state`)).json()
    const initial = await status()
    assert.equal(initial.data_source, 'server')
    // A game reset keeps existing seats, so reuse their IDs on subsequent checks.
    if (initial.players.length) {
      for (const [index, role] of ['resident', 'teacher'].entries()) {
        const seat = initial.players.find(({ char_id }) => char_id === role)
        if (seat) {
          await contexts[index].addInitScript((id) => sessionStorage.setItem('echotown-player-id', id), seat.player_id)
        }
      }
      await api.post(`${origin}/api/world/reset`, { data: {} })
      await Promise.all(pages.map((page) => page.reload()))
    }
    await Promise.all(pages.map(startGame))
    const demo = initial.branch_source === 'fixture'
    assert.equal(initial.branch_source, demo ? 'fixture' : 'pending')
    const [resident, teacher] = pages
    if (!(await status()).players.some(({ char_id }) => char_id === 'resident')) {
      await resident.getByRole('button', { name: '居民', exact: true }).click()
    }
    if (!(await status()).players.some(({ char_id }) => char_id === 'teacher')) {
      await teacher.getByRole('button', { name: '教师', exact: true }).click()
    }
    await resident.getByRole('button', { name: '准备', exact: true }).click()
    await teacher.getByText('1 / 2 已准备').waitFor()
    assert.equal((await status()).phase, 'waiting')
    await teacher.getByRole('button', { name: '准备', exact: true }).click()

    const options = (page) => page.getByRole('list', { name: '本轮选项' }).getByRole('button')
    for (const page of pages) {
      if (demo) await page.getByText('分任务联调样例', { exact: true }).waitFor()
      await page.getByRole('button', { name: '阅读序章' }).click()
      await page.getByRole('button', { name: '查看本轮选择' }).click()
    }
    await resident.getByRole('button', { name: /相信镇政府的公告/ }).waitFor()
    await teacher.getByRole('button', { name: /相信短信/ }).waitFor()
    for (let round = 1; round <= 5; round += 1) {
      const node = `part_${round}`
      for (const page of pages) {
        await page.getByRole('list', { name: new RegExp(`第 ${round} 轮`) }).waitFor()
        assert.equal(await options(page).count(), 4)
      }
      await options(resident).nth(0).click()
      await resident.getByText('选择已确认，等待同伴完成这一轮。').waitFor()
      const waiting = await status()
      assert.equal(waiting.main_node_id, node)
      assert.equal(waiting.pending_players.length, 1)
      await options(teacher).nth(1).click()
    }
    const bLens = (page) => page.getByRole('region', { name: 'AI 透视镜' })
    for (const page of pages) {
      await page.getByRole('button', { name: '继续', exact: true }).last().click()
      if (!demo) await page.getByText('分任务待接入。', { exact: true }).waitFor()
      await page.getByRole('button', { name: '打开 AI 透视镜', exact: true }).click()
      await bLens(page).getByRole('heading', { name: 'AI 透视镜', exact: true }).waitFor()
    }
    const branch = await status()
    assert(['branch', 'finished'].includes(branch.phase))
    assert(branch.characters.every((character) => character.controller === 'ai'))
    const getLog = async () => (await api.get(`${origin}/api/log?run_id=${branch.run_id}`)).json()
    const log = await getLog()
    assert.equal(log.filter((event) => event.type === 'player_choice').length, 10)
    assert.equal(log.filter((event) => event.type === 'trait_change').length, 10)
    for (const [page, charId, optionId, baseA] of [[resident, 'resident', 'A', .4], [teacher, 'teacher', 'B', .5]]) {
      await bLens(page).getByRole('heading', { name: /性格透视/ }).waitFor()
      assert.equal(await bLens(page).locator('.lens-tabs .lens-tab').count(), 5)
      const lens = await (await api.get(`${origin}/api/lens/character/${charId}`)).json()
      assert.equal(lens.char.base_traits.A, baseA)
      assert.deepEqual(lens.own_choices.map((item) => item.option_id), Array(5).fill(optionId))
      assert.equal(lens.trait_changes.length, 5)
      assert.deepEqual(lens.char.branch_start_traits, lens.char.traits)
      assert.notDeepEqual(lens.char.base_traits, lens.char.traits)
      await bLens(page).getByRole('button', { name: /^教师/ }).click()
      await bLens(page).getByRole('heading', { name: '性格透视 · 教师', exact: true }).waitFor()
      await bLens(page).getByText('感性 ↔ 理性', { exact: true }).waitFor()
    }
    if (demo) {
      await openControls(resident)
      await openControls(teacher)
      await resident.getByRole('button', { name: '暂停', exact: true }).click()
      await teacher.getByRole('button', { name: '恢复', exact: true }).waitFor()
      const paused = await status()
      assert.equal(paused.paused, true)
      const step = resident.getByRole('button', { name: '单步', exact: true })
      const [stepResponse] = await Promise.all([
        resident.waitForResponse((response) => response.url().endsWith('/api/world/step')),
        step.click(),
      ])
      assert.equal(stepResponse.status(), 200)
      const afterStep = await stepResponse.json()
      assert.equal(afterStep.tick, paused.tick + 1)
      assert.equal(afterStep.paused, true)
      await teacher.getByRole('button', { name: '恢复', exact: true }).click()
      await resident.getByRole('button', { name: '暂停', exact: true }).waitFor()
      await resident.getByText('本局结束', { exact: true }).first().waitFor({ timeout: 25000 })
      await teacher.getByText('本局结束', { exact: true }).first().waitFor({ timeout: 25000 })
      const rows = await getLog()
      const actions = rows.filter((event) => event.type === 'action').map((event) => event.payload)
      assert.equal(actions.length, 15)
      assert.equal(new Set(actions.map(({ actor }) => actor)).size, 5)
      assert(actions.every(({ decision_source }) => decision_source === 'rules'))
      const message = rows.find((event) => event.type === 'message')
      assert(message, 'Expected at least one real relay in the scenario.')
      for (const page of pages) {
        await openLens(page)
        await bLens(page).getByRole('heading', { name: /候选性格权重/ }).waitFor()
        await bLens(page).getByRole('heading', { name: /规则评分与性格贡献/ }).waitFor()
        await bLens(page).getByText('已执行', { exact: true }).first().waitFor()
        await bLens(page).getByLabel('查看传播链').selectOption(message.payload.root_fact)
        await bLens(page).getByRole('heading', { name: /主线传播链/ }).waitFor()
      }
    } else {
      assert.equal(branch.branch_ready, false)
      assert.equal(log.some((event) => event.type === 'action'), false)
    }
    await openControls(resident)
    await resident.getByRole('button', { name: /^重置$|^重置本局$/ }).click()
    await teacher.getByRole('button', { name: /^准备$|^我准备好了$/ }).waitFor()
    assert.equal(await bLens(teacher).count(), 0)
    assert.notEqual((await status()).run_id, branch.run_id)
    assert(sockets >= 2)
    assert.deepEqual(errors, [])
    console.log(`PASS Edge ${initial.branch_source}: two WS clients, C2 five official rounds, wait, ten server changes, five AI controllers, B v3, reset${demo ? ', pause/step/resume, 15 rules actions and genuine relay chain' : ''}`)
  } finally {
    await browser.close()
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
