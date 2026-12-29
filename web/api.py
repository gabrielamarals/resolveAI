"""API do ResolveAI. O navegador nunca escolhe a identidade ou o perfil."""
from contextlib import asynccontextmanager
from getpass import getuser
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from autorizacao import ContextoUsuario, PERMISSOES
from database import BancoDados
from sessoes import ErroSessao
from simulador import catalogo_cenarios

from . import observabilidade
from .atendimento import Atendimento, Configuracao
from .avaliacoes import relatorios


class Mensagem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    relato: str = Field(min_length=1, max_length=4000)


class Decisao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operacao_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    aprovado: StrictBool


class TesteFerramenta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config: Configuracao
    nome: str = Field(min_length=1, max_length=100)
    argumentos: dict


def criar_app(*, banco=None, usuario=None, cliente=None, embeddings=None):
    banco = banco or BancoDados()
    usuario = usuario or ContextoUsuario(getuser(), "consulta")
    if not usuario.usuario.strip() or usuario.perfil not in PERMISSOES:
        raise ValueError("Perfil local inválido.")
    atendimento = Atendimento(banco, usuario, cliente, embeddings)

    @asynccontextmanager
    async def lifespan(app):
        banco.inicializar()
        try:
            yield
        finally:
            atendimento.pool.shutdown(wait=True)

    app = FastAPI(title="ResolveAI", version="0.8", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def proteger(request: Request, call_next):
        origem = request.headers.get("origin")
        if origem and origem != f"{request.url.scheme}://{request.headers.get('host')}":
            return JSONResponse({"detail": "Origem não permitida."}, 403)
        if request.method == "POST" and request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "Use JSON."}, 415)
        resposta = await call_next(request)
        resposta.headers["Cache-Control"] = "no-store"
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        resposta.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return resposta

    @app.exception_handler(RequestValidationError)
    async def invalidos(request, erro):
        return JSONResponse({"detail": "Verifique os campos e a configuração enviada."}, 422)

    @app.exception_handler(ErroSessao)
    async def conflito(request, erro):
        return JSONResponse({"detail": str(erro)}, 409)

    @app.exception_handler(PermissionError)
    async def proibido(request, erro):
        return JSONResponse({"detail": "O perfil do servidor não autoriza esta operação."}, 403)

    @app.exception_handler(sqlite3.Error)
    async def falha_banco(request, erro):
        return JSONResponse({"detail": "Banco ou checkpoints indisponíveis. Tente novamente."}, 503)

    @app.exception_handler(ValueError)
    async def invalido(request, erro):
        return JSONResponse({"detail": "Configuração ou cenário inválido."}, 422)

    @app.get("/api/config")
    def config():
        return {"perfil": usuario.perfil, "cenarios": catalogo_cenarios(), "escrita": usuario.permite("escrita")}

    @app.get("/api/conexoes")
    def conexoes():
        return observabilidade.conexoes()

    @app.get("/api/monitoramento")
    def monitoramento():
        return observabilidade.monitoramento()

    @app.get("/api/overview")
    def overview():
        return observabilidade.overview(atendimento)

    @app.get("/api/sessoes")
    def sessoes():
        return atendimento.listar()

    @app.post("/api/sessoes", status_code=201)
    def criar(dados: Configuracao):
        sessao = atendimento.sessao(dados.modo, dados.fonte)
        return {"id": sessao.thread_id}

    @app.get("/api/sessoes/{thread}")
    def detalhes(thread: str):
        return atendimento.detalhes(thread)

    @app.post("/api/sessoes/{thread}/mensagens", status_code=202)
    def mensagem(thread: str, dados: Mensagem):
        atendimento.iniciar(thread, "nova_solicitacao", dados.relato)
        return {"processando": True}

    @app.post("/api/sessoes/{thread}/decisao", status_code=202)
    def decidir(thread: str, dados: Decisao):
        atendimento.iniciar(thread, "retomar", dados.operacao_id, dados.aprovado)
        return {"processando": True}

    @app.post("/api/sessoes/{thread}/continuar", status_code=202)
    def continuar(thread: str):
        atendimento.iniciar(thread, "continuar")
        return {"processando": True}

    @app.get("/api/investigacoes")
    def investigacoes():
        return atendimento.investigacoes()

    @app.post("/api/ferramentas")
    def ferramentas(dados: Configuracao):
        return observabilidade.catalogo(atendimento, dados)

    @app.post("/api/ferramentas/testar")
    def testar(dados: TesteFerramenta):
        executor = atendimento.executor(dados.config.fonte)
        ferramenta = executor.ferramentas.get(dados.nome)
        if ferramenta and ferramenta.permissao != "leitura":
            raise PermissionError
        resultado = executor.executar(dados.nome, dados.argumentos)
        if not resultado["ok"]:
            codigo = resultado["codigo"]
            status = 403 if codigo == "sem_permissao" else 503 if codigo in {
                "monitoramento_indisponivel", "monitoramento_invalido", "erro_banco",
                "erro_auditoria", "embeddings_indisponiveis", "modelo_embeddings_ausente",
            } else 422
            raise HTTPException(status, resultado["erro"])
        return resultado

    @app.get("/api/auditoria")
    def auditoria(ferramenta: str = "", evento: str = "", solicitacao: str = "",
                  transporte: Literal["", "local", "mcp", "simulado"] = "",
                  pagina: int = Query(1, ge=1, le=100000), limite: int = Query(30, ge=1, le=100)):
        return observabilidade.auditoria(atendimento, ferramenta, evento, solicitacao, transporte, limite, pagina)

    @app.get("/api/avaliacoes")
    def avaliacoes():
        return relatorios()

    app.mount("/", StaticFiles(directory=Path(__file__).with_name("static"), html=True))
    return app
