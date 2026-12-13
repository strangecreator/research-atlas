import { esc, icon } from './shared.js'

const verdicts = {
  supported: 'Supported', refuted: 'Refuted', partial: 'Partial coverage', insufficient: 'Insufficient evidence', complete: 'Complete',
}

export function selection(selection, filter) {
  const { scan, rows, verdict, gaps } = selection
  const entries = Object.entries(scan.variables)
  const levels = { all: 'All measurements', list: 'Find matches', any: 'At least one match' }
  const matches = rows.filter(row => row.matched).length
  const names = entries.map(([name, v]) => {
    const paper = scan.reference_table ? (v.source === 'reference' ? 'B · ' : 'A · ') : ''
    return `<li><b>${esc(name)}</b>${paper}${esc(v.row)}${v.group ? ' · ' + esc(v.group) : ''}</li>`
  })

  const indexed = rows.map((row, id) => ({ ...row, id }))
  const shown = indexed.filter(r => filter === 'all' || r.matched === (filter === 'pass'))
  const body = shown.sort((a, b) => scan.quantifier === 'all' ? +a.matched - +b.matched : +b.matched - +a.matched)

  function cell(row, name) {
    const position = row.values[name]
    return `<td class="num"><button data-action="locate" data-id="${row.id}" data-key="${esc(name)}"
      title="Open Table ${esc(position.table)} on page ${position.page}">${esc(position.value)}</button></td>`
  }

  const table = `
    <div class="evidence-top">
      <h3>${matches} of ${rows.length} match</h3>
      <select aria-label="Filter evidence" id="filter">
        <option value="all" ${filter === 'all' ? 'selected' : ''}>All rows</option>
        <option value="pass" ${filter === 'pass' ? 'selected' : ''}>Matches</option>
        <option value="fail" ${filter === 'fail' ? 'selected' : ''}>Other rows</option>
      </select>
      <button class="icon" data-action="download" title="Export measurements" aria-label="Export CSV">${icon('download')}</button>
    </div>
    <div class="matrix">
      <table class="selection">
        <thead><tr><th>Table</th><th>Column</th><th>Metric</th>${entries.map(([key]) => `<th class="num">${esc(key)}</th>`).join('')}<th>Match</th></tr></thead>
        <tbody>
          ${body.map(row => `<tr><td>${esc(row.table)}</td><td>${esc(row.name)}</td><td>${esc(row.metric)}</td>
            ${entries.map(([name]) => cell(row, name)).join('')}<td>${row.matched ? icon('check', 15) : '–'}</td></tr>`).join('')}
        </tbody>
      </table>
    </div>`

  return `
    <section class="summary scan">
      <div class="summary-top"><b>${levels[scan.quantifier]}</b><span class="${verdict}">${verdicts[verdict]}</span></div>
      <code>${esc(scan.condition)}</code>
      <ul class="variables">${names.join('')}</ul>
      ${gaps.length ? `<ul class="gaps">${gaps.map(gap => `<li>${esc(gap)}</li>`).join('')}</ul>` : ''}
    </section>
    ${rows.length ? table + '<p class="hint">Select a score to open its source page.</p>' : ''}`
}

export function selectionRows({ scan, rows }) {
  const fields = ['row', 'setting', 'paper', 'table', 'page', 'value']
  const names = Object.keys(scan.variables)
  const headings = names.flatMap(k => fields.map(f => k + '_' + f))
  const header = ['column', 'metric', 'condition', 'match', ...headings]

  return [header, ...rows.map(row => {
    const values = names.flatMap(name => {
      const series = scan.variables[name]
      const entry = row.values[name]
      return [series.row, series.group, entry.paper_id, entry.table, entry.page, entry.value]
    })

    return [row.name, row.metric, scan.condition, row.matched, ...values]
  })]
}
