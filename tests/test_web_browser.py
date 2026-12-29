"""Fluxos do navegador com FastAPI real, SQLite temporário e modelo simulado."""
import os
from pathlib import Path
from socket import socket
from threading import Thread
from time import monotonic, sleep

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from cliente_mcp import ClienteMCP
from incidentes import ErroIncidente
from infraestrutura_real import InfraestruturaReal
from test_web import Modelo, OPERADOR, resposta
from web.api import criar_app


@pytest.fixture(scope="module")
def navegador():
    with sync_playwright() as playwright:
        canal = os.environ.get("RESOLVEAI_BROWSER", "msedge" if os.name == "nt" else None)
        browser = playwright.chromium.launch(channel=canal, headless=True)
        yield browser
        browser.close()


@pytest.fixture
def painel(navegador, base_indexada, provedor_falso, monkeypatch):
    provedor_falso.vetores_consulta["erp: ERP apresenta erro de conexão"] = provedor_falso.vetores["erp"]
    modelo = Modelo(
        resposta(consultar_status_servico={"servico": "erp"}, consultar_logs={"servico": "erp"},
                 consultar_dependencias={"servico": "erp"}),
        resposta('{"hipoteses":[],"proximos_passos":[]}'),
        resposta(adicionar_observacao={"id_chamado": "CH-1001", "texto": "Incidente voltou."}),
        resposta('{"resposta":"fatos"}'),
    )
    app = criar_app(banco=base_indexada, usuario=OPERADOR, cliente=modelo, embeddings=provedor_falso)
    monkeypatch.setattr("web.observabilidade.conexoes", lambda: {
        "ollama": "operacional", "mcp": "operacional", "observador": "indisponivel", "embeddings": True
    })

    def sem_laboratorio(*a, **kw):
        raise ErroIncidente("monitoramento_indisponivel", "Laboratório indisponível.")

    monkeypatch.setattr(InfraestruturaReal, "_consultar", sem_laboratorio)
    monkeypatch.setattr(ClienteMCP, "consultar", sem_laboratorio)
    with socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        servidor = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="on"))
        thread = Thread(target=servidor.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        prazo = monotonic() + 8
        while not servidor.started and monotonic() < prazo:
            sleep(.02)
        assert servidor.started
        pagina = navegador.new_page(viewport={"width": 1440, "height": 950})
        pagina.set_default_timeout(6000)
        erros = []
        pagina.on("pageerror", lambda e: erros.append(str(e)))
        pagina.on("console", lambda msg: erros.append(msg.text) if msg.type == "error" else None)
        try:
            pagina.goto(f"http://127.0.0.1:{port}/")
            yield pagina
            assert not erros
        finally:
            pagina.close()
            servidor.should_exit = True
            thread.join(8)


def navegar(pagina, destino):
    if pagina.locator("#menu").is_visible():
        pagina.locator("#menu").click()
    pagina.locator(f'nav a[href="#{destino}"]').click()


def test_navegacao_e_responsividade(painel):
    pagina = painel
    expect(pagina.locator("#lab")).to_contain_text("Sem amostras atuais")
    for largura in (1440, 1024, 768, 390, 320):
        pagina.set_viewport_size({"width": largura, "height": 900})
        for rota, alvo in (
            ("overview", ".stats"), ("workspace", ".composer"), ("investigations", ".empty"),
            ("tools", "#tool form"), ("audit", "#events .empty"), ("evaluation", "table"),
        ):
            navegar(pagina, rota)
            expect(pagina.locator(alvo).first).to_be_visible()
            assert pagina.evaluate("document.documentElement.scrollWidth <= innerWidth"), (largura, rota)
            if os.environ.get("RESOLVEAI_CAPTURAS") and largura in (1440, 390):
                caminho = Path(os.environ["RESOLVEAI_CAPTURAS"]) / f"{rota}-{largura}.png"
                pagina.screenshot(path=caminho, full_page=True, animations="disabled")


def test_consulta_e_filtro_de_auditoria(painel):
    navegar(painel, "tools")
    painel.locator("#tool input").fill("vpn")
    painel.get_by_text("Executar consulta").click()
    expect(painel.locator("#result")).to_contain_text("instavel")
    navegar(painel, "audit")
    painel.locator('[name="ferramenta"]').fill("consultar_status_servico")
    painel.locator('[name="evento"]').select_option("sucesso")
    painel.get_by_text("Filtrar").click()
    expect(painel.locator("tbody tr")).to_have_count(1)
    painel.get_by_text("Ver campos").click()
    expect(painel.locator("td pre")).to_contain_text("vpn")


def test_investigacao_e_confirmacao_persistente(painel):
    painel.get_by_text("Novo atendimento").click()
    painel.locator('[name="modo"]').select_option("n2")
    painel.locator('[name="cenario"]').select_option("CEN-014")
    painel.locator("textarea").fill("ERP apresenta erro de conexão")
    painel.get_by_text("Enviar", exact=True).click()
    painel.get_by_text("Abrir investigação").click()
    expect(painel.locator(".cause")).to_contain_text("banco_erp")
    expect(painel.locator("main")).to_contain_text("Trecho recuperado")
    painel.get_by_text("Conversa", exact=True).click()
    painel.get_by_text("Nova conversa").click()
    painel.locator("textarea").fill("Adicionar observação em CH-1001")
    painel.get_by_text("Enviar", exact=True).click()
    expect(painel.locator(".approval")).to_contain_text("Incidente voltou.")
    painel.reload()
    painel.get_by_text("Confirmar observação").click()
    expect(painel.locator(".answer")).to_be_visible()
    expect(painel.locator(".approval")).to_have_count(0)
    painel.reload()
    expect(painel.locator(".answer")).to_be_visible()
