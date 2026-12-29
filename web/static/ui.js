export const $ = selector => document.querySelector(selector)
export const main = $('#content')
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c])
export const num = (n, digits = 2) => n == null ? '—' : n.toLocaleString('pt-BR', { maximumFractionDigits: digits })
export const date = value => value ? new Date(value).toLocaleString('pt-BR', {dateStyle: 'short', timeStyle: 'short'}) : '—'
export const duration = value => value == null ? '—' : value >= 1000 ? num(value / 1000) + ' s' : num(value) + ' ms'
export const human = value => esc(String(value ?? '').replaceAll('_', ' '))
export const empty = message => `<p class="empty">${esc(message)}</p>`
export const loading = text => `<p class="loading" role="status">${esc(text)}</p>`
export const error = msg => `<p class="error" role="alert">${esc(msg)}</p>`
export const json = obj => `<pre>${esc(JSON.stringify(obj, null, 2))}</pre>`
export const option = (value, label) => `<option value="${esc(value)}">${esc(label)}</option>`
export const heading = (page, text, action = '') => `<div class="heading"><div><h1>${page}</h1><p>${text}</p></div>${action}</div>`
export const badge = (label, color = '') => `<span class="badge ${color}"><i class="dot"></i>${esc(label)}</span>`
export const status = key => {
  const info = {
    operacional: ['Operacional', 'green'], instavel: ['Degradado', 'yellow'],
    indisponivel: ['Indisponível', 'red'], sem_dados: ['Sem dados', ''],
    modelo_ausente: ['Sem modelo', 'yellow'], confirmada: ['Confirmada', 'green'],
    inconclusiva: ['Inconclusiva', 'yellow'], refutada: ['Refutada', 'red'],
    provavel: ['Provável', 'blue'], sucesso: ['Sucesso', 'green'], recusada: ['Recusada', 'red'],
    cancelada: ['Cancelada', 'yellow'], solicitada: ['Solicitada', 'blue']
  }[key]
  return info ? badge(...info) : badge(key || 'Sem dados')
}
export const source = fonte => ({'LAB-REAL': 'Laboratório · HTTP', 'LAB-REAL-MCP': 'Laboratório · MCP'}[fonte] || esc(fonte) || 'Cadastro local')
export const transport = key => ({mcp: 'MCP', local: 'Local', simulado: 'Simulado'}[key] || '—')
export const mode = key => key === 'auto' ? 'Automático' : key.toUpperCase()

let noticeTimer
export function notify(message) {
  const el = $('#notice')
  el.hidden = false
  el.textContent = message
  clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { el.hidden = true }, 6500)
}

export async function api(path, data, signal) {
  const options = {signal}
  if (data !== undefined) {
    options.method = 'POST'
    options.headers = {'Content-Type': 'application/json'}
    options.body = JSON.stringify(data)
  }
  let response
  try {
    response = await fetch('/api/' + path, options)
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new Error('O servidor local está indisponível. Confira a conexão e tente novamente.')
  }
  const value = await response.json().catch(() => null)
  if (!response.ok || value === null) throw new Error(value?.detail || 'Não foi possível concluir a operação.')
  return value
}

export function controls(config, tools = false) {
  return `<div class="controls">
    <label>Modo<select name="modo">${option('n1','Atendimento N1')}${option('n2','Investigação N2')}${tools ? '' : option('auto','Automático')}</select></label>
    <label hidden>Ambiente<select name="ambiente">${option('simulado','Simulado')}${option('real','Laboratório real')}</select></label>
    <label hidden>Cenário<select name="cenario">${config.cenarios.map(c => option(c.id, c.id + ' · ' + c.relato)).join('')}</select></label>
    <label hidden>Transporte<select name="transporte">${option('local','HTTP local')}${option('mcp','MCP')}</select></label>
  </div>`
}

export function readControls(root) {
  const fields = Object.fromEntries([...root.querySelectorAll('select')].map(el => [el.name, el]))
  const modo = fields.modo.value
  const ambiente = modo === 'n1' ? null : fields.ambiente.value
  fields.ambiente.parentElement.hidden = !ambiente
  fields.cenario.parentElement.hidden = ambiente !== 'simulado'
  fields.transporte.parentElement.hidden = ambiente !== 'real'
  return {modo, ambiente, cenario: ambiente === 'simulado' ? fields.cenario.value : null,
          transporte: ambiente === 'real' ? fields.transporte.value : 'local'}
}
