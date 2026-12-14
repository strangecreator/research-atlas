export const $ = selector => document.querySelector(selector)
export const $$ = selector => Array.from(document.querySelectorAll(selector))

const glyphs = {
  up: 'M12 19V5m-6 6 6-6 6 6',
  left: 'm15 6-6 6 6 6',
  right: 'm9 6 6 6-6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  external: 'M14 4h6v6m0-6L9 15m1-10H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  close: 'M6 6l12 12M6 18 18 6',
  download: 'M12 4v11m-4-4 4 4 4-4M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4',
  upload: 'M12 15V4m-4 4 4-4 4 4M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4',
  search: 'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM16 16l5 5',
  clip: 'M19 11 10 20A5 5 0 0 1 3 13L13 3a3.5 3.5 0 0 1 5 5L8.5 17.5a2 2 0 0 1-3-3L14 6',
  books: 'M4 4v16M8 4v16m5-15 4-1 4 15-4 1z',
  outline: 'M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5',
  paper: 'M5 3h10l4 4v14H5zM14 3v5h5m-10 4h6m-6 4h4',
  tables: 'M3 4h18v16H3zM3 9h18M3 14.5h18M10 9v11',
  evidence: 'M4 20V10m6 10V4m6 16v-7m5 7H2',
  trace: 'M3 5h4v4H3zm0 10h4v4H3zm14-5h4v4h-4zM7 7h3a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H7m5-5h5',
  check: 'm5 12 4 4L19 6',
  copy: 'M8 8h12v13H8zM4 16V4h11',
  expand: 'M4 10V4h6m4 0h6v6M4 14v6h6m4 0h6v-6',
  chat: 'M4 4h16v13H9l-5 4zM8 9h8m-8 4h5',
}

export function icon(name, size = 17) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${glyphs[name]}"/></svg>`
}

export function esc(text) {
  return String(text ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

export function external(url, contents, className = '') {
  if (!/^https:\/\/|^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\//.test(url)) return contents

  return `<a class="${className}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${contents}</a>`
}

export function format(text) {
  const clean = esc(text).replace(/\\([\\[\]()*_])/g, '$1')
  return clean.replace(/`([^`\n]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, title, url) => external(url.replaceAll('&amp;', '&'), title))
    .replace(/^&gt; (.*)$/gm, '<q>$1</q>').replace(/^- /gm, '• ')
}

export const unique = values => [...new Set(values)]
export const normalize = value => String(value).toLowerCase().replace(/[-_\s]/g, '')

export async function api(path, body) {
  let options = {}

  if (body instanceof FormData) options = { method: 'POST', body }
  else if (body) options = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }

  const response = await fetch('/api/' + path, options)
  const data = await response.json()

  if (!response.ok) {
    const message = typeof data.detail === 'string' ? data.detail : 'Check the input and try again.'
    throw new Error(message)
  }

  return data
}

export const samples = [
  {
    key: 'xtreme',
    source: 'https://proceedings.mlr.press/v119/hu20b/hu20b-supp.pdf',
    title: 'XTREME: A Massively Multilingual Multi-task Benchmark for Evaluating Cross-lingual Generalization',
    short: 'XTREME',
    author: 'Hu et al. · ICML 2020 · Supplement',
    question: 'Does XLM-R match or beat mBERT in every language and metric in Tables 13–17?',
  },
  {
    key: 'xlmr',
    source: 'https://aclanthology.org/2020.acl-main.747.pdf',
    title: 'Unsupervised Cross-lingual Representation Learning at Scale',
    short: 'XLM-R',
    author: 'Conneau et al. · ACL 2020',
    question: 'In Table 1, does XLM-R with translate-train-all strictly beat XLM-R with cross-lingual transfer in every language?',
  },
  {
    key: 'bert',
    source: 'https://aclanthology.org/N19-1423.pdf',
    title: 'BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding',
    short: 'BERT',
    author: 'Devlin et al. · NAACL 2019',
    question: 'How does masked language modeling work and how often are tokens selected?',
  },
]

export const steps = {
  'align-and-filter': 'Align and compare scores', 'inspect-reference': 'Read second paper', 'translate-condition': 'Translate condition',
  'broaden-search': 'Search related terms', 'choose-studies': 'Select relevant studies', 'read-studies': 'Read study PDFs',
  'select-excerpts': 'Select passages', 'review-evidence': 'Compare findings and check quotes', 'cite-studies': 'Link to cited pages',
  'open-paper': 'Open paper', 'inspect-paper': 'Read table labels', 'interpret-question': 'Interpret question',
  'verify-cells': 'Check paired values', 'retrieve-passages': 'Find passages', 'answer-from-passages': 'Read excerpts',
  'check-quotations': 'Validate quotes', 'browser-search': 'Search in browser', 'list-sections': 'Build outline',
}

export function traceLink(turn) {
  return turn?.trace_url ? external(turn.trace_url, icon('trace', 15) + 'Langfuse' + icon('external', 12), 'trace-link') : ''
}
