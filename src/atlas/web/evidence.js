import { selection, selectionRows } from './selection.js'
import { esc, icon, unique, traceLink } from './shared.js'

const language = new Intl.DisplayNames('en', { type: 'language', fallback: 'none' })
const verdicts = { supported: 'Supported', refuted: 'Refuted', insufficient: 'Insufficient evidence' }
const operators = { '>=': '≥', '<=': '≤', '==': '=', '>': '>', '<': '<' }

function label(cell) {
  const code = cell.name

  if (/^[a-z]{2,3}$/.test(code)) {
    const name = language.of(code)
    if (name) return `${esc(name)} <small>${code}</small>`
  }

  return esc(code)
}

function byPriority(claim) {
  const direction = ['<', '<='].includes(claim.op) ? -1 : 1
  const factor = claim.quantifier === 'any' ? -1 : 1
  const score = cell => claim.op === '==' ? -Math.abs(+cell.delta - +claim.margin) : +cell.delta * direction

  return (a, b) => factor * (Number(a.passed) - Number(b.passed) || score(a) - score(b))
}

export function evidenceRows(result, filter) {
  const { cells, claim } = result
  const sorted = cells.map((cell, index) => ({ ...cell, index }))

  if (filter === 'paper') return sorted

  const rows = sorted.filter(c => filter === 'all' || c.passed === (filter === 'pass'))
  return rows.sort(byPriority(claim))
}

function metrics(result) {
  const { claim, cells, verdict, mean_delta: mean } = result
  const passed = cells.filter(cell => cell.passed).length
  const fraction = cells.length ? 100 * passed / cells.length : 0
  const scope = { all: 'Every pair', any: 'At least one pair', mean: 'Mean difference' }[claim.quantifier]
  const operator = operators[claim.op]
  const settings = [claim.left_group, claim.right_group].some(Boolean)
  const left = claim.left + (settings ? ` (${claim.left_group})` : '')
  const right = claim.right + (settings ? ` (${claim.right_group})` : '')
  const counts = `
    <div class="tally"><span>${cells.length} comparisons</span>
      <span class="pass"><i></i>${passed} passed</span>
      <span class="fail"><i></i>${cells.length - passed} failed</span>
    </div>
    <div class="rule"><span style="width:${fraction}%"></span></div>`

  return `
    <section class="summary">
      <div class="summary-top">
        <span class="verdict ${verdict}">${icon({ supported: 'check', refuted: 'close', insufficient: 'minus' }[verdict], 18)} ${verdicts[verdict]}</span>
        ${mean === null ? '' : `<span>Mean Δ = ${(+mean).toFixed(3)}</span>`}
      </div>
      <div class="condition">${scope} · ${esc(left)} − ${esc(right)} ${esc(operator)} ${esc(claim.margin)}</div>
      ${cells.length ? counts : ''}
      ${result.gaps.length ? `<ul class="gaps">${result.gaps.map(gap => `<li>${esc(gap)}</li>`).join('')}</ul>` : ''}
    </section>`
}

function verification(result, filter) {
  const { claim, cells } = result
  const failed = cells.filter(c => !c.passed).length
  const selected = evidenceRows(result, filter)
  const tables = unique(cells.map(c => c.table))
  const dimensions = ['all', 'fail', 'pass', 'paper']
  const choices = ['All pairs', `Failed (${failed})`, `Passed (${cells.length - failed})`, 'Paper order']
  const options = dimensions.map((key, index) => `<option value="${key}" ${filter === key ? 'selected' : ''}>${choices[index]}</option>`)
  const same = claim.left === claim.right

  const table = `
    <div class="evidence-top">
      <h3>${tables.length > 1 ? 'Tables' : 'Table'} ${esc(tables.join(', '))}</h3>
      <select aria-label="Filter evidence" id="filter">${options.join('')}</select>
      <button class="icon" data-action="download" title="Export comparisons as CSV" aria-label="Export CSV">${icon('download')}</button>
    </div>
    <div class="matrix">
      <table class="comparisons">
        <thead><tr>
          <th>Table</th><th>Column</th><th>Metric</th>
          <th class="num">${esc(same ? claim.left_group : claim.left)}</th>
          <th class="num">${esc(same ? claim.right_group : claim.right)}</th>
          <th class="num">Δ</th><th aria-label="Status"></th>
        </tr></thead>
        <tbody>
          ${selected.map(c => `<tr class="${c.passed ? 'pass' : 'fail'}" data-action="cell" data-id="${c.index}">
            <td><button class="jump" title="View in Table ${esc(c.table)}">${esc(c.table)}${icon('right', 11)}</button></td>
            <td>${label(c)}</td><td>${esc(c.metric)}</td>
            <td class="num">${esc(c.left)}</td><td class="num">${esc(c.right)}</td>
            <td class="num delta">${+c.delta > 0 ? '+' : ''}${esc(c.delta)}</td>
            <td>${icon(c.passed ? 'check' : 'close', 14)}</td>
          </tr>`).join('')}
        </tbody>
      </table>
    </div>`

  return `${metrics(result)}${cells.length ? table : ''}${cells.length && !selected.length ? '<p class="hint">No pairs in this filter.</p>' : ''}`
}

export function evidence(turn, filter) {
  if (!turn) {
    return `<section class="empty">
      ${icon('evidence', 30)}
      <h2>Check a claim</h2>
      <p>Ask a question in the chat or compare two rows from a table. The evidence will appear here.</p>
      <button class="bordered" data-action="tab" data-id="tables">${icon('tables')}Browse tables</button>
    </section>`
  }

  const title = turn.selection ? 'Condition' : turn.result ? 'Claim check' : 'Cited passages'
  const chart = turn.selection ? selection(turn.selection, filter) : turn.result ? verification(turn.result, filter) : null
  const quotes = turn.quotes?.map(quote => `<button class="quotation" data-action="page" data-id="${quote.page}">
    <span>“${esc(quote.text)}”</span><small>PDF page ${quote.page} ${icon('arrow', 15)}</small>
  </button>`).join('')

  return `<div class="proof">
    <div class="proof-title">
      <span class="eyebrow">${title}</span>
      ${traceLink(turn)}
    </div>
    <p class="claim">${esc(turn.message)}</p>
    ${chart || quotes || '<p class="hint">No matching quotations in the retrieved text.</p>'}
  </div>`
}

function pairedRows(result) {
  const columns = ['table', 'page', 'name', 'metric', 'left', 'right', 'delta', 'passed']
  const { claim } = result
  const header = ['left_row', 'left_setting', 'right_row', 'right_setting', 'operator', 'margin', 'quantifier', ...columns]
  const prefix = [claim.left, claim.left_group, claim.right, claim.right_group, claim.op, claim.margin, claim.quantifier]
  const rows = result.cells.map(cell => [...prefix, ...columns.map(column => cell[column])])

  return [header, ...rows]
}

export function download(turn) {
  const csv = turn.selection ? selectionRows(turn.selection) : pairedRows(turn.result)

  function field(value) {
    const text = String(value).replaceAll('"', '""')
    const formula = /^\s*[=+@-]/.test(text) && !Number.isFinite(Number(text))
    return '"' + (formula ? "'" : '') + text + '"'
  }

  const text = csv.map(row => row.map(field).join(',')).join('\r\n')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\uFEFF', text], { type: 'text/csv;charset=utf-8' }))
  link.download = 'research-atlas-comparisons.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 5000)
}
