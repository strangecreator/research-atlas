import { download } from './evidence.js'
import { catalog, hits } from './catalog.js'
import { reader, compareForm } from './reader.js'
import { answer, progress, welcome, userMessage } from './chat.js'
import { $, $$, api, esc, icon } from './shared.js'

const params = new URLSearchParams(location.search)
const panel = params.has('panel')
const requested = params.get('session') || localStorage.getItem('atlasSession') || ''
const initial = /^[a-zA-Z0-9_.:-]{1,140}$/.test(requested) ? requested : crypto.randomUUID()
const body = document.body

const state = {
  preview: null, reference: null, session: initial, revision: '', paper: null, papers: [], turns: [], turn: null, tab: 'outline', filter: 'all',
  tableIndex: 0, page: 1, zoom: 100, cell: null, highlight: false, pending: '', busy: false, running: false,
}

body.classList.toggle('panel', panel)
if (!panel) localStorage.setItem('atlasSession', state.session)
for (const el of $$('i[data-icon]')) el.outerHTML = icon(el.dataset.icon)

let toastTimer

function notify(message) {
  const toast = $('#toast')
  clearTimeout(toastTimer)
  toast.textContent = message
  toast.hidden = false
  toastTimer = setTimeout(() => { toast.hidden = true }, 6500)
}

function setBusy(busy, label = '') {
  state.busy = busy
  body.classList.toggle('working', busy)
  $('#composer button[type=submit]').disabled = busy || !$('#question').value.trim()
  const modal = $('#library')
  const old = $('.operation')

  if (old) old.remove()
  if (!label || !busy) return

  const target = modal.open ? $('#catalog') : body
  const node = document.createElement('div')
  node.className = 'operation'
  node.innerHTML = `<span class="spinner"></span>${esc(label)}`
  target.append(node)
}

function switchTo(view) {
  body.classList.toggle('show-paper', view === 'paper')
}

function showTab(tab) {
  if (tab !== 'paper') state.preview = null
  state.tab = tab
  reader(state)
  switchTo('paper')
}

function renderChat() {
  if (panel) return

  const turns = state.turns.map(answer).join('')
  const pending = state.pending ? userMessage(state.pending) : ''
  $('#thread').innerHTML = turns || pending ? turns + pending : welcome(state.paper)

  if (!pending && state.turns.at(-1)?.search) {
    $('#thread article:last-child')?.scrollIntoView({ block: 'start' })
    return
  }

  $('#conversation').scrollTop = $('#conversation').scrollHeight
}

async function loadPaper(id) {
  if (state.paper?.id === id || (!id && !state.paper)) return

  state.paper = id ? await api('papers/' + id) : null
  Object.assign(state, { tab: 'outline', tableIndex: 0, page: 1, cell: null, highlight: false, zoom: 100, filter: 'all', turn: null })
  document.title = state.paper ? state.paper.title + ' · Research Atlas' : 'Research Atlas'
}

function selectTurn(turn) {
  state.preview = null
  state.turn = turn
  state.filter = 'all'
  state.tab = turn && (turn.result || turn.selection || turn.quotes) ? 'evidence' : 'outline'
  const first = turn?.result?.cells[0]
  state.cell = null
  state.highlight = false
  state.tableIndex = first ? state.paper.tables.findIndex(t => t.id === first.table_id) : 0
}

async function refresh(force = false) {
  const session = state.session
  const revision = state.revision
  const response = await api(`sessions/${session}?since=${encodeURIComponent(force ? '' : revision)}`)

  if (session !== state.session || revision !== state.revision) return

  state.running = Boolean(response.running)
  $('#progress').innerHTML = progress(response.running || (state.pending ? [] : null))

  if (response.turns) {
    await loadPaper(response.selected)
    if (response.reference !== state.reference?.id) {
      state.reference = response.reference ? await api('papers/' + response.reference) : null
    }

    const previous = state.turns.at(-1)
    state.revision = response.revision
    state.turns = response.turns

    const relevant = state.turns.filter(t => t.paper_id === state.paper?.id && t.reference_id === response.reference && (t.result || t.selection || t.quotes))
    const last = state.turns.at(-1)

    selectTurn(relevant.at(-1))
    if (last?.action === 'outline' && last.paper_id === state.paper?.id) state.tab = 'outline'

    if (last?.search && previous?.id !== last.id && panel && !$('#library').open) {
      openLibrary()
      showResults($('#catalog .library-wrap'), last.search)
    }

    renderChat()
    reader(state)
  }
}

async function poll() {
  try {
    if (!document.hidden && ((panel && !state.busy) || state.pending || state.running)) {
      if (state.pending) {
        const response = await api(`sessions/${state.session}?since=${encodeURIComponent(state.revision)}`)
        if (state.pending && response.running) $('#progress').innerHTML = progress(response.running)
      } else {
        await refresh()
      }
    }
  } catch {
    $('#progress').innerHTML = 'Waiting for the local server…'
  } finally {
    setTimeout(poll, state.pending || state.running ? 550 : 1250)
  }
}

async function ask(message) {
  if (!message || state.busy || state.running) return

  switchTo('chat')
  setBusy(true)
  state.pending = message
  $('#question').value = ''
  $('#question').style.height = ''
  $('#progress').innerHTML = progress([])
  renderChat()

  try {
    await api('chat', { message, session_id: state.session })
    state.pending = ''
    state.papers = await api('papers')
    await refresh(true)
  } catch (error) {
    state.pending = ''
    $('#question').value = message
    renderChat()
    throw error
  } finally {
    $('#progress').innerHTML = ''
    setBusy(false)
    $('#question').focus()
  }
}

function openLibrary(second = false) {
  $('#library').dataset.target = second ? 'reference' : 'primary'
  $('#library-title').textContent = second ? 'Choose a second paper' : 'Paper library'
  $('#catalog').innerHTML = catalog(state.papers, true)
  $('#library').showModal()
  $('#library input').focus()
}

async function choose(id, reference = null) {
  await api('sessions/' + state.session, { paper_id: id, reference_id: reference })
  $('#library').close()
  await refresh(true)
  switchTo('paper')
}

async function add(source, file = false) {
  if (state.busy || state.running) return

  setBusy(true, 'Reading the PDF and indexing tables…')
  try {
    let paper = state.papers.find(p => p.id === source || p.source === source)

    if (!paper) {
      paper = file ? await api('upload', source) : await api('papers', { source })
      state.papers = await api('papers')
    }

    const secondary = $('#library').open && $('#library').dataset.target === 'reference'
    if (secondary) await choose(state.paper.id, paper.id)
    else await choose(paper.id)
  } finally {
    setBusy(false)
  }
}

function showResults(wrapper, results) {
  wrapper.querySelector('.collections').hidden = true
  wrapper.querySelector('.found').innerHTML = hits(results)
}

async function find(form) {
  const query = form.elements.query.value.trim()
  if (!query || state.busy) return

  if (/^(?:https?:|arxiv:|\d{4}\.\d{4,5}|xtreme$|bert$|xlmr$)/i.test(query)) return add(query)

  setBusy(true, 'Searching publisher pages…')
  try {
    const results = await api('search', { query, engine: form.elements.engine.value })
    showResults(form.closest('.library-wrap'), results)
  } finally {
    setBusy(false)
  }
}

function table(index, cell = null) {
  const item = state.paper.tables[index]
  Object.assign(state, { tableIndex: index, cell, page: item.page, highlight: true })
  showTab('tables')
}

function page(number, highlight = false) {
  if (state.preview && !highlight) {
    state.preview.cell = null
    state.preview.highlight = false
  }

  const target = Math.min((state.preview?.paper || state.paper).pages, Math.max(1, Math.round(number)))
  Object.assign(state, { page: target, highlight })
  showTab('paper')
}

function comparison() {
  const item = state.paper.tables[state.tableIndex]
  $('#library-title').textContent = 'Compare rows'
  $('#catalog').innerHTML = compareForm(item)
  $('#compare select[name=right]').selectedIndex = 1
  $('#library').showModal()
}

async function compare(form) {
  const item = state.paper.tables[state.tableIndex]
  const left = item.rows[form.elements.left.value]
  const right = item.rows[form.elements.right.value]

  if (left === right) throw new Error('Choose two different rows.')

  const claim = {
    left: left.name, right: right.name, left_group: left.group, right_group: right.group,
    op: form.elements.op.value, quantifier: form.elements.quantifier.value, tables: [item.number],
  }
  const result = await api('papers/' + state.paper.id + '/verify', claim)
  $('#library').close()
  selectTurn({ message: 'Local comparison · Table ' + item.number, result })
  showTab('evidence')
}

async function click(button) {
  const { action, id, question } = button.dataset
  const turn = state.turns.find(t => t.id === button.closest('article')?.dataset.turn)

  if (action === 'chat' || action === 'paper') return switchTo(action)
  if (action === 'close') return $('#library').close()
  if (action === 'unpin') return choose(state.paper.id)
  if (action === 'library' || action === 'pin') {
    state.papers = await api('papers')
    return openLibrary(action === 'pin')
  }
  if (action === 'tab') return showTab(id)
  if (action === 'upload') return $('#upload').click()
  if (action === 'pick') return add(id)
  if (action === 'import') return add(button.dataset.source)
  if (action === 'prompt') return ask(question)
  if (action === 'compare') return comparison()
  if (action === 'download') return download(state.turn)
  if (action === 'table') return table(+id)
  if (action === 'page') return page(+id)
  if (action === 'origin') return page(state.paper.tables[state.tableIndex].page, true)
  if (action === 'prev') return page(state.page - 1)
  if (action === 'next') return page(state.page + 1)

  if (action === 'new') {
    if (state.busy || state.running) return

    state.session = crypto.randomUUID()
    localStorage.setItem('atlasSession', state.session)
    history.replaceState(null, '', '/')
    $('#question').value = ''
    setBusy(false)
    switchTo('chat')
    await refresh(true)
    return
  }

  if (action === 'reset-search') {
    const wrapper = button.closest('.library-wrap')
    wrapper.querySelector('.found').innerHTML = ''
    wrapper.querySelector('.collections').hidden = false
    return
  }

  if (action === 'example') {
    if (state.busy || state.running) return
    await add(id)
    return ask(question)
  }

  if (action === 'study') {
    if (state.busy || state.running) return
    const source = turn.studies[+id]
    const scroll = $('#conversation').scrollTop
    if (source.paper_id !== state.paper?.id) await choose(source.paper_id)
    $('#conversation').scrollTop = scroll
    return page(source.page)
  }

  if (action === 'review') {
    if (state.busy || state.running) return
    if (turn.paper_id !== state.paper?.id || turn.reference_id !== (state.reference?.id ?? null)) {
      await choose(turn.paper_id, turn.reference_id)
    }
    selectTurn(turn)
    return showTab(button.dataset.tab)
  }

  if (action === 'copy') {
    await navigator.clipboard.writeText(turn.answer)
    return notify('Answer copied')
  }

  if (action === 'locate') {
    const score = state.turn.selection.rows[+id].values[button.dataset.key]
    const paper = score.paper_id === state.paper.id ? state.paper : state.reference
    const index = paper.tables.findIndex(t => t.id === score.table_id)

    state.preview = {
      paper, tableIndex: index, highlight: true,
      cell: { left_index: score.row_index, column_index: score.column_index },
    }

    return page(score.page, true)
  }

  if (action === 'cell') {
    const cell = state.turn.result.cells[+id]
    return table(state.paper.tables.findIndex(t => t.id === cell.table_id), cell)
  }

  if (['zoom-in', 'zoom-out', 'fit'].includes(action)) {
    const shift = action === 'zoom-in' ? 25 : -25
    state.zoom = action === 'fit' ? 100 : Math.min(250, Math.max(100, state.zoom + shift))
    return showTab('paper')
  }
}

function onError(error) {
  const message = error.message || 'Check the local Atlas server.'
  const modal = $('#library')
  if (!modal.open) return notify(message)

  $('.modal-error')?.remove()
  const node = document.createElement('div')
  node.className = 'modal-error'
  node.textContent = message
  $('#catalog').prepend(node)
}

document.addEventListener('click', event => {
  const button = event.target.closest('[data-action]')
  if (button) click(button).catch(onError)
})

document.addEventListener('submit', event => {
  event.preventDefault()
  const form = event.target
  if (form.id === 'composer') ask($('#question').value.trim()).catch(onError)
  if (form.id === 'compare') compare(form).catch(onError)
  if (form.matches('.find')) find(form).catch(onError)
})

document.addEventListener('change', event => {
  const { id, value, files } = event.target

  if (id === 'filter') {
    state.filter = value
    reader(state)
  }

  if (id === 'table-index') table(+value)
  if (id === 'page') page(+value)

  if (id === 'upload' && files.length) {
    const data = new FormData()
    data.append('file', files[0])
    event.target.value = ''
    add(data, true).catch(onError)
  }
})

$('#question').addEventListener('input', event => {
  const el = event.target
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight + 2, 160) + 'px'
  $('#composer button[type=submit]').disabled = state.busy || !el.value.trim()
})

$('#question').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    $('#composer').requestSubmit()
  }
})

async function init() {
  const [status, papers] = await Promise.all([api('status'), api('papers')])
  state.papers = papers
  const name = status.model === 'deepseek-v4-pro' ? 'DeepSeek V4 Pro' : status.model
  $('#environment').innerHTML = `<span class="dot"></span>${esc(status.configured ? name : 'Local reader')}`
  $('#model').textContent = status.configured ? 'Enter to send · Shift + Enter for a new line' : 'Set a provider key for chat. The reader and local comparisons are ready.'
  await refresh(true)
  poll()
}

init().catch(onError)
