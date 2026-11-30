const assert = require('node:assert/strict')
const test = require('node:test')

test('one batch reserves isolated Bot workers and only archives completed assigned results', async () => {
  const { createBotDelegation } = await import('../plugins/dsh-labweave-workspace/host/bot-delegation.js')
  const bots = [
    { id: 'notes-id', label: '论文笔记', paradigm: 'notes', layout: 'library', assignments: [{ kind: 'duty', instruction: '报告页码' }] },
    { id: 'engineering-id', label: '复现实验', paradigm: 'engineering', layout: 'matrix' },
  ]
  const launches = []
  const archived = []
  const tracked = []
  let tool, draftTool, guard
  let request
  let checkpoint
  let receiptMetrics = {}
  const receiptFiles = [{ path: 'outputs/result.csv', id: 'generated_result' }]
  const controller = new AbortController()
  const parent = { session: { header: { id: 'parent' } } }
  let mode = 'workspace-write'
  const ctx = {
    tools: { register: definition => {
      if (definition.name === 'labweave_bot_delegate') tool = definition
      if (definition.name === 'labweave_bot_canvas_draft') draftTool = definition
    }, guard: fn => { guard = fn } },
    sandboxPolicy: { resolve: () => ({ mode }) },
    subagents: {
      getProvider: () => ({}),
      resolveMaxDepth: () => 1,
      async startActivation(spec) {
        let finish
        const result = new Promise(resolve => { finish = resolve })
        launches.push({ spec, finish })
        return { result, async dispose() {} }
      },
    },
  }
  const delegation = createBotDelegation(ctx, {
    caller: () => ({ row: { scope: 'project-a', features: bots }, workspace: { path: 'project-path' } }),
    requestState: () => request,
    output: {},
    layoutFields: { eventDate: { type: 'string' }, relationLabel: { type: 'string' } },
    async call(route, data) {
      if (route === 'project-flow') return { version: 1 }
      if (route === 'bot-dispatch-verify') return checkpoint
      if (route === 'bot-dispatch-start' || route === 'bot-dispatch-update') {
        tracked.push({ route, ...data })
        return { ok: true }
      }
      if (route === 'bot-dispatch-draft') {
        tracked.push({ route, ...data })
        return { id: 'draft-card' }
      }
      if (data.action === 'bot/execution_receipt') return {
        runId: 'run-8192', metrics: receiptMetrics, files: receiptFiles,
      }
      assert.equal(route, 'project')
      archived.push(data.args)
      return { id: 'saved-note' }
    },
  })
  const exec = { agent: parent, signal: controller.signal }
  await assert.rejects(tool.execute({ assignments: [{ featureId: 'other-project', task: 'out of scope' }] }, exec))
  const blocked = JSON.parse(await tool.execute({
    assignments: [{ featureId: bots[0].id, task: '核对下一批资料', dependsOn: ['unfinished'] }],
  }, exec))
  assert.equal(blocked[0].status, 'blocked')
  assert.match(blocked[0].detail, /前置/)
  assert.equal(launches.length, 0)
  assert.equal(tracked.length, 0)
  const pending = tool.execute({ assignments: bots.map(bot => ({ featureId: bot.id, task: bot.label })) }, exec)
  await Promise.resolve()
  assert.equal(launches.length, 2)
  assert.equal(tracked[0].parentSessionId, parent.session.header.id)
  assert.equal(tracked[0].jobs.length, 2)
  const [notes, engineering] = launches.map(run => ({ session: { header: { id: run.spec.childId } } }))
  assert.equal(delegation.binding(notes).bot.id, bots[0].id)
  assert.match(launches[0].spec.prompt[0].text, /报告页码/)
  assert.match(launches[0].spec.prompt[0].text, /weave-research-notes/)
  assert.match(launches[1].spec.prompt[0].text, /weave-research-engineering/)
  assert.equal(launches[0].spec.provider, 'spawn')
  assert.equal(guard({ agent: notes, name: 'labweave_paper_search' }), undefined)
  assert.equal(guard({ agent: notes, name: 'labweave_paper_citations' }), undefined)
  assert.equal(guard({ agent: notes, name: 'labweave_paper_neighbors' }), undefined)
  assert.equal(guard({ agent: notes, name: 'labweave_evidence_add' }), undefined)
  assert.ok(guard({ agent: notes, name: 'labweave_paper_search', arguments: { projectId: 'project-b' } }))
  assert.ok(guard({ agent: notes, name: 'labweave_experiment_list' }))
  assert.equal(guard({ agent: engineering, name: 'labweave_experiment_list' }), undefined)
  assert.ok(guard({ agent: notes, name: 'labweave_memory_search', arguments: { projectId: 'project-b' } }))
  assert.ok(guard({ agent: engineering, name: 'labweave_sandbox_run' }))
  assert.equal(guard({ agent: engineering, name: 'bash' }), undefined)
  assert.ok(guard({ agent: notes, name: 'bash' }))
  mode = 'read-only'
  assert.ok(guard({ agent: engineering, name: 'bash' }))
  assert.ok(guard({ agent: notes, name: 'labweave_evidence_add' }))
  mode = 'workspace-write'
  assert.equal(guard({ agent: notes, name: 'labweave_bot_canvas_draft' }), undefined)
  await assert.rejects(draftTool.execute({ key: 'note', title: '准备', text: '待核验' }, exec))
  await draftTool.execute({ key: 'note', title: '准备', text: '待核验' }, { ...exec, agent: notes })
  assert.equal(tracked.find(item => item.route === 'bot-dispatch-draft').id, launches[0].spec.childId)
  launches[1].finish({ stopReason: 'error' })
  assert.equal(draftTool.parameters.properties.eventDate.type, 'string')
  assert.equal(launches[0].spec.outputSchema.properties.relationLabel.type, 'string')
  launches[0].finish({ stopReason: 'completed', structured: {
    title: '来源', answer: '第 4 页', outcome: 'completed', eventDate: '2026-11-20', relationLabel: '支持',
  } })
  const result = JSON.parse(await pending)
  assert.deepEqual(result.map(item => item.status), ['completed', 'incomplete'])
  assert.equal(result[0].recordId, 'saved-note')
  assert.deepEqual(archived.map(item => item.featureId), [bots[0].id])
  const workerResult = tracked.find(item => item.route === 'bot-dispatch-draft' && item.args.key === 'worker-result')
  assert.equal(workerResult.args.eventDate, '2026-11-20')
  assert.equal(archived[0].relationLabel, '支持')
  assert.equal(tracked.find(item => item.status === 'completed').result.recordId, 'saved-note')
  assert.equal(tracked.filter(item => item.status === 'running').length, 2)
  assert.ok(guard({ agent: notes, name: 'labweave_memory_search' }))

  request = { requestId: 'one-example', decision: { exampleFirst: true }, results: new Map() }
  const sample = { featureId: bots[0].id, task: '从指定论文核对一项指标', saveResult: false }
  const dispatch = (...assignments) => tool.execute({ assignments }, exec)
  assert.equal(JSON.parse(await dispatch(sample, sample))[0].status, 'blocked')
  const [first, overlapping] = [dispatch(sample), dispatch(sample)]
  assert.equal(JSON.parse(await overlapping)[0].status, 'blocked')
  assert.match(launches.at(-1).spec.prompt[0].text, /单个样例作为本轮交付/)
  launches.at(-1).finish({ stopReason: 'completed', structured: { title: '指标', answer: '见第 2 页', outcome: 'completed' } })
  assert.equal(JSON.parse(await first)[0].status, 'completed')
  assert.equal(JSON.parse(await dispatch(sample))[0].status, 'blocked')
  assert.equal(launches.length, 3)
  request = {requestId: 'verification', decision: {handoffs: [{from: bots[0].id, to: bots[1].id}]}, results: new Map()}
  const verify = {featureId: bots[1].id, task: '对照原文复核'}
  assert.equal(JSON.parse(await dispatch(verify))[0].status, 'blocked')
  request.results.set('upstream', {childSessionId: 'upstream', featureId: bots[0].id, status: 'completed', policyVersion: 1})
  assert.equal(JSON.parse(await dispatch(verify))[0].status, 'blocked')
  request.results.get('upstream').recordId = 'saved-note'
  const review = dispatch(verify)
  await new Promise(resolve => setImmediate(resolve))
  assert.match(launches.at(-1).spec.prompt[0].text, /saved-note/)
  launches.at(-1).finish({stopReason: 'completed', structured: {title:'复核', answer:'已核对', outcome:'completed'}})
  assert.equal(JSON.parse(await review)[0].status, 'needs_follow_up')

  request = { requestId: 'actual-run', results: new Map() }
  const run = { featureId: bots[1].id, task: '实际计算参数并写出 CSV', requiresExecution: true }
  mode = 'read-only'
  assert.equal(JSON.parse(await dispatch(run))[0].status, 'blocked')
  mode = 'workspace-write'
  const scriptOnly = dispatch(run)
  await new Promise(resolve => setImmediate(resolve))
  launches.at(-1).finish({ stopReason: 'completed', structured: { title: '核算', answer: '脚本已保存', outcome: 'completed' } })
  const incomplete = JSON.parse(await scriptOnly)[0]
  assert.equal(incomplete.status, 'needs_follow_up')
  assert.equal(incomplete.recordId, undefined)
  const rerun = dispatch({ ...run, requiresExecution: undefined, retryOf: incomplete.childSessionId })
  await new Promise(resolve => setImmediate(resolve))
  const worker = { session: { header: { id: launches.at(-1).spec.childId } } }
  assert.equal(guard({ agent: worker, name: 'pwsh' }), undefined)
  assert.ok(guard({ agent: notes, name: 'pwsh' }))
  delegation.binding(worker).executionOutputs.add('outputs/result.csv')
  launches.at(-1).finish({ stopReason: 'completed', structured: { title: '核算', answer: '得到 8192', outcome: 'completed' } })
  const verifiedRun = JSON.parse(await rerun)[0]
  assert.equal(verifiedRun.status, 'completed')
  assert.equal(verifiedRun.execution.runId, 'run-8192')
  assert.equal(verifiedRun.files[0].path, 'outputs/result.csv')

  const countBeforeDuplicate = launches.length
  assert.equal(JSON.parse(await dispatch(run))[0].status, 'blocked')
  assert.equal(launches.length, countBeforeDuplicate)
  const fast = dispatch({ ...run, workKey: 'fresh-check', finishOnReceipt: true, expectedOutputs: ['outputs/result.csv'] })
  await new Promise(resolve => setImmediate(resolve))
  const fastWorker = { session: { header: { id: launches.at(-1).spec.childId } } }
  const job = delegation.binding(fastWorker)
  assert.match(guard({ agent: fastWorker, name: 'labweave_experiment_record', arguments: { status: 'running' } }), /一次登记/)
  job.executionOutputs.add('outputs/unrelated.csv')
  assert.equal(guard({ agent: fastWorker, name: 'pwsh' }), undefined)
  job.executionOutputs.add('outputs/result.csv')
  assert.match(guard({ agent: fastWorker, name: 'pwsh' }), /约定结果/)
  assert.equal(guard({ agent: fastWorker, name: 'read' }), undefined)
  assert.equal(guard({ agent: fastWorker, name: 'labweave_experiment_record', arguments: { status: 'completed' } }), undefined)
  job.resolveExecution({ stopReason: 'completed',
    execution: { runId: 'run-fast', files: [{ id: 'generated_fast', path: 'outputs/result.csv' }] },
    structured: { title: '核算', answer: '8192', outcome: 'completed' } })
  const immediate = JSON.parse(await fast)[0]
  assert.equal(immediate.status, 'completed')
  assert.equal(immediate.execution.runId, 'run-fast')

  // A normal engineering task must be able to correct its outputs before publishing.
  const checkedRun = { ...run, workKey: 'checked-run', finishOnReceipt: true, expectedOutputs: ['outputs/result.csv', 'outputs/summary.json'],
    metricChecks: [{ name: 'accuracy', min: 0.9 }] }
  const checked = dispatch(checkedRun)
  await new Promise(resolve => setImmediate(resolve))
  const checkedWorker = { session: { header: { id: launches.at(-1).spec.childId } } }
  const checkedJob = delegation.binding(checkedWorker)
  assert.equal(checkedJob.finishOnReceipt, false)
  checkedJob.executionOutputs.add('outputs/result.csv')
  checkedJob.executionOutputs.add('outputs/summary.json')
  assert.equal(guard({ agent: checkedWorker, name: 'pwsh' }), undefined)
  receiptMetrics = { accuracy: 0.8 }
  const savedBefore = archived.length
  launches.at(-1).finish({ stopReason: 'completed', structured: { title: '核算', answer: '已运行', outcome: 'completed' } })
  const rejected = JSON.parse(await checked)[0]
  assert.equal(rejected.status, 'needs_follow_up')
  assert.match(rejected.detail, /summary.json/)
  assert.match(rejected.detail, /accuracy.*0.8.*0.9/)
  assert.equal(rejected.execution.runId, 'run-8192')
  assert.equal(archived.length, savedBefore)

  // Simulate the next turn reading the failed task from persisted detail.
  request = { requestId: 'continue-run', results: new Map(),
    previous: { ...rejected, id: rejected.childSessionId } }
  const continuation = dispatch({ featureId: bots[1].id, task: '核对已有结果，继续修正' })
  await new Promise(resolve => setImmediate(resolve))
  const resumed = tracked.filter(item => item.route === 'bot-dispatch-start').at(-1).jobs[0]
  assert.equal(resumed.retryOf, rejected.childSessionId)
  assert.deepEqual(resumed.expectedOutputs, checkedRun.expectedOutputs)
  assert.deepEqual(resumed.metricChecks, checkedRun.metricChecks)
  assert.match(launches.at(-1).spec.prompt[0].text, /preserve existing artifacts/)
  const resumedWorker = { session: { header: { id: launches.at(-1).spec.childId } } }
  for (const path of checkedRun.expectedOutputs) delegation.binding(resumedWorker).executionOutputs.add(path)
  receiptMetrics = { accuracy: 0.9 }
  receiptFiles.push({ path: 'outputs/summary.json', id: 'generated_summary' })
  launches.at(-1).finish({ stopReason: 'completed', structured: { title: '核算', answer: '准确率 0.9', outcome: 'completed' } })
  assert.equal(JSON.parse(await continuation)[0].status, 'completed')

  const protocol = { reference: 'labels.csv', predictions: 'outputs/result.csv', minAccuracy: 0.9 }
  request = { requestId: 'checkpoint-resume', results: new Map(),
    previous: { id: 'interrupted-run', featureId: bots[1].id, status: 'interrupted',
      requiresExecution: true, expectedOutputs: [protocol.predictions], evaluationProtocol: protocol } }
  checkpoint = { reusedFrom: 'interrupted-run', receipt: {
    runId: 'original-run', files: [{ id: 'generated_result', path: protocol.predictions }],
  }, evaluation: { status: 'passed', sha256: { [protocol.predictions]: 'matches' },
    checks: [{ detail: '按样本重新计算：9/10。' }] } }
  const launchesBeforeResume = launches.length
  const recovered = JSON.parse(await dispatch({ featureId: bots[1].id, task: '继续原交付', reuseCheckpoint: true }))[0]
  assert.equal(launches.length, launchesBeforeResume)
  assert.equal(recovered.status, 'completed')
  assert.equal(recovered.reusedFrom, 'interrupted-run')
  assert.equal(recovered.execution.runId, 'original-run')
  assert.match(recovered.answer, /9\/10/)

  const third = { id: 'synthesis', label: '综合分析', paradigm: 'ideas', layout: 'reasoning' }
  bots.push(third)
  request = { requestId: 'two-prerequisites', decision: { handoffs: bots.slice(0, 2)
    .map(bot => ({ from: bot.id, to: third.id })) }, results: new Map() }
  request.results.set('first-evidence', { childSessionId: 'first-evidence', featureId: bots[0].id,
    status: 'completed', policyVersion: 1, recordId: 'first-note' })
  const synthesis = { featureId: third.id, task: '综合两条正式记录', workKey: 'synthesis' }
  const countBeforeGate = launches.length
  assert.equal(JSON.parse(await dispatch(synthesis))[0].status, 'blocked')
  assert.equal(launches.length, countBeforeGate)
  request.results.set('second-evidence', { childSessionId: 'second-evidence', featureId: bots[1].id,
    status: 'completed', policyVersion: 1, recordId: 'second-note' })
  const dependent = dispatch(synthesis)
  await new Promise(resolve => setImmediate(resolve))
  assert.deepEqual(tracked.filter(item => item.route === 'bot-dispatch-start').at(-1).jobs[0].dependsOn,
    ['first-evidence', 'second-evidence'])
  launches.at(-1).finish({ stopReason: 'completed', structured: { title: '综合', answer: '复核完毕',
    outcome: 'completed', sources: [{ recordId: 'first-note' }, { recordId: 'second-note' }] } })
  assert.equal(JSON.parse(await dependent)[0].status, 'completed')

})
