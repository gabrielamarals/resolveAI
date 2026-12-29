# ResolveAI 0.8 — Arquitetura web

O painel usa um único processo FastAPI em `127.0.0.1`. A pasta
[`static/`](static/) contém as seis páginas, com navegação por fragmentos
da URL. O navegador envia JSON à mesma origem. A aplicação serve apenas essa
pasta e os endpoints da API. As credenciais do laboratório, os arquivos SQLite
e os relatórios brutos ficam fora dos arquivos públicos.

```mermaid
flowchart LR
    UI[Navegador] --> API[FastAPI]
    CLI[Terminal] --> S[SessaoGrafo]
    API --> S
    S --> G[LangGraph]
    G --> O[Ollama]
    G --> C[(Checkpoints SQLite)]
    G --> E[ExecutorFerramentas]
    API -->|Teste de leitura| E
    E --> D[(Chamados, RAG e auditoria)]
    E --> Sim[Simulador]
    E --> R[InfraestruturaReal]
    E --> M[Cliente MCP]
    M -->|stdio| V[Servidor MCP]
    V --> R
    R --> L[Observador local]
    API -->|Sondas e gráficos| R
    API --> A[Relatórios de avaliação]
```

## Fluxo de uma conversa

1. `POST /api/sessoes` cria uma thread com modo e fonte fixos. A sessão
   usa o mesmo banco e o mesmo identificador de usuário do terminal.
2. `POST /api/sessoes/{id}/mensagens` aceita o relato e devolve HTTP 202.
   O servidor executa o grafo em segundo plano, com até dois trabalhos
   simultâneos e uma solicitação por thread. O bloqueio por arquivo
   existente protege a execução entre processos.
3. Durante o processamento, a página consulta `GET /api/sessoes/{id}`
   a cada 650 ms. O backend lê o checkpoint mais recente de cada solicitação
   e fornece relato, resposta, progresso das ferramentas e diagnóstico.
   A duração inclui o tempo decorrido entre o início e o último checkpoint.
4. O interrupt de escrita expõe a ação, os argumentos e os chamados
   relacionados. `POST /api/sessoes/{id}/decisao` exige o identificador
   da operação e um booleano estrito. O grafo revalida a autorização e
   registra a decisão antes de executar. Uma nova página recupera a pendência.
5. Se o processo cair, `POST /api/sessoes/{id}/continuar` retoma a
   execução interrompida. Uma proposta de escrita continua exigindo decisão
   separada. A idempotência permanece no SQLite operacional.

O histórico usa os checkpoints existentes, inclusive os do terminal. O
navegador não guarda mensagens ou permissões no armazenamento local.
A consulta de histórico percorre os checkpoints da thread. Essa abordagem
favorece o uso local com poucas sessões e pode ficar lenta em bancos grandes.

## Operações e fontes

| Página | Fonte dos dados |
| --- | --- |
| Overview | Cadastro SQLite simulado e sondas reais do laboratório, com gráficos de latência p95 e taxa de HTTP 5xx do ERP |
| AI Workspace | Sessão do LangGraph, com N1, N2 ou roteamento automático |
| Incident Investigator | Diagnóstico validado no checkpoint final, com evidências, hipóteses e fontes RAG |
| Tool Explorer | Catálogo do executor e consultas de leitura validadas e auditadas |
| Audit Log | Eventos por usuário, ferramenta, resultado, transporte e solicitação. Textos livres aparecem como tamanho e hash |
| Evaluation Center | Relatórios reais, simulados e controlados em grupos distintos |

O servidor define o perfil ao iniciar. O navegador só envia a configuração
da sessão, o relato e as decisões. O endpoint de teste recusa ferramentas
de escrita mesmo no perfil operador. A API verifica o host e a origem,
restringe operações POST a JSON e impede o carregamento em frames.
Perfis locais pressupõem confiança no computador e nos processos locais.

O estado MCP indica sucesso na descoberta do catálogo. O observador tem
uma verificação separada. Uma sessão MCP pode estar disponível com o
laboratório desligado. Nos registros de auditoria, o transporte identifica
o caminho de cada ferramenta. O RAG e os chamados do SQLite continuam
locais durante investigações MCP. O servidor MCP mantém uma sessão por
consulta, conforme a V0.7.

Os gráficos mantêm até 40 amostras em memória durante a visita. A API
utiliza as leituras validadas de `InfraestruturaReal`. O valor ausente é
exibido como indisponível. A série não é preenchida com zeros.

### Avaliações

Os arquivos `avaliacao/comparacao_v06.json` e `comparacao_v061.json`
alimentam o comparativo histórico. O ensaio controlado da V0.7 usa
`avaliacao/comparacao_v07_mcp.json` e, quando presente,
`laboratorio/resultados/v07-windows/controle.json`. A taxa desse ensaio
mede pares de transportes com diagnósticos e evidências equivalentes.

As avaliações reais da V0.7 no Windows ficam em
`laboratorio/resultados/v07-windows/{local,mcp}/`. O painel usa o
relatório completo mais recente de cada modo com restauração aprovada.
Os arquivos locais são ignorados pelo Git. Em um clone novo, a comparação
real da V0.7 depende da presença desses arquivos. Resultados ausentes
aparecem como traço. A V0.8 não criou um novo benchmark de IA.

## Testar

No Windows, os testes de navegador usam o Edge instalado, em modo headless.
O Playwright é uma dependência de desenvolvimento. Em outros sistemas,
instale o Chromium com `python -m playwright install chromium` no ambiente
virtual. A variável `RESOLVEAI_BROWSER` permite selecionar outro canal
compatível com o Playwright.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest tests/test_web.py tests/test_web_browser.py -q
```

Os testes usam bases temporárias e modelos simulados. O teste do navegador
sobe uma aplicação local em porta efêmera e testa as seis páginas em larguras
de 320, 390, 768, 1024 e 1440 px. A suíte também confere a recuperação após
recarregar, as permissões, a recusa de operações, a auditoria e o diagnóstico.
## Validação em 29/12/2026

No Windows 11, com Python 3.13.15 e Edge 159.0.4402.78, a suíte da V0.7
aprovou 274 testes. A V0.8 aprovou **291 testes em 59,37 s**, incluindo
14 casos novos de API e 3 de navegador. Houve um aviso de depreciação
do plugin AnyIO nas duas execuções. O `pip check` passou.

Na verificação manual, o painel exibiu o histórico anterior do terminal
e as sondas do ERP e PostgreSQL. A consulta de métricas retornou cinco
indicadores pelo HTTP local e pelo MCP. O navegador exibiu as séries de
latência e erros do Prometheus. Com o observador desligado, o painel
mostrou a falta de amostras.

Em uma base temporária, o Qwen3 4B investigou um relato de falha no ERP
via MCP. A execução de 29,58 s fez oito chamadas, coletou dez evidências
e recuperou três trechos da documentação com EmbeddingGemma. O ERP estava
saudável. O agente refutou duas hipóteses e deixou a causa inconclusiva.
Essa verificação de integração representa uma única execução.
