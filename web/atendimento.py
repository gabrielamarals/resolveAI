"""Adaptação das sessões existentes para o navegador."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from threading import Lock
from time import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cliente_mcp import InfraestruturaMCP
from contrato_mcp import DESCRICOES
from escritas import proposta_de_dados
from estado_grafo import ContextoGrafo
from infraestrutura_real import InfraestruturaReal
from sessoes import ErroSessao, SessaoGrafo, consultar_thread
from simulador import InfraestruturaSimulada
from tools import ExecutorFerramentas

FONTES = {"local": InfraestruturaReal, "mcp": InfraestruturaMCP}


class Configuracao(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    modo: Literal["n1", "n2", "auto"]
    ambiente: Literal["simulado", "real"] | None = None
    cenario: str | None = Field(None, pattern=r"^CEN-[0-9]{3}$")
    transporte: Literal["local", "mcp"] = "local"

    @model_validator(mode="after")
    def validar(self):
        if (self.modo == "n1" and self.ambiente) or (self.modo == "n2" and not self.ambiente):
            raise ValueError("Combinação de modo e ambiente inválida.")
        if self.transporte == "mcp" and self.ambiente != "real":
            raise ValueError("MCP exige laboratório real.")
        if bool(self.cenario) != (self.ambiente == "simulado"):
            raise ValueError("Informe o cenário apenas para o simulador.")
        return self

    @property
    def fonte(self):
        return FONTES[self.transporte].id if self.ambiente == "real" else self.cenario


def transporte(fonte, ferramenta):
    if fonte == InfraestruturaMCP.id and ferramenta in (*DESCRICOES, "consultar_dependencias"):
        return "mcp"
    if fonte and fonte.startswith("CEN-"):
        return "simulado"
    return "local"


def _turno(snapshot):
    dados = snapshot.values
    chamadas = [{k: c[k] for k in ("ferramenta", "origem", "ok", "codigo", "duracao_ms")}
                for c in dados.get("chamadas", [])]
    fim = snapshot.created_at
    if snapshot.next:
        duracao = time() - dados["inicio"]
    else:
        duracao = datetime.fromisoformat(fim).timestamp() - dados["inicio"]
    return {
        "id": dados["solicitacao_id"], "relato": dados["relato"],
        "rota": dados.get("rota"), "resposta": dados.get("resposta"),
        "diagnostico": dados.get("diagnostico"), "chamadas": chamadas,
        "falhas": dados.get("falhas", []), "duracao_ms": round(max(0, duracao) * 1000, 2),
        "momento": fim,
    }


def _historico(sessao):
    # Cada nó grava um checkpoint. A primeira ocorrência de cada solicitação é a mais recente.
    turnos = {}
    for snapshot in sessao.grafo.get_state_history(sessao.config):
        chave = snapshot.values.get("solicitacao_id")
        if chave and chave not in turnos:
            turnos[chave] = _turno(snapshot)
    return list(reversed(turnos.values()))


class Atendimento:
    def __init__(self, banco, usuario, cliente=None, embeddings=None):
        self.banco = banco
        self.usuario = usuario
        self.cliente = cliente
        self.embeddings = embeddings
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="resolveai")
        self.lock = Lock()
        self.ativos = {}

    def executor(self, fonte=None):
        real = next((classe for classe in FONTES.values() if classe.id == fonte), None)
        return ExecutorFerramentas(
            self.banco, self.usuario, provedor_embeddings=self.embeddings,
            simulador=InfraestruturaSimulada.carregar(fonte) if fonte and not real else None,
            infraestrutura_real=real() if real else None,
        )

    def sessao(self, modo, fonte, thread=None):
        n1 = self.executor() if modo != "n2" else None
        n2 = self.executor(fonte) if fonte else None
        return SessaoGrafo(ContextoGrafo(n1, n2, self.cliente), modo, thread_id=thread)

    def abrir(self, thread):
        registro = consultar_thread(self.banco, self.usuario.usuario, thread)
        return self.sessao(registro["modo"], registro["fonte"], thread)

    def listar(self):
        with self.banco.transacao() as conexao:
            linhas = conexao.execute("""
                SELECT t.id, t.modo, t.fonte, t.criado_em, max(s.criado_em) AS ultima
                FROM threads_grafo t LEFT JOIN solicitacoes_grafo s ON t.id = s.thread_id
                WHERE t.usuario = ? GROUP BY t.id ORDER BY coalesce(ultima, t.criado_em) DESC, t.rowid DESC
            """, (self.usuario.usuario,)).fetchall()
        return [dict(linha) for linha in linhas]

    def detalhes(self, thread):
        with self.abrir(thread) as sessao:
            with self.lock:
                tarefa = self.ativos.get(thread)
            processando = bool(tarefa and not tarefa.done())
            estado = sessao.estado()
            pendencia = None
            if estado.interrupts:
                dados = estado.interrupts[0].value
                proposta = proposta_de_dados(dados["proposta"])
                pendencia = {
                    "operacao_id": dados["operacao_id"], "ferramenta": proposta.ferramenta,
                    "argumentos": dict(proposta.preparacao.argumentos),
                    "relacionados": [asdict(c) for c in proposta.preparacao.relacionados],
                    "permitida": proposta.contexto == self.usuario and self.usuario.permite("escrita"),
                }
            return {
                "id": thread, "modo": sessao.modo, "fonte": sessao.fonte, "turnos": _historico(sessao),
                "pendencia": pendencia, "processando": processando,
                "interrompida": bool(estado.next and not pendencia and not processando),
                "falhou": bool(tarefa and not processando and tarefa.exception()),
            }

    def iniciar(self, thread, acao, *argumentos):
        sessao = self.abrir(thread)
        with self.lock:
            ativa = self.ativos.get(thread)
            if ativa and not ativa.done():
                raise ErroSessao("A sessão já está em execução.")
            with sessao:
                estado = sessao.estado()
                if acao == "nova_solicitacao" and estado.next:
                    raise ErroSessao("Conclua a solicitação pendente antes de enviar outra.")
                if acao == "retomar":
                    pendente = sessao.pendencia()
                    if not pendente or pendente["operacao_id"] != argumentos[0]:
                        raise ErroSessao("A decisão não corresponde à operação pendente.")
                    if not self.usuario.permite("escrita") or proposta_de_dados(pendente["proposta"]).contexto != self.usuario:
                        raise PermissionError
                if acao == "continuar" and (not estado.next or estado.interrupts):
                    raise ErroSessao("Não há uma execução interrompida para retomar.")

            def executar():
                with sessao:
                    getattr(sessao, acao)(*argumentos)

            self.ativos = {k: v for k, v in self.ativos.items() if not v.done() or v.exception()}
            self.ativos[thread] = self.pool.submit(executar)

    def investigacoes(self):
        itens = []
        for registro in self.listar():
            if registro["modo"] == "n1":
                continue
            with self.abrir(registro["id"]) as sessao:
                for turno in _historico(sessao):
                    if turno["diagnostico"] and turno["resposta"]:
                        itens.append({**turno, "thread": sessao.thread_id, "fonte": sessao.fonte})
        return sorted(itens, key=lambda item: item["momento"], reverse=True)
