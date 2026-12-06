const assert = require('node:assert/strict')
const { chromium } = require('playwright')

const [url, stubUrl] = process.argv.slice(2)
if (!url || !stubUrl) {
  console.error('Usage: node integration_model_config.cjs <url> <stubUrl>')
  process.exit(1)
}

async function run() {
  const browser = await chromium.launch({
    channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge',
    headless: true,
    args: ['--disable-gpu'],
  })
  const context = await browser.newContext({ locale: 'zh-CN', viewport: { width: 1280, height: 820 } })
  const page = await context.newPage()
  page.on('pageerror', err => console.error('PAGEERROR:', err))
  page.on('console', msg => { if (msg.type() === 'error') console.error('CONSOLE_ERR:', msg.text()) })
  const button = name => page.getByRole('button', { name, exact: true })
  let step = '启动页面'

  try {
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 })
    await page.locator('.lw-wordmark').waitFor({ timeout: 30000 })

    step = '首次使用只显示模型 API 配置'
    const setup = page.getByRole('dialog', { name: '配置模型 API', exact: true })
    if (process.argv.includes('--guide-online')) {
      step = '通过全局助手创建项目'
      assert.equal(await setup.count(), 0)
      const guide = page.getByRole('region', { name: '使用指引', exact: true })
      await guide.getByRole('heading', { name: '在 Weave 跑完一次小研究' }).waitFor()
      await guide.getByRole('button', { name: '配置模型与新建项目', exact: true }).click()
      await guide.getByRole('button', { name: '继续', exact: true }).click()
      const draft = page.locator('[data-composer-input][contenteditable=true]:visible').last()
      await guide.getByRole('button', { name: '让助手创建', exact: true }).click()
      await guide.getByText(/提示词已填入助手输入框/).waitFor()
      assert.match(await draft.innerText(), /请帮我新建一个名为「我的练习项目」的项目/)
      assert.equal(await guide.getByRole('button', { name: '打开刚创建的项目', exact: true }).count(), 0)
      await draft.fill('请帮我新建一个名为「在线助手建项目」的项目。')
      await button('发送消息').click()
      const openCreated = guide.getByRole('button', { name: '打开刚创建的项目', exact: true })
      await openCreated.waitFor({ timeout: 60000 })
      await page.getByText('STUB_PROJECT_CREATED', { exact: true }).last().waitFor({ timeout: 60000 })
      assert.match(await guide.innerText(), /助手已创建「在线助手建项目」/)
      await openCreated.click()
      step = '在项目聊天中发送练习消息'
      await guide.getByRole('button', { name: '填入示例', exact: true }).click()
      await page.waitForFunction(() => [...document.querySelectorAll('[data-composer-input]')].some(el =>
        el.getClientRects().length && el.innerText.includes('请用一句话解释项目聊天和全局助手')))
      assert.match(await draft.innerText(), /请用一句话解释项目聊天和全局助手/)
      assert.equal(await page.getByText('STUB_MODEL_OK', {exact:true}).count(), 0)
      await draft.fill('MAIN_CHAT_PING')
      await button('发送消息').click()
      await guide.getByRole('heading', { name: '指引完成', exact: true }).waitFor({ timeout: 30000 })
      await page.getByText('STUB_MODEL_OK', {exact:true}).last().waitFor({timeout:60000})
      await guide.getByRole('button', { name: '完成', exact: true }).click()
      await guide.waitFor({ state: 'hidden' })
      console.log('通过助手草稿、实际建项目、打开项目并发送练习消息')

      step = '通过项目对话逐轮体验科研功能'
      const entry = button('使用指引').first()
      await entry.click()
      const action = name => guide.getByRole('button', { name, exact: true })
      await action('开始科研快跑').click()
      await guide.getByText(/项目聊天后，可先选低推理强度.*没有低档就用模型默认/).waitFor()
      await action('继续').click()
      await action('使用当前项目').click()
      const labels = ['样例证据', '证据关系', '预测假设', '验证目标', '预测对照', '验证目标']
      const stages = ['笔记', '思维导图', '点子', '目标', '工程台', '复盘']
      for (let i = 0; i < stages.length; i++) {
        step = '科研对话第 ' + (i + 1) + ' 轮 · ' + stages[i]
        assert.match(await guide.locator('[aria-current="step"]').innerText(), new RegExp(stages[i]))
        const next = action(i === stages.length - 1 ? '已查看，完成指引' : '已查看，进入下一轮')
        if (i === 1) {
          await draft.fill('我的原有草稿')
          await action('填入本轮提示词').click()
          await guide.getByText(/保留了你已有的草稿/).waitFor()
          assert.equal(await draft.innerText(), '我的原有草稿')
        } else if (i === 2) {
          await action('自己输入').click()
          await guide.getByText(/请在项目输入框自己输入并发送/).waitFor()
          assert.equal((await draft.innerText()).trim(), '')
        } else {
          await action('填入本轮提示词').click()
          await guide.getByText(/提示词已填入项目输入框/).waitFor()
          const preview = await guide.locator('.lw-start-guide-prompt').innerText()
          assert.equal((await draft.innerText()).trim(), preview.trim())
        }
        assert.equal(await next.isEnabled(), false)
        const marker = 'WEAVE_GUIDE_ROUND_' + (i + 1)
        const preview = await guide.locator('.lw-start-guide-prompt').innerText()
        await draft.fill(preview + '\n' + marker)
        await button('发送消息').click()
        await guide.getByText(/项目对话已回应/).waitFor({ timeout: 60000 })
        assert.equal(await next.isEnabled(), false)
        await action('打开「' + labels[i] + '」').click()
        if (i === 0) {
          await page.getByText('真实分派样例笔记', { exact: true }).first().waitFor({ timeout: 30000 })
          await action('关闭使用指引').click()
          await page.reload({ waitUntil: 'domcontentloaded' })
          await page.locator('.lw-wordmark').waitFor()
          await entry.click()
          await action('继续科研快跑').click()
          await guide.getByText(/项目对话已回应/).waitFor()
        }
        await next.click()
      }
      await guide.getByRole('heading', { name: '你已走完科研快跑', exact: true }).waitFor()
      console.log('通过提示词编辑、自输入、实际 Bot 分派与原生画布、逐轮提交和刷新恢复')

      await action('开始进阶带练').click()
      const sendAdvanced = async (round, title) => {
        step = title
        await guide.getByRole('heading', { name: title, exact: true }).waitFor()
        assert.ok(await guide.locator('.lw-start-guide-prompt').evaluate(el =>
          el.clientHeight >= parseFloat(getComputedStyle(el).lineHeight) * 5),
        'Long guide prompts should show at least five lines without scrolling the prompt')
        await action('填入本轮提示词').click()
        await guide.getByText(/提示词已填入项目输入框/).waitFor()
        await draft.fill((await draft.innerText()) + '\nWEAVE_GUIDE_ROUND_' + round)
        await button('发送消息').click()
        await guide.getByText(/项目对话已回应/).waitFor({ timeout: 60000 })
      }
      await sendAdvanced(7, '把同范式、同职责的 Bot 聚合')
      await action('打开「练习·证据总览」').click()
      await button('展开「练习·证据总览」的来源 Bot').click()
      const members = page.getByRole('group', { name: '「练习·证据总览」的来源 Bot', exact: true })
      await members.getByRole('button', { name: '练习·资料摘录', exact: true }).waitFor()
      await members.getByRole('button', { name: '练习·证据核对', exact: true }).waitFor()
      await action('已查看，进入下一轮').click()

      await sendAdvanced(8, '让临时 Bot 完成交付后自动归档')
      await button('归档 Bot').click()
      await page.getByRole('group', { name: '已归档 Bot', exact: true })
        .getByRole('button', { name: '练习·一次性核对', exact: true }).waitFor()
      await action('打开「练习·一次性核对」').click()
      await page.getByText('一次性核对结果', { exact: true }).first().waitFor()
      await action('已查看，进入下一轮').click()

      step = '进阶项目工具'
      const nextTour = action('已查看，下一项')
      assert.equal(await nextTour.isEnabled(), false)
      await action('打开项目工具').click()
      await page.locator('[data-sidebar-right-open]').getByText('空间存储', { exact: true }).first().waitFor()
      await nextTour.click()

      step = '进阶助手设置'
      await action('打开助手头像设置').click()
      const prefs = page.getByRole('dialog', { name: '全局助手设置', exact: true })
      await prefs.getByRole('tab', { name: '人设与记忆', exact: true }).click()
      await prefs.getByRole('region', { name: '助手人设资料', exact: true }).waitFor()
      await prefs.getByRole('button', { name: '关闭助手资料', exact: true }).click()
      await nextTour.click()

      step = '进阶 Bot 设置'
      await action('打开「样例证据」').click()
      await button('修改功能 Bot 信息 样例证据').waitFor()
      await action('打开 Bot 设置').click()
      const botSettings = page.getByRole('dialog', { name: '修改功能 Bot 信息', exact: true })
      await botSettings.getByText('职责与关键词', { exact: true }).waitFor()
      await botSettings.getByRole('button', { name: '关闭功能 Bot 信息', exact: true }).click()
      await action('已查看，完成进阶').click()
      await guide.getByRole('heading', { name: '进阶带练已完成', exact: true }).waitFor()
      await action('回到项目对话').click()
      await guide.waitFor({ state: 'hidden' })
      console.log('通过真实聚合、临时 Bot 自动归档及三个原生入口')
      return
    }
    await setup.waitFor()
    assert.doesNotMatch(await setup.innerText(), /DeepSeek\s+(?:Account|账号)|LabWeave|\b(?:DSH|DS)\b|预览版|登录|注册/i)
    assert.equal(await page.getByRole('dialog').count(), 1)
    assert.equal(await setup.locator('input').count(), 1)
    assert.equal(await setup.locator('select').count(), 0)
    assert.equal(await setup.getByRole('combobox').count(), 1)
    assert.equal(await setup.locator('summary').count(), 0)
    const viewport = page.viewportSize()
    await page.setViewportSize({ width: 760, height: 620 })
    await page.evaluate(() => { document.documentElement.style.zoom = '1.25' })
    await setup.getByText('第一次使用 API Key？', { exact: true }).click()
    await setup.getByText(/在模型供应商的开发者控制台创建/).waitFor()
    await setup.getByText('暂时没有密钥？', { exact: true }).click()
    await setup.getByText(/选“稍后配置”可先创建项目/).waitFor()
    assert.ok(await setup.evaluate(el => el.scrollWidth <= el.clientWidth + 1))
    await page.evaluate(() => { document.documentElement.style.zoom = '' })
    await page.setViewportSize(viewport)
    if (process.argv.includes('--guide-offline')) {
      step = '无密钥时的使用指引'
      await setup.getByRole('button', { name: '先看科研快跑', exact: true }).waitFor()
      await setup.getByRole('button', { name: '稍后配置', exact: true }).click()
      await setup.waitFor({ state: 'hidden' })
      await page.setViewportSize({ width: 760, height: 620 })
      await page.emulateMedia({ colorScheme: 'dark' })
      await page.evaluate(() => { document.documentElement.style.zoom = '1.25' })
      const entry = page.getByRole('button', { name: '使用指引', exact: true }).first()
      const onboarding = page.getByRole('region', { name: '使用指引', exact: true })
      await onboarding.waitFor()
      await onboarding.getByText(/拖动旁边的「使用指引」方块.*Tab.*方向键/).waitFor()
      assert.equal(await page.locator('.lw-footer-bar').getByRole('button', { name: '使用指引', exact: true }).count(), 0)
      assert.equal(await button('使用指引').count(), 1)
      assert.ok(await onboarding.evaluate(el => {
        const bounds = el.getBoundingClientRect()
        return bounds.right <= innerWidth && bounds.left >= 0 && bounds.bottom <= innerHeight
          && Number.parseFloat(el.style.maxHeight) > 336
      }))
      assert.equal(await onboarding.locator('summary').count(), 0)
      const initialAnchor = await entry.boundingBox()
      assert.ok(Math.abs(initialAnchor.width - initialAnchor.height) < 1)
      const lines = entry.locator('.lw-guide-launch-text > span')
      assert.deepEqual(await lines.allTextContents(), ['使用', '指引'])
      assert.ok((await lines.nth(1).boundingBox()).y > (await lines.nth(0).boundingBox()).y)
      assert.equal(await entry.locator('svg').count(), 0)
      await page.mouse.move(initialAnchor.x + initialAnchor.width / 2, initialAnchor.y + initialAnchor.height / 2)
      await page.mouse.down()
      await page.mouse.move(110, 320, { steps: 12 })
      await page.mouse.up()
      const moved = await entry.boundingBox()
      const card = await onboarding.boundingBox()
      assert.ok(moved.x < initialAnchor.x - 100 && moved.y > initialAnchor.y + 100)
      assert.ok(card.x >= 0 && card.y >= 0 && card.x + card.width <= 760 && card.y + card.height <= 620)
      assert.ok(card.x >= moved.x + moved.width || card.x + card.width <= moved.x
        || card.y >= moved.y + moved.height || card.y + card.height <= moved.y)
      await entry.focus()
      await page.keyboard.press('ArrowDown')
      const keyboardMoved = await entry.boundingBox()
      assert.ok(keyboardMoved.y > moved.y + 10)
      await onboarding.getByRole('button', { name: '关闭使用指引', exact: true }).click()
      await onboarding.waitFor({ state: 'hidden' })
      assert.equal(await entry.evaluate(el => el === document.activeElement), true)
      await page.reload({ waitUntil: 'domcontentloaded' })
      await page.evaluate(() => { document.documentElement.style.zoom = '1.25' })
      await entry.waitFor()
      const restored = await entry.boundingBox()
      assert.ok(Math.abs(restored.x - keyboardMoved.x) < 4 && Math.abs(restored.y - keyboardMoved.y) < 4)
      assert.equal(await onboarding.count(), 0)
      await entry.click()
      await onboarding.getByRole('button', { name: '配置模型与新建项目', exact: true }).click()
      await onboarding.getByRole('button', { name: '模型与 API', exact: true }).click()
      const settings = page.locator('[data-shortcut-modal="settings"]')
      await settings.waitFor()
      await settings.getByRole('button', { name: '关闭', exact: true }).click()
      await settings.waitFor({ state: 'hidden' })
      await onboarding.getByRole('button', { name: '继续', exact: true }).click()
      const askAssistant = onboarding.getByRole('button', { name: '让助手创建', exact: true })
      const assistantDraft = page.locator('[data-composer-input][contenteditable=true]:visible').last()
      await askAssistant.click()
      await onboarding.getByText(/提示词已填入助手输入框/).waitFor()
      await assistantDraft.fill('我的助手草稿不能覆盖')
      await onboarding.getByRole('button', { name: '上一步', exact: true }).click()
      await onboarding.getByRole('button', { name: '继续', exact: true }).click()
      await askAssistant.click()
      await onboarding.getByText(/已保留你的草稿/).waitFor()
      assert.equal(await assistantDraft.innerText(), '我的助手草稿不能覆盖')
      await onboarding.getByRole('button', { name: '手动创建项目', exact: true }).click()
      const create = page.getByRole('dialog', { name: '新建项目', exact: true })
      await create.getByLabel('项目名称').fill('离线指引演练')
      await create.getByRole('button', { name: '创建', exact: true }).click()
      await onboarding.getByRole('heading', { name: '试发一条项目消息' }).waitFor()
      const draft = page.locator('[data-composer-input][contenteditable=true]:visible').last()
      await draft.fill('不要覆盖我的草稿')
      await onboarding.getByRole('button', { name: '填入示例', exact: true }).click()
      await onboarding.getByText(/已保留你原来的草稿/).waitFor()
      assert.equal(await draft.innerText(), '不要覆盖我的草稿')
      await onboarding.getByRole('button', { name: '关闭使用指引', exact: true }).click()
      await entry.click()
      await onboarding.getByRole('heading', { name: '试发一条项目消息' }).waitFor()
      console.log('通过悬浮方块拖动、键盘移动、缩放与位置恢复，以及离线建项目与继续指引')

      return
    }
    step = '首次保存模型配置'
    await setup.getByLabel('模型供应商', { exact: true }).click()
    await page.locator('[role="listbox"] [role="option"][data-value="openai"]').click()
    await setup.getByLabel('API Key', { exact: true }).fill('sk-e2e-imported-1234')
    await setup.getByRole('button', { name: '保存并继续', exact: true }).click()
    await setup.waitFor({ state: 'hidden' })

    step = '验证 API 配置写入原生模型设置并在重新打开后生效'
    await page.reload()
    await page.locator('.lw-wordmark').waitFor()
    await page.getByRole('button', { name: /gpt[- ]4o[- ]mini/i }).first().waitFor()
    assert.equal(await page.getByRole('dialog').count(), 0)
    await button('模型与 API').click()
    const modal = page.locator('[data-shortcut-modal="settings"]')
    await modal.waitFor()
    await modal.getByText(/Custom LLM|openai/i).first().waitFor()
    await modal.getByRole('button', { name: '关闭', exact: true }).click()
    await modal.waitFor({ state: 'hidden' })

    step = '新建项目并验证主聊天自动兼容已配置模型'
    await button('新建项目').click()
    const projForm = page.getByRole('dialog', { name: '新建项目' })
    await projForm.getByLabel('项目名称').fill('新项目兼容')
    await projForm.getByRole('button', { name: '创建', exact: true }).click()
    const projectBar = page.getByRole('navigation', { name: '新项目兼容 项目功能' })
    await projectBar.waitFor()
    await page.getByRole('button', { name: /gpt[- ]4o[- ]mini/i }).waitFor({ timeout: 10000 })
    await page.waitForFunction(async () => {
      const sessionId = [...document.querySelectorAll('[data-conversation-session]')]
        .find(el => el.getClientRects().length)?.getAttribute('data-conversation-session')
      if (!sessionId) return false
      const view = await fetch('/api/labweave/project', {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({sessionId, action: 'view'})})
      return view.ok && (await view.json()).name === '新项目兼容'
    })

    const mainBox = page.locator('[contenteditable=true]:visible').last()
    await mainBox.waitFor({ timeout: 10000 })
    await mainBox.click()
    await mainBox.fill('MAIN_CHAT_PING')
    const sendMainBtn = button('发送消息')
    await page.waitForFunction(() => {
      const btn = [...document.querySelectorAll('button')].find(b => b.getAttribute('aria-label') === '发送消息' || b.textContent?.trim() === '发送消息')
      return btn && !btn.disabled
    }, { timeout: 10000 }).catch(() => {})
    await sendMainBtn.click()
    await page.getByText('STUB_MODEL_OK', { exact: false }).first().waitFor({ timeout: 45000 })
    step = '验证 Weave 工具卡及其原始参数'
    const processRow = page.locator('button[data-turn-process][data-turn-process-tool-calls="1"]').last()
    if (await processRow.getAttribute('aria-expanded') === 'false') await processRow.click()
    const calls = page.locator('[data-step-process]').getByRole('button', {name: /已调用工具/}).first()
    if (await calls.getAttribute('aria-expanded') === 'false') await calls.click()
    const projectTool = page.locator('[data-tool="labweave_memory_search"]').last()
    const toolHeader = projectTool.locator('[data-disclosure-row]')
    await toolHeader.getByText(/查找项目记忆/).first().waitFor()
    assert.doesNotMatch(await toolHeader.innerText(), /labweave_memory_search/)
    await toolHeader.click()
    await projectTool.getByText(/"query":\s*"DSH 论文 \$DSH_HOME"/).first().waitFor()

    step = '验证新项目功能 Bot 自动使用新配置的自定义模型并对话'
    await projectBar.getByRole('button', { name: '点子', exact: true }).click()
    await page.waitForTimeout(400)
    const diag = await page.evaluate(() => ({
      regions: [...document.querySelectorAll('[role="region"], section[aria-label]')].map(el => el.getAttribute('aria-label')),
      mains: [...document.querySelectorAll('main')].map(el => el.getAttribute('aria-label')),
      lwPages: document.querySelectorAll('.lw-page, .lw-panel').length,
      ideasMainText: document.querySelector('main[aria-label="新项目兼容的点子"]')?.innerText || '',
    }))
    console.log('AFTER_IDEAS_CLICK_DIAG:', JSON.stringify(diag))
    const ideas = page.getByRole('region', { name: '点子', exact: true })
    await ideas.waitFor({ timeout: 15000 })

    const composerBox = await ideas.locator('.lw-fbot-composer').boundingBox()
    assert.ok(composerBox && composerBox.height <= 96, `Composer 高度超限: ${JSON.stringify(composerBox)}`)

    assert.equal(await ideas.locator('select[aria-label="功能对话模型"], .lw-fbot-model-select').count(), 0)

    await ideas.getByLabel('向 点子 发送消息').fill('FEATURE_BOT_PING')
    await ideas.getByRole('button', { name: '发送', exact: true }).click()
    await ideas.getByText('STUB_MODEL_OK', { exact: false }).waitFor({ timeout: 45000 })
  } catch (err) {
    console.error('FAILED AT STEP:', step)
    console.error('ON_FAIL_IDEAS_MAIN_TEXT:', await page.locator('main[aria-label="新项目兼容的点子"]').innerText({ timeout: 2000 }).catch(() => 'NONE'))
    console.error('ON_FAIL_BODY_SNIPPET:', (await page.locator('body').innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 500))
    console.error(err)
    process.exitCode = 1
  } finally {
    await browser.close()
  }
}

run()
