// Exercise the installed DSH Web session API with a fresh workspace and a synthetic file.
const fs = require('node:fs')
const path = require('node:path')
const { randomBytes, randomUUID } = require('node:crypto')
const { pathToFileURL } = require('node:url')
const { setTimeout: delay } = require('node:timers/promises')
const [entry, overlay, port, model, context] = process.argv.slice(2)
const root = path.dirname(path.dirname(entry))
const load = file => import(pathToFileURL(path.join(root, file)))
const expect = (ok, step) => {
  if (!ok) throw new Error('Failed check: ' + step)
}

async function run() {
  const { runProfile } = await load('lib/profile-boot.js')
  const { loadLayeredEnv } = await load('node_modules/@deepseek-ai/dsh-app-boot/lib/index.js')
  const host = await runProfile({
    environment: loadLayeredEnv('dsh'),
    profile: 'web',
    patchFiles: [overlay],
    args: ['--host', '127.0.0.1', '--port', port, '--no-open']
  })
  try {
    const api = host.ctx.sessionController
    const { sessionId } = await api.create({ cwd: process.cwd(), agentPreset: 'qwen-reader' })
    const inspect = async () => (await api.inspect(sessionId)).events
    const initial = await inspect()
    expect(initial.find(e => e.type === 'sandbox/mode')?.data.mode === 'read-only', 'read-only')
    const { selected } = await api.selectModel({ sessionId, provider: 'localqwen', model })
    expect(selected?.provider === 'localqwen' && selected?.model === model, 'provider')
    const marker = randomBytes(8).toString('hex')
    const file = 'sample.txt'
    fs.writeFileSync(file, marker + '\n' + '一行测试文本。\n'.repeat(86), { flag: 'wx' })
    await api.prompt({
      sessionId, requestId: randomUUID(), mode: 'queue',
      content: [{ type: 'text', text: '请使用 read 工具读取当前工作区的 sample.txt，只输出第一行的完整字符串。' }]
    }, new AbortController().signal)
    for (let tick = 0; tick < 900; tick++) {
      const events = (await inspect()).slice(initial.length)
      if (events.some(e => e.type === 'turn/end')) {
        const ctx = events.find(e => e.type === 'request/context')
        expect(ctx?.data.contextWindow === Number(context), 'context')
        const call = events.find(e => e.type === 'tool/call' && e.data.name === 'read')
        const result = events.find(e => e.type === 'tool/result' &&
          e.data.message?.toolCallId === call?.data.callId && !e.data.message?.isError)
        expect(call && JSON.stringify(result?.data.message.content || []).includes(marker), 'read')
        const answer = events.filter(e => e.type === 'assistant/message').at(-1)
        expect(JSON.stringify(answer?.data.message.content || []).includes(marker), 'answer')
        console.log('DSH synthetic file check passed.')
        return
      }
      await delay(400)
    }
    throw new Error('Failed check: timeout')
  } finally {
    await host.shutdown.shutdown(0)
  }
}

run().catch(error => {
  console.error(/^Failed check: \w+/.test(error.message) ? error.message : 'DSH test failed during setup.')
  process.exitCode = 1
})
