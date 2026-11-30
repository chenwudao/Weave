const assert = require('node:assert/strict')
const { chromium } = require('playwright')

async function run() {
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge', headless: true })
  const page = await browser.newPage({ locale: 'zh-CN', viewport: { width: 1280, height: 820 } })
  page.on('pageerror', e => console.error('PAGEERROR:', e.message))
  const button = name => page.getByRole('button', { name, exact: true })
  let step = 'ready'
  try {
    await page.goto(process.argv[2], { waitUntil: 'domcontentloaded' })
    const setup = page.getByRole('dialog', { name: '配置模型 API', exact: true })
    await setup.getByRole('button', { name: '稍后配置', exact: true }).click()
    await setup.waitFor({ state: 'hidden' })
    const guide = page.getByRole('region', { name: '使用指引', exact: true })
    await guide.waitFor()
    const bounds = await guide.boundingBox()
    assert.ok(bounds.y < 40 && bounds.x > 750, JSON.stringify(bounds))
    step = 'native conversation'
    await guide.getByRole('button', { name: '打开示范项目', exact: true }).click()
    await page.getByText(/这是随 Weave 发布的示范对话/).last().waitFor()
    await page.getByText(/完成 7 条评估记录的核对后归档/).last().waitFor()
    const project = await (await page.request.get(new URL('/api/labweave/catalog', page.url()).href)).json()
    assert.equal(project.filter(row => row.showcase).length, 1)
    assert.ok(project.find(row => row.showcase).showcaseSessionId)
    step = 'group canvas and filters'
    await button('证据总览').click()
    const canvas = page.locator('.lw-bot-canvas')
    const filters = canvas.getByRole('group', { name: '内容类别', exact: true })
    await filters.getByRole('button', { name: '全部', exact: true }).waitFor()
    const filterBox = await filters.boundingBox()
    const canvasBox = await canvas.boundingBox()
    assert.ok(filterBox.x - canvasBox.x < 18 && filterBox.y - canvasBox.y < 18)
    await filters.getByRole('button', { name: '数据笔记', exact: true }).click()
    await page.getByText('13 天合成需求', { exact: true }).last().waitFor()
    await button('展开「证据总览」的来源 Bot').click()
    const sources = page.getByRole('group', { name: '「证据总览」的来源 Bot', exact: true })
    await sources.getByRole('button', { name: '方法笔记', exact: true }).waitFor()
    step = 'archived Bot history'
    await button('归档 Bot').click()
    await button('一次性评估核对').click()
    await page.getByText('一次性核对：7 个评估日', { exact: true }).last().waitFor()
    await page.getByText(/第 7、8、9、10、11、12、13 天/).last().waitFor()
    step = 'experiment and artifact'
    await button('预测对照').click()
    await page.getByText('滚动预测对照', { exact: true }).last().click()
    const run = page.getByRole('region', { name: '实验详情', exact: true })
    await run.getByText('showcase-forecast.csv', { exact: true }).waitFor()
    assert.ok(await run.locator('svg').count() > 0)
    console.log('通过固定示范项目、原生对话、聚合左上筛选、归档 Bot 历史和实验产物')
  } catch (error) {
    console.error('FAILED AT:', step, (await page.locator('body').innerText()).slice(-1400))
    throw error
  } finally { await browser.close() }
}
run().catch(e => { console.error(e); process.exitCode = 1 })
