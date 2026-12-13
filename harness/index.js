// The host owns chat history. Atlas owns document selection, model calls and evidence.
export const name = 'research-atlas'
export const inject = ['llm']

const endpoint = 'http://127.0.0.1:8765'
const model = { provider: name, id: 'atlas', name: 'Research Atlas' }

export function lastQuestion(messages) {
  // Harness also publishes clock and workspace context as user-role messages.
  const turn = messages.findLast(message => message.role === 'user' && message.source?.kind === 'user')
  const content = turn?.content

  if (typeof content === 'string') return content.trim()
  if (!Array.isArray(content)) return ''

  return content.filter(block => block.type === 'text').map(block => block.text).join('\n').trim()
}

class Atlas {
  providerInfo() { return { id: name, name: 'Research Atlas' } }
  providerRetryPolicy() {}
  imageRequestPricing() {}
  imageRequestTarget(_provider, _model, image) { return { ...image, maxBytes: image.bytes } }

  async listModels() { return [model] }
  async resolveModel() { return model }
  async prepareCall() { return { model, stream: options => this.stream(options) } }

  async *stream({ messages, sessionId, purpose, signal }) {
    const message = lastQuestion(messages)
    let text
    let usage = { inputTokens: 0, outputTokens: 0 }

    yield { type: 'block-start', index: 0, blockType: 'text' }

    if (purpose) {
      text = message.slice(0, 60) || 'Research Atlas'
    } else {
      try {
        const response = await fetch(endpoint + '/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message, session_id: 'dsh-' + sessionId }),
          signal,
        })
        const result = await response.json()

        if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Check your question and paper selection.')

        text = result.answer
        usage = { inputTokens: result.usage.input, outputTokens: result.usage.output }
      } catch (error) {
        if (signal?.aborted) throw error
        text = 'Research Atlas · ' + (error.message === 'fetch failed' ? 'Start the local service with `uv run atlas serve`.' : error.message)
      }
    }

    yield { type: 'text-delta', index: 0, text }
    yield { type: 'block-end', index: 0, block: { type: 'text', text } }
    yield { type: 'usage', usage }
    yield { type: 'finish', reason: { kind: 'stop' } }
  }
}

export function apply(ctx) {
  ctx.llm.registerAdapter([name], new Atlas())
}
