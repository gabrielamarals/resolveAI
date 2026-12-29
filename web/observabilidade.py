"""Leituras locais e sondas de disponibilidade, sem executar o modelo."""
import json
from contextlib import closing

import httpx
from ollama import Client, ResponseError

from agent import MODELO
from cliente_mcp import ClienteMCP
from embeddings import MODELO_EMBEDDING
from incidentes import ErroIncidente
from infraestrutura_real import InfraestruturaReal
from tools import CAMPOS

from .atendimento import transporte


def conexoes():
    estados = {"ollama": "indisponivel", "mcp": "indisponivel", "observador": "indisponivel"}
    try:
        with closing(Client(host="http://127.0.0.1:11434", timeout=2, trust_env=False)) as cliente:
            modelos = {m.model for m in cliente.list().models}
        estados["ollama"] = "operacional" if MODELO in modelos else "modelo_ausente"
        estados["embeddings"] = MODELO_EMBEDDING in modelos
    except (httpx.HTTPError, ConnectionError, ResponseError, ValueError):
        pass
    try:
        ClienteMCP().descobrir()
        estados["mcp"] = "operacional"
    except ErroIncidente:
        pass
    try:
        InfraestruturaReal().consultar_status_servico("todos")
        estados["observador"] = "operacional"
    except ErroIncidente:
        pass
    return estados


def monitoramento():
    fonte = InfraestruturaReal()
    dados = {"servicos": [], "metricas": [], "erro": None}
    try:
        dados["servicos"] = fonte.consultar_status_servico("todos")["evidencias"]
        dados["metricas"] = fonte.consultar_metricas("erp")["evidencias"]
    except ErroIncidente as erro:
        dados["erro"] = erro.resultado["codigo"]
    return dados


def overview(atendimento):
    with atendimento.banco.transacao() as db:
        servicos = [dict(r) for r in db.execute("SELECT nome, status FROM servicos ORDER BY nome")]
        chamados = [dict(r) for r in db.execute("""
            SELECT id, servico, resumo, prioridade, status FROM chamados
            WHERE status IN ('aberto', 'em_atendimento') ORDER BY id DESC
        """)]
    recentes = atendimento.investigacoes()[:5]
    return {"servicos": servicos, "chamados": chamados, "recentes": recentes}


def catalogo(atendimento, config):
    executor = atendimento.executor(config.fonte)
    esquemas = {e["function"]["name"]: e["function"] for e in executor.esquemas_disponiveis(incluir_restritas=True)}
    ferramentas = []
    for nome, ferramenta in executor.ferramentas.items():
        esquema = esquemas[nome]
        parametros = esquema["parameters"]
        for campo in ferramenta.campos:
            parametros["properties"][campo]["maxLength"] = CAMPOS[campo].limite
        ferramentas.append({
            **esquema, "permissao": ferramenta.permissao, "origem": transporte(config.fonte, nome),
            "permitida": atendimento.usuario.permite(ferramenta.permissao),
            "testavel": ferramenta.permissao == "leitura",
        })
    return ferramentas


def auditoria(atendimento, ferramenta, evento, solicitacao, modo, limite, pagina):
    filtros = ["a.usuario = ?"]
    params = [atendimento.usuario.usuario]
    for campo, valor in (("ferramenta", ferramenta), ("evento", evento), ("solicitacao_id", solicitacao)):
        if valor:
            filtros.append(f"a.{campo} = ?")
            params.append(valor)
    if modo:
        filtros.append("transporte(a.cenario, a.ferramenta) = ?")
        params.append(modo)
    sql = """
        SELECT a.momento, a.ferramenta, a.argumentos, a.evento, a.codigo_resultado, a.duracao_ms,
               a.solicitacao_id, a.cenario, s.thread_id, a.execucao_id
        FROM auditoria a LEFT JOIN solicitacoes_grafo s ON a.solicitacao_id = s.id
        WHERE """ + " AND ".join(filtros) + " ORDER BY a.id DESC LIMIT ? OFFSET ?"
    with atendimento.banco.transacao() as db:
        db.create_function("transporte", 2, transporte, deterministic=True)
        linhas = db.execute(sql, [*params, limite + 1, (pagina - 1) * limite]).fetchall()
    return {"mais": len(linhas) > limite, "itens": [
        {**dict(r), "argumentos": json.loads(r["argumentos"]), "transporte": transporte(r["cenario"], r["ferramenta"])}
        for r in linhas[:limite]
    ]}
