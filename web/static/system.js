import {$, main, api, badge, controls, date, duration, empty, error, esc, heading, human, json, loading, num, option, readControls, status, transport} from './ui.js'

export async function tools(config, signal) {
  main.innerHTML = heading('Tool Explorer', 'Explore o catálogo e execute consultas de leitura pelo backend.') + `
    <div class="split">
      <section class="card stack">${controls(config)}<div class="list" id="catalog"></div></section>
      <div id="tool" class="stack"></div>
    </div>`
  const fields = $('.controls')
  const catalogue = $('#catalog'), panel = $('#tool')
  let revision = 0
  function display(tool, connections, selection) {
    const remote = selection.ambiente === 'real'
    const availability = !tool.permitida ? badge('Sem permissão','yellow')
      : tool.name === 'buscar_documentacao' && !connections.embeddings ? badge('Embeddings indisponíveis','yellow')
      : remote && ['consultar_logs','consultar_status_servico','consultar_dependencias','consultar_metricas'].includes(tool.name)
        ? status(tool.origem === 'mcp' && connections.mcp !== 'operacional' ? connections.mcp : connections.observador)
        : badge('Disponível','green')
    panel.innerHTML = `<section class="card stack">
      <div class="row"><h2 class="mono">${esc(tool.name)}</h2>${availability}</div>
      <p>${esc(tool.description)}</p>
      <div class="actions">${badge(transport(tool.origem),'blue')}${badge(tool.permissao)}</div>
      <details><summary>Schema dos argumentos</summary>${json(tool.parameters)}</details>
      ${tool.testavel ? `<form class="stack">
        ${Object.entries(tool.parameters.properties).map(([key, arg]) => `<label>${human(key)}
          <input name="${key}" required maxlength="${arg.maxLength}" autocomplete="off">
          <small>${esc(arg.description)}</small></label>`).join('')}
        <button class="primary">Executar consulta</button></form>` : '<p class="muted">Operações de escrita exigem uma conversa N1 e aprovação humana.</p>'}
      </section><section id="result" class="card" hidden></section>`
    const form = panel.querySelector('form')
    if (form) form.onsubmit = async event => {
      event.preventDefault()
      const output = $('#result'), button = form.querySelector('button')
      output.hidden = false
      output.innerHTML = loading('Executando consulta…')
      button.disabled = true
      try {
        const dados = await api('ferramentas/testar', {
          config: selection, nome: tool.name, argumentos: Object.fromEntries(new FormData(form))
        }, signal)
        output.innerHTML = '<h2>Resultado</h2>' + json(dados)
      } catch (err) {
        output.innerHTML = error(err.message)
      } finally {
        button.disabled = false
      }
    }
  }
  async function load() {
    const current = ++revision, selection = readControls(fields)
    panel.replaceChildren()
    catalogue.innerHTML = loading('Carregando ferramentas…')
    try {
      const [items, connections] = await Promise.all([
        api('ferramentas', selection, signal), api('conexoes', undefined, signal)
      ])
      if (signal.aborted || revision !== current) return
      catalogue.innerHTML = items.map(tool => `<button>${esc(tool.name)}<small>${transport(tool.origem)} · ${tool.permissao}</small></button>`).join('')
      const buttons = catalogue.querySelectorAll('button')
      buttons.forEach((button,i) => {
        button.onclick = () => {
          catalogue.querySelector('[aria-current]')?.removeAttribute('aria-current')
          button.setAttribute('aria-current','true')
          display(items[i], connections, selection)
        }
      })
      buttons[0]?.click()
    } catch (err) {
      if (!signal.aborted && revision === current) catalogue.innerHTML = error(err.message)
    }
  }
  fields.onchange = load
  await load()
}

export async function audit(config, signal, id) {
  main.innerHTML = heading('Audit Log', 'Eventos de execução e decisões registradas no SQLite.') + `
    <div class="stack">
      <form class="card filters">
        <label>Ferramenta<input name="ferramenta" placeholder="Todas"></label>
        <label>Evento<select name="evento">${option('','Todos')}${['solicitada','sucesso','recusada','confirmada','cancelada'].map(v => option(v,v)).join('')}</select></label>
        <label>Transporte<select name="transporte">${option('','Todos')}${['local','mcp','simulado'].map(v => option(v,transport(v))).join('')}</select></label>
        <label>Solicitação<input name="solicitacao" value="${esc(id)}" placeholder="Identificador"></label>
        <button class="primary">Filtrar</button>
      </form>
      <section id="events" class="card"></section>
    </div>`
  const form = $('.filters'), output = $('#events')
  async function load(page) {
    output.innerHTML = loading('Consultando auditoria…')
    const params = new URLSearchParams(new FormData(form))
    params.set('pagina',page)
    try {
      const {itens, mais} = await api('auditoria?' + params, undefined, signal)
      if (signal.aborted) return
      output.innerHTML = itens.length ? `<div class="table"><table>
        <thead><tr><th>Data e hora</th><th>Ferramenta</th><th>Evento / resultado</th><th>Duração</th><th>Transporte</th><th>Solicitação</th><th>Argumentos</th></tr></thead>
        <tbody>${itens.map(r => `<tr><td data-label="Data e hora">${date(r.momento)}</td>
          <td data-label="Ferramenta"><code>${esc(r.ferramenta)}</code></td>
          <td data-label="Evento"><div>${status(r.evento)}<br><small>${human(r.codigo_resultado)}</small></div></td>
          <td data-label="Duração">${duration(r.duracao_ms)}</td><td data-label="Transporte">${transport(r.transporte)}</td>
          <td data-label="Solicitação"><details><summary class="mono">${esc(r.solicitacao_id.slice(0,10))}</summary>
            <code>${esc(r.solicitacao_id)}</code>${r.thread_id ? `<a href="#workspace/${r.thread_id}" class="link">Conversa</a>` : ''}</details></td>
          <td data-label="Argumentos"><details><summary>Ver campos</summary>${json(r.argumentos)}</details></td></tr>`).join('')}</tbody>
        </table></div>
        <div class="row"><small>Página ${page}</small><div class="actions"><button id="prev" ${page === 1 ? 'disabled' : ''}>Anterior</button>
          <button id="next" ${mais ? '' : 'disabled'}>Próxima</button></div></div>` : empty('Nenhum evento para esses filtros.')
      if ($('#prev')) $('#prev').onclick = () => load(page - 1)
      if ($('#next')) $('#next').onclick = () => load(page + 1)
    } catch (err) {
      if (!signal.aborted) output.innerHTML = error(err.message)
    }
  }
  form.onsubmit = event => {event.preventDefault(); load(1)}
  await load(1)
}

export async function evaluation(config, signal) {
  main.innerHTML = heading('Evaluation Center','Comparação por versão, ambiente e transporte.') + loading('Lendo relatórios…')
  const groups = await api('avaliacoes', undefined, signal)
  if (signal.aborted) return
  $('.loading').outerHTML = `<div class="stack">
    ${Object.entries(groups).map(([name, rows]) => `<section class="card">
      <div class="row"><h2>${esc(name)}</h2>${rows[0].pares != null ? badge(rows[0].pares + '/' + rows[0].total + ' pares corretos','blue') : ''}</div>
      <div class="table"><table>
        <thead><tr><th>Versão</th><th>Transporte</th><th>Cenários</th><th>Acertos</th><th>Taxa</th><th>Falsas confirmações</th><th>Latência média</th></tr></thead>
        <tbody>${rows.map(r => `<tr><td data-label="Versão">v${esc(r.versao)}</td><td data-label="Transporte">${esc(r.transporte)}</td><td data-label="Cenários">${num(r.total)}</td>
          <td data-label="Acertos">${num(r.acertos)}</td><td data-label="Taxa">${r.taxa_acerto_pct == null ? '—' : num(r.taxa_acerto_pct) + '%'}</td>
          <td data-label="Falsas confirmações">${num(r.falsas_confirmacoes)}</td><td data-label="Latência média">${duration(r.latencia_media_ms)}</td></tr>`).join('')}</tbody>
      </table></div>
      <details><summary>Arquivos de origem</summary>${[...new Set(rows.map(r => r.arquivo))].map(f => `<p class="mono">${esc(f)}</p>`).join('')}</details>
      ${name.includes('controlado') ? '<p class="graph-note">Modelo e embeddings fixos. O acerto é medido por par de transportes.</p>' : ''}
      ${name.includes('real') && rows.some(r => r.versao === '0.7') ? '<p class="graph-note">Na V0.7, o primeiro caso HTTP incluiu o carregamento do Qwen3. Cada cenário foi executado uma vez por transporte.</p>' : ''}
    </section>`).join('') || empty('Nenhum relatório completo encontrado.')}
    <p class="muted">— Dado ausente no relatório. Compare resultados dentro do mesmo ambiente.</p>
  </div>`
}
