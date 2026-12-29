import {$, main, api, badge, date, duration, empty, error, esc, heading, loading, num, source, status} from './ui.js'

const names = {erp: 'ERP', vpn: 'VPN', email: 'E-mail', internet: 'Internet', banco_erp: 'PostgreSQL'}
const icons = {erp:'\ue7c1', vpn:'\ue72e', email:'\ue715', internet:'\ue774', banco_erp:'\ue8b7'}
const stat = (name, value, note, color) => `<section class="card stat">
  <div class="row"><small>${name}</small><i class="dot ${color}"></i></div>
  <p class="number">${value}</p><small>${note}</small>
</section>`

function service(name, state) {
  return `<div class="line"><span class="service-name"><i class="icon" aria-hidden="true">${icons[name] || '\ue7c1'}</i>
    ${esc(names[name] || name)}</span>${status(state)}</div>`
}

function draw(canvas, points, color) {
  const width = canvas.clientWidth, height = canvas.clientHeight, ratio = window.devicePixelRatio || 1
  canvas.width = width * ratio
  canvas.height = height * ratio
  const ctx = canvas.getContext('2d')
  ctx.scale(ratio, ratio)
  const peak = Math.max(...points.map(p => p.value))
  const max = peak ? peak * 1.15 : 1
  const left = 40, bottom = height - 23
  ctx.font = '11px Segoe UI'
  ctx.fillStyle = '#a1afbe'
  ctx.strokeStyle = '#2e3743'
  for (const part of [0, 0.5, 1]) {
    const y = bottom - part * (bottom - 10)
    ctx.fillText(num(max * part, 1), 0, y + 4, left - 5)
    ctx.beginPath()
    ctx.moveTo(left, y)
    ctx.lineTo(width, y)
    ctx.stroke()
  }
  const first = points[0].time, last = points.at(-1).time
  const clock = t => new Date(t).toLocaleTimeString('pt-BR', {hour:'2-digit', minute:'2-digit'})
  ctx.fillText(clock(first), left, height - 3)
  if (clock(last) !== clock(first)) ctx.fillText(clock(last), width - 30, height - 3)
  ctx.strokeStyle = ctx.fillStyle = color
  ctx.lineWidth = 2
  ctx.beginPath()
  let x, y
  for (const [i, point] of points.entries()) {
    x = left + (width - left - 5) * (last === first ? 0.5 : (point.time - first) / (last - first))
    y = bottom - (bottom - 10) * point.value / max
    if (!i || point.time - points[i - 1].time > 35000) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
  }
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(x, y, 3.5, 0, Math.PI * 2)
  ctx.fill()
}

function chart(samples, key, label, unit, metrics) {
  const metric = metrics.find(m => m.nome === key)
  const points = samples[key]
  if (metric) {
    const time = Date.parse(metric.horario)
    if (time > (points.at(-1)?.time ?? 0)) points.push({time, value: metric.valor * (unit === 'ms' ? 1000 : 1)})
    if (points.length > 40) points.shift()
  }
  const latest = metric ? num(points.at(-1)?.value) + ' ' + unit : '—'
  return `<div class="chart"><small>${label}</small><strong>${latest}</strong>
    ${metric ? `<canvas id="${key}" role="img" aria-label="${label} · ${latest}"></canvas>` : empty('Sem amostras atuais')}
  </div>`
}

export async function overview(config, signal) {
  const samples = {erp_latencia_p95_seg: [], taxa_erros_5xx_pct: []}
  const title = heading('Overview', 'Visão geral dos serviços e atendimentos da Horizonte.',
    '<a class="button primary" href="#workspace/new">+ Novo atendimento</a>')
  main.innerHTML = title + loading('Consultando o painel…')
  const {servicos, chamados, recentes} = await api('overview', undefined, signal)
  if (signal.aborted) return
  const operational = servicos.filter(s => s.status === 'operacional').length
  main.innerHTML = title + `
    <div class="stack">
      <div class="stats">
        ${stat('Operacionais', operational + ' <span>/ ' + servicos.length + '</span>', 'Cadastro simulado', 'green')}
        ${stat('Degradados', servicos.filter(s => s.status === 'instavel').length, 'Cadastro simulado', 'yellow')}
        ${stat('Indisponíveis', servicos.filter(s => s.status === 'indisponivel').length, 'Cadastro simulado', 'red')}
        ${stat('Chamados ativos', chamados.length, 'Abertos e em atendimento', 'blue')}
      </div>
      <div class="grid">
        <div class="stack">
        <section class="card">
          <div class="row"><h2>Serviços monitorados</h2>${badge('Simulado', 'blue')}</div>
          ${servicos.map(s => service(s.nome, s.status)).join('') || empty('Sem serviços cadastrados.')}
        </section>
        <section class="card"><div class="row"><h2>Chamados ativos</h2><small>SQLite · local</small></div>
          ${chamados.map(c => `<div class="line"><div><p class="clamp">${esc(c.resumo)}</p>
              <small>CH-${c.id} · ${esc(names[c.servico] || c.servico)} · ${c.status === 'aberto' ? 'Aberto' : 'Em atendimento'}</small></div>
              ${badge(c.prioridade === 'media' ? 'Média' : c.prioridade === 'alta' ? 'Alta' : 'Baixa', {alta:'red',media:'yellow',baixa:'blue'}[c.prioridade])}</div>`).join('') || empty('Nenhum chamado ativo.')}
        </section>
        </div>
        <div class="stack">
        <section class="card">
          <div class="row"><h2>Laboratório real</h2><span id="live"></span></div>
          <div id="lab">${loading('Consultando o observador…')}</div>
        </section>
        <section class="card"><div class="row"><h2>Investigações recentes</h2><a class="link" href="#investigations">Ver todas</a></div>
          ${recentes.map(r => `<a class="line" href="#investigations/${r.id}"><div><p class="clamp">${esc(r.relato)}</p>
            <small>${date(r.momento)} · ${source(r.fonte)} · ${duration(r.duracao_ms)}</small></div>${status(r.diagnostico.estado)}</a>`).join('')
             || empty('Nenhuma investigação N2 concluída.')}</section>
        </div>
      </div>
    </div>`
  let timer
  const redraw = () => {
    for (const [key, color] of [['erp_latencia_p95_seg','#71adff'],['taxa_erros_5xx_pct','#ff818b']]) {
      const canvas = $('#' + key)
      if (canvas) draw(canvas, samples[key], color)
    }
  }
  window.addEventListener('resize', redraw, {signal})
  signal.addEventListener('abort', () => clearTimeout(timer))
  async function update() {
    try {
      const data = await api('monitoramento', undefined, signal)
      if (signal.aborted) return
      $('#live').innerHTML = data.erro ? badge('Coleta indisponível','yellow') : badge('Observador ativo','green')
      $('#lab').innerHTML = `
        ${data.servicos.map(s => service(s.servico, s.status)).join('')}
        <div class="charts">
          ${chart(samples, 'erp_latencia_p95_seg', 'Latência p95 · ERP', 'ms', data.metricas)}
          ${chart(samples, 'taxa_erros_5xx_pct', 'Erros HTTP 5xx', '%', data.metricas)}
        </div>
        <p class="graph-note">${data.erro ? 'Verifique o observador e o Prometheus no Docker.' : 'Prometheus · janelas de 30 s · amostras desta visita'}</p>`
      redraw()
    } catch (err) {
      if (!signal.aborted) $('#lab').innerHTML = error(err.message)
    }
    if (!signal.aborted) timer = setTimeout(update, 15000)
  }
  update()
}
