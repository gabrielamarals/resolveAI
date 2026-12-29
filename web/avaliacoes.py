"""Projeções dos relatórios existentes. A ausência de um valor é preservada."""
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _ler(caminho):
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def relatorios(raiz=RAIZ):
    grupos = {}

    def incluir(grupo, versao, transporte, dados, caminho):
        campos = ("total", "acertos", "taxa_acerto_pct", "falsas_confirmacoes", "latencia_media_ms")
        if not isinstance(dados, dict) or not dados.get("total"):
            return
        grupos.setdefault(grupo, []).append({
            "versao": versao, "transporte": transporte, "arquivo": caminho.relative_to(raiz).as_posix(),
            **{campo: dados.get(campo) for campo in campos},
        })

    pasta = raiz / "avaliacao"
    anterior = pasta / "comparacao_v06.json"
    atual = pasta / "comparacao_v061.json"
    v06, v061 = _ler(anterior), _ler(atual)
    for tipo, grupo in (("simulado", "Simulação · cenários padrão"), ("real", "Laboratório real · ERP")):
        transporte = "HTTP local" if tipo == "real" else "Simulador"
        medidas = v06.get(tipo, {}).get("medidas", {})
        for chave, versao in (("v05", "0.5"), ("v06", "0.6")):
            incluir(grupo, versao, transporte, {k: v.get(chave) for k, v in medidas.items()}, anterior)
        incluir(grupo, "0.6.1", transporte, v061.get(tipo, {}).get("v061"), atual)
        if tipo == "real":
            for modo in ("local", "mcp"):
                pasta_real = raiz / "laboratorio/resultados/v07-windows" / modo
                for arquivo in sorted(pasta_real.glob("n2-real-*.json"), reverse=True):
                    rel = _ler(arquivo)
                    if (rel.get("transporte") == modo and rel.get("erro_execucao") is None
                            and (rel.get("restauracao") or {}).get("aprovada")
                            and rel.get("resumo", {}).get("total") == len(rel.get("casos", []))):
                        incluir(grupo, "0.7", "MCP" if modo == "mcp" else transporte, rel["resumo"], arquivo)
                        break
    for chave, versao in (("v06", "0.6"), ("v061", "0.6.1")):
        incluir("Simulação · incidentes inéditos", versao, "Simulador", v061.get("ineditos", {}).get(chave), atual)

    for ambiente, arquivo in (("Linux", pasta / "comparacao_v07_mcp.json"),
                              ("Windows", raiz / "laboratorio/resultados/v07-windows/controle.json")):
        rel = _ler(arquivo)
        if not rel.get("total") or len(rel.get("casos", [])) != rel["total"]:
            continue
        # O comparador registra o acerto conjunto, incluindo a paridade de evidências.
        grupo = f"Ensaio controlado · {ambiente}"
        for modo, transporte in (("local", "HTTP local"), ("mcp", "MCP")):
            incluir(grupo, "0.7", transporte, {
                "total": rel["total"], "latencia_media_ms": rel.get(f"media_{modo}_ms"),
            }, arquivo)
        grupos[grupo][0]["pares"] = rel.get("acertos")
    return grupos
