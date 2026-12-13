import test from 'node:test'
import assert from 'node:assert/strict'

import { apply, lastQuestion } from './index.js'

const question = { role: 'user', source: { kind: 'user' }, content: [{ type: 'text', text: 'Which row wins?' }] }
const context = { role: 'user', source: { kind: 'time-context' }, content: 'Clock data' }

test('only text deliberately entered by the user reaches the solver', () => {
  const input = [{ ...question, content: 'Previous question' }, question, context]
  assert.equal(lastQuestion(input), 'Which row wins?')
  assert.equal(lastQuestion([context]), '')
  assert.equal(lastQuestion([{ ...question, content: [{ type: 'image' }] }]), '')
})

test('each session reads its own agent response', async t => {
  let adapter
  apply({ llm: { registerAdapter: (_, value) => { adapter = value } } })

  t.mock.method(globalThis, 'fetch', async (url, request) => {
    assert.equal(url, 'http://127.0.0.1:8765/api/chat')
    assert.deepEqual(JSON.parse(request.body), { session_id: 'dsh-test', message: 'Which row wins?' })
    return Response.json({ answer: 'Tied.', usage: { input: 32, output: 4 } })
  })

  const { stream } = await adapter.prepareCall()
  const events = await Array.fromAsync(stream({ sessionId: 'test', messages: [question, context] }))

  assert.equal(events.at(1).text, 'Tied.')
  assert.deepEqual(events.at(-2).usage, { inputTokens: 32, outputTokens: 4 })
  assert.equal(events.at(-1).reason.kind, 'stop')
})
