import { catalog } from './catalog.js'
import { evidence } from './evidence.js'
import { $, esc, icon, unique, external } from './shared.js'

const views = { evidence: 'Evidence', outline: 'Outline', tables: 'Tables', paper: 'Source' }

function header(paper, reference, preview) {
  const origin = paper.source ? new URL(paper.source).hostname : 'Local PDF'
  const pages = paper.pages === 1 ? 'page' : 'pages'
  const count = unique(paper.tables.map(t => t.number)).length
  const link = paper.source || location.origin + '/api/papers/' + paper.id + '/pdf'

  const second = reference && !preview ? `<div class="reference">
    <strong>B</strong><span title="${esc(reference.title)}">${esc(reference.title)}</span>
    <button class="icon" data-action="unpin" title="Remove second paper">${icon('close', 15)}</button>
  </div>` : ''
  const add = !preview && !reference ? `<button class="muted" data-action="pin">${icon('plus', 14)}Add paper</button>` : ''

  return `
    <div class="doc-meta">
      ${icon('paper', 16)}
      <span>${esc(origin)} · ${paper.pages} ${pages} · ${count} tables</span>
      <span class="spacer"></span>
      ${add}${external(link, 'PDF ' + icon('external', 13), 'pdf-link')}
      <button class="icon" title="Choose paper" aria-label="Choose paper" data-action="library">${icon('books', 18)}</button>
    </div>
    <h2 title="${esc(paper.title)}">${second ? "A · " : ""}${esc(paper.title)}</h2>${second}`
}

function tabs(current) {
  return Object.entries(views).map(([id, name]) => `<button data-action="tab" data-id="${id}" aria-pressed="${current === id}">
    ${icon(id, 16)} ${name}</button>`).join('')
}

function outline(paper) {
  const sections = paper.sections.length ? paper.sections : Array.from({ length: paper.pages }, (_, i) => ({ page: i + 1, title: 'Page ' + (i + 1) }))
  const rows = sections.map(row => `<button data-action="page" data-id="${row.page}" class="section-row ${row.level > 1 ? 'sub' : ''}">
    <span>${esc(row.title)}</span><i></i><small>${row.page}</small></button>`)
  const tables = tableOptions(paper).map((text, index) => `<button class="section-row" data-action="table" data-id="${index}">
    <span>${esc(text)}</span><i></i><small>${paper.tables[index].page}</small>
  </button>`)

  return `<div class="contents"><h3>${paper.sections.length ? 'Contents' : 'PDF pages'}<small>Page</small></h3>
    ${rows.join('')}
    ${tables.length ? '<h3>Tables</h3>' + tables.join('') : ''}
  </div>`
}

function tableOptions(paper) {
  const repeats = new Map()
  return paper.tables.map(table => {
    const count = (repeats.get(table.number) || 0) + 1
    repeats.set(table.number, count)
    const suffix = count > 1 ? ' · Part ' + count : ''
    return `${table.number}${suffix} · ${table.caption}`
  })
}

function tableHead(columns, active) {
  const groups = []
  for (const column of columns) {
    const last = groups.at(-1)
    if (last?.name === column.name) last.size++
    else groups.push({ name: column.name, size: 1 })
  }

  const stacked = groups.length < columns.length
  const titles = groups.map(group => `<th scope="colgroup" colspan="${group.size}">${esc(group.name)}</th>`)
  const labels = columns.map((col, i) => {
    const metric = col.metric === 'score' ? '' : esc(col.metric)
    const label = stacked ? metric : esc(col.name) + (metric ? `<small>${metric}</small>` : '')
    return `<th scope="col" class="${i === active ? 'aligned' : ''}">${label}</th>`
  })

  const row = `<th class="row-title" scope="col" rowspan="${stacked ? 2 : 1}">Row</th>`
  const top = stacked ? `<tr>${row}${titles.join('')}</tr>` : ''
  return `<thead>${top}<tr>${stacked ? '' : row}${labels.join('')}</tr></thead>`
}

function tableView({ paper, tableIndex, cell }) {
  const table = paper.tables[tableIndex]

  if (!table) {
    return `<section class="empty"><h2>Read the original pages</h2>
      <p>The extractor found no rectangular results with numbered captions. Open the PDF or ask about the text.</p>
      <button data-action="page" data-id="1" class="bordered">Open source</button></section>`
  }

  const labels = tableOptions(paper)
  const options = labels.map((text, index) => `<option value="${index}" ${index === tableIndex ? 'selected' : ''}>${esc(text)}</option>`)
  const source = `<button class="bordered" data-action="origin">${icon('paper', 14)}Page ${table.page}${icon('arrow', 14)}</button>`
  const settings = table.rows.some(row => row.name.includes(' · '))
  const spreadNote = table.rows.some(row => row.spreads?.length) ? ' · Comparisons use central estimates' : ''
  const markup = table.rows.map((row, i) => {
    const side = i === cell?.left_index ? 'left' : i === cell?.right_index ? 'right' : ''
    const values = row.values.map((v, j) => {
      const match = j === cell?.column_index
      const color = side && match ? 'mark ' + side : match ? 'aligned' : ''
      const spread = row.spreads?.[j]
      return `<td class="num ${color}">${esc(v ?? '—')}${spread ? ' ± ' + esc(spread) : ''}</td>`
    })

    const [label, ...details] = row.name.split(' · ')
    if (row.group) details.push(row.group)
    const note = details.length ? `<small>${esc(details.join(' · '))}</small>` : ''
    return `<tr class="${side}"><th scope="row" title="${esc(row.name)}">${esc(label)}${note}</th>${values.join('')}</tr>`
  })

  const comparison = cell ? `<div class="difference">
    <span>${esc(cell.name)} · ${esc(cell.metric)}</span>
    <b>${esc(cell.left)}</b> − <b>${esc(cell.right)}</b> = <strong>${+cell.delta > 0 ? '+' : ''}${esc(cell.delta)}</strong>
  </div>` : ''

  return `<div class="sheet">
    <div class="page-controls">
      <select id="table-index" aria-label="Result table">${options.join('')}</select>
      ${source}
    </div>
    <h3>Table ${esc(table.number)}</h3>
    <p class="caption">${esc(table.caption)}</p>
    ${comparison}
    <div class="matrix sheet-body">
      <table class="cells${settings ? ' settings' : ''}">
        ${tableHead(table.columns, cell?.column_index)}<tbody>${markup.join('')}</tbody>
      </table>
    </div>
    <footer><span>${table.rows.length} rows · ${table.columns.length} ${table.columns.length === 1 ? 'column' : 'columns'}${spreadNote}</span>
      <button class="bordered" data-action="compare">${icon('evidence', 15)}Compare rows</button>
    </footer>
  </div>`
}

export function compareForm(table) {
  const options = table.rows.map((row, i) => `<option value="${i}">${esc(row.name)} ${esc(row.group)}</option>`).join('')

  return `<form id="compare">
    <label>First row<select name="left">${options}</select></label>
    <label>Test the difference<select name="op">
      <option value=">">Strictly higher</option><option value=">=">At least as high</option>
      <option value="<">Strictly lower</option><option value="<=">At most as high</option><option value="==">Equal</option>
    </select></label>
    <label>Second row<select name="right">${options}</select></label>
    <label>Scope<select name="quantifier">
      <option value="all">Every individual column</option><option value="any">At least one column</option><option value="mean">Unweighted mean</option>
    </select></label>
    <small>Checks all parts of Table ${esc(table.number)}, excluding aggregate columns.</small>
    <button class="primary">Check locally ${icon('arrow')}</button>
  </form>`
}

function sourceView({ paper, page, tableIndex, cell, zoom, highlight }) {
  const table = highlight ? paper.tables[tableIndex] : null
  let markers = ''

  if (table?.box && table.page === page) {
    const [left, top, right, bottom] = table.box
    const width = (right - left) * 100
    const style = `left:${100 * left}%;width:${width}%`
    markers = `<div class="table-box" style="${style};top:${100 * top}%;height:${(bottom - top) * 100}%"></div>`

    for (const index of [cell?.left_index, cell?.right_index]) {
      const y = table.rows[index]?.top
      if (!y) continue

      const height = Math.min(0.016, Math.max(0.009, (table.rows[index + 1]?.top || bottom) - y))
      markers += `<div class="row-box" style="${style};top:${100 * y - 0.1}%;height:${100 * height}%"></div>`
    }
    for (const index of [cell?.left_index, cell?.right_index]) {
      const box = table.rows[index]?.boxes?.[cell?.column_index]
      if (!box) continue

      const [x0, y0, x1, y1] = box
      const position = `left:${100 * x0}%;top:${100 * y0}%;width:${100 * (x1 - x0)}%;height:${100 * (y1 - y0)}%`
      markers += `<div class="cell-box" style="${position}"></div>`
    }
  }

  return `<div id="viewer">
    <div class="page-controls">
      <button class="icon" data-action="prev" aria-label="Previous page" ${page <= 1 ? 'disabled' : ''}>${icon('left')}</button>
      <input type="number" id="page" aria-label="Page number" min="1" max="${paper.pages}" value="${page}"> / ${paper.pages}
      <button class="icon" data-action="next" aria-label="Next page" ${page >= paper.pages ? 'disabled' : ''}>${icon('right')}</button>
      <span class="spacer"></span>
      <button class="icon" data-action="zoom-out" aria-label="Zoom out" ${zoom <= 100 ? 'disabled' : ''}>${icon('minus')}</button>
      <button class="muted" data-action="fit" title="Fit to width">${zoom}%</button>
      <button class="icon" data-action="zoom-in" aria-label="Zoom in" ${zoom >= 250 ? 'disabled' : ''}>${icon('plus')}</button>
    </div>
    <div class="page-scroll"><div class="page-image" style="width:${zoom}%">
      <img src="/api/papers/${paper.id}/page/${page}" alt="Page ${page} of ${esc(paper.title)}">
      ${markers}
    </div></div>
  </div>`
}

export function reader(state) {
  const { paper, papers, tab, turn, filter } = state
  const preview = tab === 'paper' ? state.preview : null
  const panes = { outline: () => outline(paper), tables: () => tableView(state), paper: () => sourceView({ ...state, ...preview }), evidence: () => evidence(turn, filter) }

  $('#document').innerHTML = paper ? header(preview?.paper || paper, state.reference, preview) : ''
  $('#tabs').innerHTML = paper ? tabs(tab) : ''
  $('#view').innerHTML = paper ? panes[tab]() : catalog(papers)
  $('#view').scrollTop = 0

  const focused = $('.cells .mark')
  if (focused) {
    const matrix = $('.sheet-body')
    const offset = $('.cells .row-title').offsetWidth
    matrix.scrollLeft = focused.offsetLeft - offset - (matrix.clientWidth - offset - focused.offsetWidth) / 2
  }

  const image = $('.page-image img')
  if (image && $('.table-box')) {
    const align = () => ($('.cell-box') || $('.table-box'))?.scrollIntoView({ block: 'center', inline: 'center' })
    if (image.complete) align()
    else image.addEventListener('load', align)
  }
}
