import { esc, external, icon, samples } from './shared.js'

function entry(paper, index) {
  const tables = paper.tables === 1 ? '1 table' : `${paper.tables} tables`
  const size = paper.pages ? `${paper.pages} pp. · ${tables}` : ''
  const publishers = { 'arxiv.org': 'arXiv', 'aclanthology.org': 'ACL Anthology', 'proceedings.mlr.press': 'PMLR' }
  const domain = paper.source ? new URL(paper.source).hostname : 'Uploaded PDF'
  const host = publishers[domain] || domain
  const detail = [paper.author, host, size].filter(Boolean).join(' · ')
  const colors = ['green', 'blue', 'orange']
  const badge = paper.short || 'PDF'

  return `
    <button class="catalog-row" data-action="pick" data-id="${esc(paper.id || paper.key)}">
      <span class="cover ${colors[index % 3]}"><b>${esc(badge)}</b><span></span></span>
      <span class="book"><b>${esc(paper.title)}</b><small>${esc(detail)}</small></span>
      ${icon('right')}
    </button>`
}

function group(heading, description, papers) {
  if (!papers.length) return ''

  return `<section class="collection">
    <h3>${esc(heading)}<span>${papers.length}</span></h3>
    <p class="library-note">${esc(description)}</p>
    ${papers.map(entry).join('')}
  </section>`
}

export function catalog(papers, modal = false) {
  const saved = papers.map(paper => ({ ...samples.find(s => s.source === paper.source), ...paper }))
  const suggestions = samples.filter(sample => !papers.some(p => p.source === sample.source))

  return `
    <div class="library-wrap">
      ${modal ? '' : `<div class="eyebrow">${icon('books', 16)} Paper library</div><h2>Find or open a paper</h2>`}
      <form class="find">
        <label class="find-input">
          ${icon('search', 19)}
          <input name="query" aria-label="Search or paste a link" placeholder="Search, paste a PDF link or arXiv ID" required maxlength="1200">
        </label>
        <div>
          <select name="engine" aria-label="Search engine">
            <option value="arxiv">arXiv</option>
            <option value="bing">Bing</option>
            <option value="duckduckgo">DuckDuckGo</option>
          </select>
          <button type="submit" class="primary">Open ${icon('arrow', 15)}</button>
        </div>
      </form>
      <button class="upload" data-action="upload">${icon('upload')} Upload a PDF <span>up to 30 MiB</span></button>
      <div class="found" aria-live="polite"></div>
      <div class="collections">
        ${group('Saved on this device', 'PDFs you or Atlas opened. Select one to ask about it.', saved)}
        ${group('Try a sample', 'Opening a sample saves the PDF on this device.', suggestions)}
      </div>
    </div>`
}

export function hits(search, compact = false) {
  const heading = compact ? '' : `
    <div class="results-heading">
      <h3>Search results</h3>
      <button class="muted" data-action="reset-search">Clear ${icon('close', 14)}</button>
    </div>`

  const rows = search.hits.map((hit, index) => `
    <button class="hit" data-action="import" data-source="${esc(hit.url)}">
      <span class="rank">${index + 1}</span>
      <span class="book"><b>${esc(hit.title)}</b><small>${esc(hit.detail)}</small></span>
      ${icon('arrow', 16)}
    </button>`).join('')

  return `${heading}${search.notice ? `<p>${esc(search.notice)}</p>` : ''}${rows}
    <div class="original">${external(search.link, 'Open search in browser ' + icon('external', 13))}</div>`
}
