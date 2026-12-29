import {$, main, api, badge, date, duration, empty, esc, heading, human, loading, num, source, status} from './ui.js'

const refs = ids => ids.map(id => `<code>${esc(id)}</code>`).join(' · ')
function evidence(e) {
  const detail = {
    status: () => `${status(e.status)} ${e.status_http == null ? '' : 'HTTP ' + e.status_http + ' · ' + duration(e.duracao_ms)}`,
    metrica: () => `${esc(e.nome)} · ${num(e.valor, 4)} ${esc(e.unidade)}`,
    dependencia: () => 'Depende de ' + esc(e.depende_de)
  }[e.tipo]
  return `<article class="evidence">
    <div class="row"><strong>${esc(e.servico)}</strong><code>${esc(e.id)}</code></div>
    <p>${detail ? detail() : esc(e.mensagem || e.descricao || e.resumo || e.sintomas || e.evento)}</p>
    <small>${[e.fonte, e.horario ? date(e.horario) : e.data].filter(Boolean).map(esc).join(' · ')}</small>
  </article>`
}

function diagnosis(turn) {
  const d = turn.diagnostico, cause = d.causa_raiz
  const facts = (title, matches) => {
    const items = d.evidencias.filter(matches)
    return `<section class="card"><h2>${title} · ${items.length}</h2>${items.map(evidence).join('') || empty('Nenhum registro recuperado.')}</section>`
  }
  return `<div class="stack">
    <section class="card stack">
      <div class="row"><div class="actions">${status(d.estado)}${badge(d.ambiente === 'real' ? 'Real' : 'Simulado', 'blue')}</div>
        <small>${date(turn.momento)} · ${duration(turn.duracao_ms)}</small></div>
      <div><h3>Relato inicial</h3><p class="answer">${esc(d.relato)}</p></div>
      <div><h3>Problema identificado</h3><p>${esc(d.problema_identificado)}</p>
        <small>Serviços afetados · ${esc(d.servicos_afetados.join(', ') || 'Nenhum confirmado')}</small></div>
      <div class="cause ${cause ? '' : 'inconclusive'}"><h3>Causa raiz</h3>
        ${cause ? `<p>${esc(cause.descricao)} · ${esc(cause.servico)}</p><small>${refs(cause.evidencias)}</small>`
                 : '<p>Evidências insuficientes para confirmar uma causa única.</p>'}</div>
      <div class="actions"><a class="link" href="#workspace/${turn.thread}">Conversa</a>
        <a class="link" href="#audit/${turn.id}">Auditoria</a><code>${turn.id}</code></div>
      ${turn.falhas.length ? `<p class="yellow">${turn.falhas.map(human).join(' · ')}</p>` : ''}
    </section>
    <section class="card"><h2>Hipóteses</h2>
      ${d.hipoteses.map(h => `<article class="evidence">
        <div class="row"><strong>${esc(h.descricao)} · ${esc(h.servico)}</strong>${status(h.classificacao)}</div>
        <small>Favoráveis · ${refs(h.evidencias) || 'Nenhuma'}</small>
        ${h.evidencias_contrarias.length ? `<small>Contrárias · ${refs(h.evidencias_contrarias)}</small>` : ''}
      </article>`).join('') || empty('Nenhuma hipótese sustentada.')}
    </section>
    <section class="card"><h2>Próximos passos</h2>
      ${d.proximos_passos.map(p => `<article class="evidence"><p>${esc(p.descricao)}</p><small>${refs(p.evidencias)}</small></article>`).join('') || empty('Sem recomendações.')}
    </section>
    ${facts('Evidências', e => !['log','metrica'].includes(e.tipo))}
    ${facts('Logs', e => e.tipo === 'log')}
    ${facts('Métricas', e => e.tipo === 'metrica')}
    <section class="card"><h2>Documentação recuperada</h2>
      ${d.fontes_rag.map(f => `<article class="evidence">
        <strong>${esc(f.titulo)} · ${esc(f.secao)}</strong><small>${esc(f.id)} · ${esc(f.caminho)} · Similaridade ${num(f.similaridade, 4)}</small>
        <details><summary>Trecho recuperado</summary><p>${esc(f.texto)}</p></details></article>`).join('') || empty('Nenhum documento recuperado.')}
    </section>
  </div>`
}

export async function investigations(config, signal, id) {
  main.innerHTML = heading('Incident Investigator', 'Diagnósticos N2, evidências e próximos passos.') + loading('Carregando investigações…')
  const items = await api('investigacoes', undefined, signal)
  if (signal.aborted) return
  const selected = id ? items.find(i => i.id === id) : items[0]
  $('.loading').outerHTML = items.length ? `<div class="split">
    <section class="card"><h2>Investigações · ${items.length}</h2>
      <div class="list">${items.map(i => `<a href="#investigations/${i.id}" ${selected === i ? 'aria-current="true"' : ''}>
        <span class="clamp">${esc(i.relato)}</span><small>${source(i.fonte)} · ${date(i.momento)}</small>
      </a>`).join('')}</div>
    </section>${selected ? diagnosis(selected) : empty('Investigação não encontrada.')}
  </div>` : `<section class="card">${empty('Nenhuma investigação concluída.')}<a class="link" href="#workspace/new">Iniciar atendimento</a></section>`
}
