import { hits } from './catalog.js'
import { esc, format, icon, samples, steps, traceLink } from './shared.js'

export function welcome(paper) {
  const match = samples.find(item => item.source === paper?.source)
  const lead = paper ? 'Ask about this paper' : 'What does the evidence say?'
  const explanation = paper ? 'Read a passage, test a claim or follow a reference to its source.' :
    'Check a claim against the numbers in a paper. Follow the answer back to the original table.'

  const actions = paper ? [
    { type: 'prompt', question: match?.question || 'What are the main findings of this paper?', label: 'Ask a question' },
    { type: 'prompt', question: 'Summarize the main research question with a quote from the paper.', label: 'Read the paper' },
  ] : [
    { type: 'example', id: 'xtreme', label: 'Check a claim · XTREME', question: samples[0].question },
    { type: 'example', id: 'bert', label: 'Explain a method · BERT', question: samples[2].question },
  ]

  return `<section id="welcome">
    <h1>${lead}</h1>
    <p>${explanation}</p>
    <div class="suggestions">
      ${actions.map(a => `<button data-action="${a.type}" data-id="${a.id || ''}" data-question="${esc(a.question)}">
        <span><small>${a.label}</small>${esc(a.question)}</span>${icon('arrow', 18)}
      </button>`).join('')}
    </div>
  </section>`
}

export function userMessage(text) {
  return `<div class="user"><span>${esc(text)}</span></div>`
}

export function answer(turn) {
  const second = turn.steps.reduce((total, step) => total + step.ms, 0) / 1000
  const actions = turn.result || turn.selection ? ['evidence', 'View evidence'] : turn.quotes?.length ? ['evidence', 'Show sources'] : ['outline', 'Outline']
  const content = turn.search ? hits(turn.search, true) : `<div class="reply">${format(turn.answer)}</div>`

  return `
    <article data-turn="${turn.id}">
      ${userMessage(turn.message)}
      <header><img src="/assets/mark.svg" width="23" alt="">Research Atlas</header>
      <details>
        <summary>${icon('right', 14)} ${turn.steps.length} steps · ${second.toFixed(1)} s</summary>
        <ol>${turn.steps.map(step => `<li>${esc(steps[step.name] || step.name)} <span>${step.ms} ms</span></li>`).join('')}</ol>
        <small>${esc(turn.model)} · ${turn.usage.input} in / ${turn.usage.output} out</small>
      </details>
      ${content}
      <footer>
        ${turn.paper_id && !turn.search ? `<button class="bordered" data-action="review" data-tab="${actions[0]}">
          ${icon(actions[0], 15)}${actions[1]}</button>` : ''}
        ${traceLink(turn)}
        <span class="spacer"></span>
        <button class="icon" data-action="copy" title="Copy answer" aria-label="Copy answer">${icon('copy', 15)}</button>
      </footer>
    </article>`
}

export function progress(running) {
  if (!running) return ''

  const label = steps[running.at(-1)?.name] || 'Preparing paper'
  return `<div class="busy"><span class="spinner"></span>${label}…</div>`
}
