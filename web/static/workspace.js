import {$, main, api, controls, date, duration, empty, error, esc, heading, human, loading, mode, notify, readControls, source} from './ui.js'

function turn(t, running) {
  const calls = t.chamadas.map(c => `<div class="call">
    <code>${esc(c.ferramenta)}</code><span class="${c.ok ? 'green' : 'red'}">${c.ok ? 'Concluída' : human(c.codigo)} · ${duration(c.duracao_ms)}</span>
  </div>`).join('')
  return `<article class="turn">
    <p class="bubble">${esc(t.relato)}</p>
    ${calls ? `<details ${running ? 'open' : ''}><summary>${t.chamadas.length} ${t.chamadas.length === 1 ? 'chamada de ferramenta' : 'chamadas de ferramentas'}</summary>${calls}</details>` : ''}
    ${t.falhas.length ? `<p class="yellow">${t.falhas.map(human).join(' · ')}</p>` : ''}
    ${t.resposta ? `<div class="row"><h3>ResolveAI · ${mode(t.rota)}</h3><small>${duration(t.duracao_ms)}</small></div>
       <p class="answer">${esc(t.resposta)}</p>` : ''}
    ${t.diagnostico && t.resposta ? `<a class="link" href="#investigations/${t.id}">Abrir investigação →</a>` : ''}
  </article>`
}

function approval(p) {
  const open = p.ferramenta === 'criar_chamado'
  const title = open ? 'Abrir chamado' : 'Adicionar observação'
  return `<section class="approval">
    <h3 class="yellow">${title} · confirmação necessária</h3>
    <dl>${Object.entries(p.argumentos).map(([key,val]) => `<dt>${human(key)}</dt><dd>${esc(val)}</dd>`).join('')}</dl>
    ${p.relacionados.map(c => `<div class="line"><span>${esc(c.id)} · ${esc(c.resumo)}</span></div>`).join('')}
    ${open && p.relacionados.length ? '<p>Confirme apenas se este for um incidente distinto.</p>' : ''}
    ${p.permitida ? `<div class="actions"><button class="primary" data-decision="true">Confirmar ${open ? 'abertura' : 'observação'}</button>
      <button data-decision="false">Recusar</button></div>` : error('A decisão exige o perfil original da operação.')}
  </section>`
}

export async function workspace(config, signal, id) {
  main.innerHTML = heading('AI Workspace', 'Atendimento técnico e investigação com o ResolveAI.',
    '<a class="button" href="#workspace/new">+ Nova conversa</a>') + loading('Recuperando conversas…')
  const history = await api('sessoes', undefined, signal)
  if (signal.aborted) return
  if (!id && history.length) {
    location.replace('#workspace/' + history[0].id)
    return
  }
  let session = id && id !== 'new' ? await api('sessoes/' + id, undefined, signal) : null
  if (signal.aborted) return
  const profile = config.escrita ? 'Operador N1 · escrita com confirmação' : 'Consulta · somente leitura'
  $('.loading').outerHTML = `<div class="split">
    <div class="stack">
      ${session ? '' : `<section class="card"><h2>Configuração</h2>${controls(config)}</section>`}
      <section class="card"><h2>Conversas</h2>
        <div class="list">${history.map(t => `<a href="#workspace/${t.id}" ${t.id === id ? 'aria-current="true"' : ''}>
          ${mode(t.modo)} · ${source(t.fonte)}<small>${date(t.ultima || t.criado_em)} · ${t.id.slice(0,8)}</small>
        </a>`).join('') || empty('Nenhuma conversa salva.')}</div>
      </section>
    </div>
    <section class="card thread">
      <div class="row"><h2 id="thread-caption"></h2><small>${profile}</small></div>
      <div class="stream" aria-live="polite"></div>
      <form class="composer">
        <textarea aria-label="Relato" name="relato" rows="2" required maxlength="4000" placeholder="Descreva o problema ou consulte um chamado…"></textarea>
        <div class="row"><small>Ctrl + Enter para enviar</small><button class="primary">Enviar</button></div>
      </form>
    </section>
  </div>`
  const stream = $('.stream'), form = $('.composer'), textarea = form.elements.relato
  const options = $('.controls')
  let timer, busy = false
  signal.addEventListener('abort', () => clearTimeout(timer))
  function setup() {
    const fields = readControls(options)
    const scenario = config.cenarios.find(c => c.id === fields.cenario)
    $('#thread-caption').textContent = mode(fields.modo) + (scenario ? ' · ' + scenario.id : '')
    stream.innerHTML = scenario ? `<div class="stack tight"><h3>Relato do cenário</h3><p>${esc(scenario.relato)}</p>
      <button id="use-scenario">Usar este relato</button></div>` : empty('Inicie o atendimento enviando uma solicitação.')
    if (scenario) $('#use-scenario').onclick = () => { textarea.value = scenario.relato; textarea.focus() }
  }
  function render() {
    const processing = session.processando || busy
    $('#thread-caption').textContent = mode(session.modo) + ' · ' + source(session.fonte)
    const content = session.turnos.map((t, i) => turn(t, processing && i === session.turnos.length - 1)).join('')
    const next = processing ? loading('Analisando a solicitação…') : session.pendencia ? approval(session.pendencia)
      : session.interrompida ? '<button id="resume">Retomar execução interrompida</button>' : ''
    const html = (content || empty('Envie uma solicitação.')) + (session.falhou ? error('A execução foi interrompida. Consulte o estado salvo.') : '') + next
    if (stream.dataset.last !== html) {
      const bottom = stream.scrollHeight - stream.scrollTop - stream.clientHeight < 65
      stream.innerHTML = html
      stream.dataset.last = html
      if (bottom) stream.scrollTop = stream.scrollHeight
    }
    const blocked = processing || !!session.pendencia || session.interrompida
    textarea.disabled = blocked
    form.querySelector('button').disabled = blocked
    if (processing && !busy) timer = setTimeout(refresh, 650)
    if ($('#resume')) $('#resume').onclick = () => send('continuar', {})
    stream.querySelectorAll('[data-decision]').forEach(button => {
      button.onclick = () => send('decisao', {operacao_id: session.pendencia.operacao_id, aprovado: button.dataset.decision === 'true'})
    })
  }
  async function refresh() {
    try {
      session = await api('sessoes/' + id, undefined, signal)
      if (!signal.aborted) render()
    } catch (err) {
      if (!signal.aborted) {
        notify(err.message)
        timer = setTimeout(refresh, 3000)
      }
    }
  }
  async function send(action, payload) {
    if (busy) return
    busy = true
    form.querySelector('button').disabled = true
    try {
      const fresh = !session
      if (fresh) {
        const created = await api('sessoes', readControls(options), signal)
        id = created.id
      } else render()
      await api('sessoes/' + id + '/' + action, payload, signal)
      if (signal.aborted) return
      textarea.value = ''
      if (fresh) location.hash = 'workspace/' + id
      else {
        busy = false
        await refresh()
      }
    } catch (err) {
      if (signal.aborted) return
      notify(err.message)
      busy = false
      if (session) await refresh()
      else form.querySelector('button').disabled = false
    }
  }
  if (session) render()
  else {
    options.onchange = setup
    setup()
  }
  form.onsubmit = event => {
    event.preventDefault()
    if (textarea.value.trim()) send('mensagens', {relato: textarea.value.trim()})
  }
  textarea.onkeydown = event => {
    if (event.ctrlKey && event.key === 'Enter') {
      event.preventDefault()
      form.requestSubmit()
    }
  }
}
