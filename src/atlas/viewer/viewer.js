const $ = selector => document.querySelector(selector)
const payload = JSON.parse($('#payload').textContent)
const { traces } = payload
const colors = { AGENT: '#115950', GENERATION: '#447aa3', TOOL: '#d27542' }
const verdicts = {
  refuted: 'опровергнуто', supported: 'подтверждено', insufficient: 'недостаточно данных',
  complete: 'все данные', partial: 'частичные данные',
}

let ru = /[а-яё]/i.test(String(traces[0].observations[0].input))
let index = 0
let step = traces[0].observations.length - 1
const local = (english, russian) => ru ? russian : english
const pad = number => String(number).padStart(2, '0')
const ms = span => Date.parse(span.endTime) - Date.parse(span.startTime)
const title = span => ({
  verify: local('Claim verification', 'Проверка утверждения'),
  read: local('Passage retrieval', 'Цитата из статьи'),
  scan: local('Filter results', 'Отбор результатов'),
  search: local('Literature search', 'Поиск статей'),
  research: local('Literature review', 'Обзор исследований'),
  chat: local('Conversation', 'Диалог'),
  clarify: local('Clarification', 'Уточнение'),
  outline: local('Paper outline', 'Структура статьи'),
})[span.output?.action] || span.name

function node(tag, value = '') {
  const item = document.createElement(tag)
  item.textContent = value
  return item
}

function format(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

function duration(item) {
  const time = ms(item)
  if (time < 1000) return (time || '<1') + local(' ms', ' мс')
  return (time / 1000).toFixed(2) + local(' s', ' с')
}

function showStep(id) {
  step = id
  const item = traces[index].observations[id]
  const data = item.output
  const stats = $('#stats')
  const labels = {
    verdict: local('Verdict', 'Вердикт'),
    pairs: local('Pairs', 'Пар'),
    passed: local('Passed', 'Выполнено'),
    failed: local('Failed', 'Исключений'),
    aligned: local('Aligned', 'Сопоставлено'),
    matched: local('Matched', 'Подходят'),
    matches: local('Quotes checked', 'Цитат подтверждено'),
  }

  $('#spans').querySelectorAll('button').forEach((el, i) => el.setAttribute('aria-pressed', i === id))
  $('#focus').replaceChildren(node('span', item.name), node('small', item.type))
  stats.replaceChildren()

  for (const [key, label] of Object.entries(labels)) {
    if (data?.[key] == null) continue

    const field = node('span', label)
    const value = node('b', key === 'verdict' && ru ? (verdicts[data[key]] || data[key]) : data[key])
    if (key === 'verdict') value.dataset.result = data[key]

    field.append(value)
    stats.append(field)
  }

  if (item.type === 'GENERATION') {
    const { input, output } = item.usageDetails
    stats.append(node('span', item.model), node('span', input + local(' in', ' на входе')), node('span', output + local(' out', ' на выходе')))
  }

  $('#in').textContent = format(item.input)
  $('#out').textContent = format(item.output)
}

function showTrace(id, active) {
  index = id
  const { observations, traceId } = traces[id]
  const root = observations[0]
  const tokens = observations.reduce((total, span) => total + (span.usageDetails?.total || 0), 0)
  const model = observations.find(s => s.model)?.model
  const spans = $('#spans')
  const meta = $('#meta')
  const total = ms(root) || 1

  $('#list').querySelectorAll('button').forEach((el, i) => el.setAttribute('aria-pressed', i === id))
  $('#stamp').textContent = pad(id + 1) + ' / ' + pad(traces.length) + '  ·  ' + title(root)
  $('#question').textContent = format(root.input)
  $('#trace').textContent = 'Trace ID  ' + traceId + '  ·  ' + root.startTime
  meta.replaceChildren(node('span', model || 'Research Atlas'), node('span', duration(root)), node('span', tokens + local(' tokens', ' токенов')))
  spans.replaceChildren()

  observations.forEach((item, i) => {
    const button = node('button')
    const range = node('span')
    const bar = node('i')
    const left = Math.max(0, 100 * (Date.parse(item.startTime) - Date.parse(root.startTime)) / total)
    button.style.setProperty('--color', colors[item.type])
    button.onclick = () => showStep(i)
    range.className = 'range'
    bar.style.left = `min(${left}%, calc(100% - 3px))`
    bar.style.width = 100 * ms(item) / total + '%'
    range.append(bar)
    button.append(node('span', item.name), range, node('small', duration(item)))
    spans.append(button)
  })

  showStep(active ?? observations.length - 1)
}

function render() {
  document.documentElement.lang = ru ? 'ru' : 'en'
  $('#language').textContent = local('RU', 'EN')
  $('#offline').textContent = local('Offline report', 'Автономный отчёт')
  $('#queries').textContent = local('Questions', 'Вопросы') + '  ·  ' + traces.length
  $('#steps').textContent = local('Trace timeline', 'Ход выполнения')
  $('#in-title').textContent = local('Input', 'Входные данные')
  $('#out-title').textContent = local('Output', 'Результат')
  $('#list').replaceChildren()

  traces.forEach((trace, i) => {
    const root = trace.observations[0]
    const button = node('button')
    button.append(node('small', pad(i + 1) + '  ·  ' + title(root)), node('span', format(root.input)))
    button.onclick = () => showTrace(i)
    $('#list').append(button)
  })

  showTrace(index, step)
}

$('#language').onclick = () => {
  ru = !ru
  render()
}

$('#save').onclick = () => {
  const link = node('a')
  link.download = 'Langfuse.json'
  link.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + '\n'], { type: 'application/json' }))
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1500)
}

render()
