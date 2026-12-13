import { esc, external, icon, samples } from './shared.js'

function entry(paper, index) {
  const size = paper.pages ? `${paper.pages} pp. · ${paper.tables} tables` : ''
  const detail = [paper.author, size].filter(Boolean).join(' · ')
  const colors = ['green', 'blue', 'orange']
  const badge = paper.short || 'PDF'

  return `
    <button class="catalog-row" data-action="pick" data-id="${esc(paper.id || paper.key)}">
      <span class="cover ${colors[index % 3]}"><b>${esc(badge)}</b><span></span></span>
      <span class="book"><b>${esc(paper.title)}</b><small>${esc(detail)}</small></span>
      ${icon('right')}
    </button>`
}

function group(heading, papers) {
  if (!papers.length) return ''

  return `<section class="collection">
    <h3>${esc(heading)}<span>${papers.length}</span></h3>
    ${papers.map(entry).join('')}
  </section>`
}

export function catalog(papers, modal = false) {
  const samplePapers = samples.map(paper => ({ ...paper, ...papers.find(p => p.source === paper.source) }))
  const otherPapers = papers.filter(p => !samples.some(s => s.source === p.source))

  return `
    <div class="library-wrap">
      ${modal ? '' : `<div class="eyebrow">${icon('books', 16)} Paper library</div><h2>Choose a paper</h2>`}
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
        ${group('Your papers', otherPapers)}
        ${group('Example papers', samplePapers)}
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
