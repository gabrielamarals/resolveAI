import {$, main, api, error, loading, status} from './ui.js'
import {overview} from './overview.js'
import {workspace} from './workspace.js'
import {investigations} from './investigations.js'
import {tools, audit, evaluation} from './system.js'

const pages = {overview, workspace, investigations, tools, audit, evaluation}
const menu = $('#menu'), sidebar = $('#sidebar')
let controller
let config

function drawer(open) {
  sidebar.classList.toggle('open', open)
  menu.setAttribute('aria-expanded', String(open))
  $('#scrim').hidden = !open
  if (open) sidebar.querySelector('nav a').focus()
}
menu.onclick = () => drawer(!sidebar.classList.contains('open'))
$('#scrim').onclick = () => {drawer(false); menu.focus()}
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && sidebar.classList.contains('open')) {
    drawer(false)
    menu.focus()
  }
})
sidebar.querySelector('nav').addEventListener('click', () => drawer(false))

async function connections() {
  const output = $('#connections'), btn = $('#probe')
  btn.disabled = true
  output.innerHTML = loading('Verificando…')
  try {
    const data = await api('conexoes')
    output.innerHTML = [['ollama','Ollama'],['mcp','MCP'],['observador','Observador']]
      .map(([k, label]) => `<div class="row">${label}${status(data[k])}</div>`).join('')
  } catch (err) {
    output.innerHTML = error(err.message)
  } finally {
    btn.disabled = false
  }
}
$('#probe').onclick = connections

async function route() {
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal
  const [key, id = ''] = location.hash.slice(1).split('/')
  const page = Object.hasOwn(pages,key) ? key : 'overview'
  const active = $('nav a[href="#' + page + '"]')
  $('nav a[aria-current]')?.removeAttribute('aria-current')
  active.setAttribute('aria-current','page')
  $('#breadcrumb').textContent = active.lastChild.textContent.trim()
  document.title = $('#breadcrumb').textContent + ' · ResolveAI'
  drawer(false)
  window.scrollTo(0,0)
  main.focus({preventScroll:true})
  try {
    if (!config) config = await api('config', undefined, signal)
    if (signal.aborted) return
    $('#profile').textContent = config.escrita ? 'Operador N1' : 'Somente leitura'
    await pages[page](config, signal, id)
  } catch (err) {
    if (!signal.aborted) {
      main.innerHTML = error(err.message) + '<button id="retry">Tentar novamente</button>'
      $('#retry').onclick = route
    }
  }
}
window.addEventListener('hashchange', route)
route()
connections()
