"""API e checkpoints reais, apenas inferência e infraestrutura externa substituídas."""
import json
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from ollama import ChatResponse

from autorizacao import ContextoUsuario
from cliente_mcp import ClienteMCP
from incidentes import ErroIncidente
from web.api import criar_app
from web.avaliacoes import relatorios

N1 = {"modo": "n1"}
N2 = {"modo": "n2", "ambiente": "simulado", "cenario": "CEN-014"}
MCP = {"modo": "n2", "ambiente": "real", "transporte": "mcp"}
OPERADOR = ContextoUsuario("gabriel", "operador_n1")


def resposta(texto="", **chamadas):
    return ChatResponse(message={"role": "assistant", "content": texto, "tool_calls": [
        {"function": {"name": nome, "arguments": dados}} for nome, dados in chamadas.items()
    ]})


class Modelo:
    def __init__(self, *respostas):
        self.respostas = iter(respostas)

    def chat(self, **kwargs):
        item = next(self.respostas)
        if isinstance(item, Exception):
            raise item
        return item


def abrir(api, config=N1):
    resultado = api.post("/api/sessoes", json=config)
    assert resultado.status_code == 201
    return "/api/sessoes/" + resultado.json()["id"]


def aguardar(api, url, condicao=lambda dados: not dados["processando"]):
    prazo = monotonic() + 8
    while monotonic() < prazo:
        dados = api.get(url).json()
        assert not dados["falhou"], dados
        if condicao(dados):
            return dados
        sleep(0.05)
    pytest.fail(f"Tempo esgotado: {dados}")


@pytest.mark.parametrize("config", [
    {"modo": "n2"}, {"modo": "n1", "ambiente": "real"}, {**N2, "transporte": "mcp"},
    {**N1, "perfil": "operador_n1"}, {**N2, "cenario": "CEN-999"},
])
def test_rejeita_configuracao_invalida(banco, config):
    with TestClient(criar_app(banco=banco)) as api:
        assert api.post("/api/sessoes", json=config).status_code == 422
        assert api.get("/api/sessoes").json() == []


def test_protecao_de_origem_e_permissoes(banco):
    with TestClient(criar_app(banco=banco, usuario=OPERADOR)) as api:
        assert api.post("/api/sessoes", json=N1, headers={"Origin": "https://externo.invalid"}).status_code == 403
        assert api.get("/api/config", headers={"Host": "externo.invalid"}).status_code == 400
        assert api.post("/api/ferramentas/testar", json={
            "config": N1, "nome": "criar_chamado", "argumentos": {},
        }).status_code == 403
        url = abrir(api)
        assert api.post(url + "/mensagens", json={"relato": " "}).status_code == 422
        assert api.post(url + "/mensagens", json={"relato": "teste", "perfil": "consulta"}).status_code == 422
    with TestClient(criar_app(banco=banco, usuario=ContextoUsuario("outro", "consulta"))) as api:
        assert api.get(url).status_code == 409
        assert not api.get("/api/sessoes").json()


@pytest.mark.parametrize("aprovar", [True, False])
def test_decisao_duravel_e_idempotente(banco, aprovar):
    modelo = Modelo(resposta(adicionar_observacao={"id_chamado": "CH-1001", "texto": "Falha persistente."}),
                    resposta('{"resposta":"fatos"}'))
    with TestClient(criar_app(banco=banco, usuario=OPERADOR, cliente=modelo)) as api:
        url = abrir(api)
        assert api.post(url + "/mensagens", json={"relato": "Registre a falha"}).status_code == 202
        proposta = aguardar(api, url)["pendencia"]
        assert proposta["argumentos"]["texto"] == "Falha persistente."
        assert api.post(url + "/continuar", json={}).status_code == 409
    with banco.transacao() as db:
        assert db.execute("SELECT count(*) FROM observacoes").fetchone()[0] == 0
    decisao = {"operacao_id": proposta["operacao_id"], "aprovado": aprovar}
    with TestClient(criar_app(banco=banco, usuario=ContextoUsuario("gabriel", "consulta"))) as api:
        assert api.post(url + "/decisao", json=decisao).status_code == 403
    with TestClient(criar_app(banco=banco, usuario=OPERADOR, cliente=modelo)) as api:
        assert api.get(url).json()["pendencia"] == proposta
        assert api.post(url + "/decisao", json={**decisao, "aprovado": "sim"}).status_code == 422
        assert api.post(url + "/decisao", json={**decisao, "operacao_id": "a" * 64}).status_code == 409
        assert api.post(url + "/decisao", json=decisao).status_code == 202
        assert aguardar(api, url)["pendencia"] is None
        assert api.post(url + "/decisao", json=decisao).status_code == 409
        auditoria = api.get("/api/auditoria?ferramenta=adicionar_observacao").json()["itens"]
        assert "Falha persistente." not in json.dumps(auditoria)
        assert any("sha256" in r["argumentos"]["texto"] for r in auditoria)
    with banco.transacao() as db:
        assert db.execute("SELECT count(*) FROM observacoes").fetchone()[0] == int(aprovar)


def test_progresso_historico_e_ollama_indisponivel(banco):
    liberar = Event()

    class ModeloLento:
        def chat(self, **kwargs):
            if kwargs["messages"][-1]["role"] == "user":
                return resposta(consultar_status_servico={"servico": "vpn"})
            liberar.wait(5)
            raise ConnectionError

    with TestClient(criar_app(banco=banco, cliente=ModeloLento())) as api:
        url = abrir(api)
        api.post(url + "/mensagens", json={"relato": "Status da VPN"})
        try:
            dados = aguardar(api, url, lambda d: d["turnos"] and d["turnos"][0]["chamadas"])
            assert dados["processando"]
            assert api.post(url + "/mensagens", json={"relato": "Outro"}).status_code == 409
        finally:
            liberar.set()
        assert "Ollama" in aguardar(api, url)["turnos"][0]["resposta"]
        api.post(url + "/mensagens", json={"relato": "VPN novamente"})
        assert len(aguardar(api, url)["turnos"]) == 2
    with TestClient(criar_app(banco=banco)) as api:
        assert len(api.get(url).json()["turnos"]) == 2


def test_investigacao_n2_com_rag(base_indexada, provedor_falso):
    relato = "ERP apresenta erro de conexão"
    provedor_falso.vetores_consulta["erp: " + relato] = provedor_falso.vetores["erp"]
    modelo = Modelo(
        resposta(consultar_status_servico={"servico": "erp"}, consultar_logs={"servico": "erp"},
                 consultar_dependencias={"servico": "erp"}),
        resposta('{"hipoteses":[],"proximos_passos":[]}'),
    )
    with TestClient(criar_app(banco=base_indexada, cliente=modelo, embeddings=provedor_falso)) as api:
        url = abrir(api, N2)
        api.post(url + "/mensagens", json={"relato": relato})
        turno = aguardar(api, url)["turnos"][0]
        assert turno["diagnostico"]["causa_raiz"]["servico"] == "banco_erp"
        assert turno["diagnostico"]["fontes_rag"]
        assert api.get("/api/investigacoes").json()[0]["id"] == turno["id"]
        assert api.get("/api/overview").json()["recentes"][0]["id"] == turno["id"]
        assert api.get("/api/auditoria", params={"solicitacao": turno["id"]}).json()["itens"]


def test_explorador_e_falha_mcp(banco, monkeypatch):
    def falha(*a, **kw):
        raise ErroIncidente("monitoramento_indisponivel", "MCP indisponível.")

    monkeypatch.setattr(ClienteMCP, "consultar", falha)
    with TestClient(criar_app(banco=banco)) as api:
        catalogo = api.post("/api/ferramentas", json=MCP).json()
        assert any(f["origem"] == "mcp" for f in catalogo)
        dados = {"config": MCP, "nome": "consultar_logs", "argumentos": {"servico": "erp"}}
        assert api.post("/api/ferramentas/testar", json=dados).status_code == 503
        assert api.post("/api/ferramentas/testar", json={**dados, "argumentos": {}}).status_code == 422
        assert api.post("/api/ferramentas/testar", json={**dados, "nome": "inexistente"}).status_code == 422
        assert api.post("/api/ferramentas/testar", json={**dados, "config": N2}).json()["ok"]
        assert api.get("/api/auditoria?transporte=mcp&evento=recusada").json()["itens"]


def test_avaliacoes_ignoram_parciais(tmp_path):
    pasta = tmp_path / "laboratorio/resultados/v07-windows/mcp"
    pasta.mkdir(parents=True)
    (pasta / "n2-real-parcial.json").write_text('{"resumo":{"total":1},"casos":[{}]}')
    assert relatorios(tmp_path) == {}
    dados = {"transporte": "mcp", "resumo": {"total": 1}, "casos": [{}], "restauracao": {"aprovada": True}}
    (pasta / "n2-real-final.json").write_text(json.dumps(dados))
    assert relatorios(tmp_path)["Laboratório real · ERP"][0]["falsas_confirmacoes"] is None
def test_status_sem_infraestrutura_e_sem_modelo(banco, monkeypatch):
    from infraestrutura_real import InfraestruturaReal
    from ollama import Client

    def indisponivel(*args, **kwargs):
        raise ErroIncidente("monitoramento_indisponivel", "Serviço indisponível.")

    def sem_ollama(*args, **kwargs):
        raise ConnectionError

    monkeypatch.setattr(ClienteMCP, "descobrir", indisponivel)
    monkeypatch.setattr(InfraestruturaReal, "_consultar", indisponivel)
    monkeypatch.setattr(Client, "list", sem_ollama)
    with TestClient(criar_app(banco=banco)) as api:
        assert api.get("/api/conexoes").json() == {
            "mcp": "indisponivel", "observador": "indisponivel", "ollama": "indisponivel"
        }
        assert api.get("/api/monitoramento").json() == {
            "erro": "monitoramento_indisponivel", "servicos": [], "metricas": []
        }
        assert api.get("/api/overview").json()["servicos"]


def test_modo_automatico_e_leitura_sem_escrita(banco):
    modelo = Modelo(resposta('{"rota":"n1"}'),
                    resposta(adicionar_observacao={"id_chamado": "CH-1001", "texto": "Tentativa"}),
                    resposta('{"resposta":"fatos"}'))
    with TestClient(criar_app(banco=banco, cliente=modelo)) as api:
        url = abrir(api, {**N2, "modo": "auto"})
        api.post(url + "/mensagens", json={"relato": "Adicione observação"})
        resultado = aguardar(api, url)
        assert resultado["turnos"][0]["rota"] == "n1"
        assert resultado["pendencia"] is None
        assert resultado["turnos"][0]["chamadas"][0]["codigo"] == "sem_permissao"
        assert api.get("/api/auditoria?evento=recusada").json()["itens"]
        with banco.transacao() as db:
            assert db.execute("SELECT count(*) FROM observacoes").fetchone()[0] == 0
