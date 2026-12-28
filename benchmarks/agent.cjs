// One isolated, read-only DSH session. Keep the host's startup URL and logs private.
const fs = require('node:fs')
const path = require('node:path')
const { randomUUID } = require('node:crypto')
const { pathToFileURL } = require('node:url')
const { setTimeout: delay } = require('node:timers/promises')
const [entry, overlay, port, model, windowSize] = process.argv.slice(2)
const load = name => import(pathToFileURL(path.join(path.dirname(path.dirname(entry)), name)))

async function run() {
  const { task, evidence } = JSON.parse(fs.readFileSync(0, 'utf8'))
  const { runProfile } = await load('lib/profile-boot.js')
  const { loadLayeredEnv } = await load('node_modules/@deepseek-ai/dsh-app-boot/lib/index.js')
  const host = await runProfile({
    environment: loadLayeredEnv('dsh'), profile: 'web', patchFiles: [overlay],
    args: ['--host', '127.0.0.1', '--port', port, '--no-open']
  })
  try {
    const api = host.ctx.sessionController
    const { sessionId } = await api.create({ cwd: process.cwd(), agentPreset: 'qwen-reader' })
    const events = async () => (await api.inspect(sessionId)).events
    const initial = await events()
    if (initial.find(e => e.type === 'sandbox/mode')?.data.mode !== 'read-only') throw Error()
    const { selected } = await api.selectModel({ sessionId, provider: 'localqwen', model })
    if (selected?.provider !== 'localqwen' || selected?.model !== model) throw Error()
    const start = performance.now()
    await api.prompt({
      sessionId, requestId: randomUUID(), mode: 'queue',
      content: [{ type: 'text', text: '请使用只读文件工具，完成下列任务。' + task }]
    }, new AbortController().signal)
    while (performance.now() - start < 300000) {
      const turn = (await events()).slice(initial.length)
      if (!turn.some(e => e.type === 'turn/end')) {
        await delay(100)
        continue
      }
      const seconds = (performance.now() - start) / 1000
      const contexts = turn.filter(e => e.type === 'request/context')
      if (!contexts.length || contexts.some(e => e.data.contextWindow !== Number(windowSize))) throw Error()
      const calls = turn.filter(e => e.type === 'tool/call')
      const results = turn.filter(e => e.type === 'tool/result' &&
        calls.some(call => call.data.callId === e.data.message?.toolCallId) && !e.data.message.isError)
      const data = results.map(e => JSON.stringify(e.data.message.content)).join('\n')
      const messages = turn.filter(e => e.type === 'assistant/message')
      const content = messages.at(-1)?.data.message?.content || []
      const answer = content.filter(c => c.type === 'text').map(c => c.text).join('').trim()
      // No local paths, arguments or free-form tool payloads are included in the result.
      const exact = /^([A-Z]{2}[0-9]{4}|[0-9]{1,4})$/.test(answer)
      console.log('CASE_RESULT ' + JSON.stringify({
        seconds: +seconds.toFixed(3), tools: calls.map(c => c.data.name),
        successful_tools: results.length, evidence_seen: evidence.every(s => data.includes(s)),
        model_steps: messages.length, exact_candidate: exact, answer: exact ? answer : '(non-exact format)'
      }))
      return
    }
    throw Error()
  } finally {
    await host.shutdown.shutdown(0)
  }
}
run().catch(() => { process.exitCode = 1 })
