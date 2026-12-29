# ResolveAI V0.7 — Relatório técnico da integração MCP

## Escopo e metodologia

Base de código: commit `acf76992c39ca06fdac84c314a5365363349e56c` (V0.6.1).
Antes da implementação, a suíte foi executada com as dependências do projeto:
**251 testes aprovados**, sem falhas. Após a integração: **274 aprovados**
(23 novos), sem falhas. Uma advertência de depreciação do plugin AnyIO/pytest
foi observada nas duas versões. O ambiente de testes Linux não possui Docker
ou Ollama em execução; a suíte não necessita desses serviços.

O benchmark `avaliacao_mcp.py` executa duas investigações completas para
cada uma das quatro condições, com a mesma amostra HTTP obtida de uma
fixture em loopback, modelo/embeddings fixos, bancos temporários e o mesmo
grafo. O comparador direto usa o adaptador HTTP preservado da V0.6.1 no
grafo atual (refatoração da consulta de dependências, sem alteração do seu
contrato). No MCP, cada consulta usa um subprocesso real do SDK Python,
initialize/list_tools/call_tool e a implementação real do servidor. Somente
a fonte HTTP e a inferência são controladas. A latência é o tempo total
da investigação, incluindo ferramentas e checkpoints, não tempo puro de RPC.

Critérios: classificação/causa/impacto esperados, paridade de evidências
(incluindo valores; exclui-se o horário de geração da aresta de topologia),
fundamentação das causas por status, log e métrica, recuperação RAG, ausência
de falhas e respeito aos limites do grafo.

## Resultados medidos

| Caso | HTTP direto (ms) | MCP (ms) | Diagnóstico esperado e obtido |
| --- | ---: | ---: | --- |
| Normal | 57,18 | 1.925,82 | Inconclusivo, sem causa confirmada |
| Banco indisponível | 46,38 | 2.480,28 | banco_erp_indisponivel |
| Latência | 36,85 | 1.715,00 | processamento_lento_erp |
| Erro HTTP | 36,35 | 1.595,77 | erro_http_erp |
| Média | 44,19 | 1.929,22 | 4/4 em ambos os transportes |

Diferença média: aproximadamente 1,89 s, dominada pelo custo de inicialização
e descoberta do subprocesso a cada chamada. O teste é pequeno, uma repetição
por caso, e não sustenta estimativas de p95, capacidade de produção ou
comparação direta com os tempos Ollama/Docker históricos da V0.6.1.
O relatório completo, com chamadas, evidências e auditoria, está em
[`comparacao_v07_mcp.json`](comparacao_v07_mcp.json).

## Demonstração: banco indisponível

1. O modelo fixo pede status do ERP: a observação contém HTTP 503.
2. A consulta de dependências obtém os estados por MCP: banco indisponível
   e ERP instável.
3. A coleta pede logs e métricas de ambos os serviços. O evento
   DB_OPERATION_FAILED e a métrica sonda_postgres_up = 0 são associados
   ao status atual indisponível.
4. Recupera documentação revisada e consulta os chamados locais.
5. O validador confirma `banco_erp_indisponivel`, com ambos os serviços
   afetados. As oito chamadas são auditadas com fonte `LAB-REAL-MCP`.
   A auditoria inclui evidências e duração; nenhuma escrita foi proposta.

A classe MCP não possui caminho alternativo de consulta HTTP direta.
A descoberta exige exatamente as três ferramentas, esquemas esperados,
declarações de leitura e servidor identificado. Argumentos e respostas
são validados, e falhas não ingressam na coleta como evidências. O código
reutiliza o limite temporal do grafo e usa cancelamento AnyIO para o
encerramento do subprocesso inclusive em caso de servidor travado.

## Validação no Windows com Docker e Ollama

Em 28/12/2026, a revisão `5cf65de` foi validada no Windows 11 com Python
3.13.15, MCP 1.29.0, Docker Engine 29.10.2 e Ollama local usando
`qwen3:4b` e `embeddinggemma:latest`. O `pip check` passou e o pytest
aprovou 274 testes em 43,38 s, com um aviso de depreciação do plugin AnyIO.

O cliente descobriu as três ferramentas MCP de leitura e consultou status,
logs e métricas reais do ERP. No ensaio controlado com `avaliacao_mcp.py`,
os quatro diagnósticos e as evidências coincidiram. A duração média por
investigação foi de 299,21 ms via HTTP e 9.238,23 ms via MCP.

### Laboratório real

O avaliador executou cada cenário uma vez por transporte, com o mesmo
relato e bancos SQLite temporários. O agente consultou chamados e RAG.
A avaliação verificou causa, impacto, evidências, limites e telemetria do
observador, dos logs do ERP e do Prometheus.

| Cenário | Resultado nos dois modos | HTTP local (s) | MCP (s) | Chamadas por modo |
| --- | --- | ---: | ---: | ---: |
| Normal | Inconclusivo, sem causa confirmada | 65,58 | 23,48 | 8 |
| Banco indisponível | `banco_erp_indisponivel` | 14,61 | 24,82 | 8 |
| Latência | `processamento_lento_erp` | 12,46 | 18,12 | 6 |
| Erro HTTP 500 | `erro_http_erp` | 17,49 | 25,59 | 6 |
| Média dos quatro casos | 4/4 acertos por modo | 27,53 | 23,00 | 7 |
| Média dos três incidentes | 3/3 acertos por modo | 14,85 | 22,84 | — |

Cada modo completou 28 chamadas de ferramentas com sucesso, sem falsas
confirmações. No MCP, o validador descartou duas hipóteses com referências
ausentes nas observações, nos casos de banco e erro HTTP. O avaliador
registrou duas ocorrências de `referencias_propostas_invalidas`. As regras
confirmaram as causas com evidências válidas. A reavaliação da mesma coleta
sem a síntese do modelo manteve causa e impacto nos oito casos.

O primeiro caso HTTP incluiu o carregamento do Qwen3. A média geral inclui
esse custo. Nos três incidentes seguintes, o MCP levou em média 7,99 s a
mais. Nas 18 chamadas de monitoramento por modo, incluindo dependências,
a média por chamada foi de 323 ms no HTTP e 1.797 ms no MCP. O cliente MCP
inicia um subprocesso e descobre as ferramentas a cada consulta. A amostra
é pequena e o estado inicial do modelo variou entre os modos.

Uma atualização do aplicativo interrompeu a primeira execução MCP durante
a indisponibilidade do banco. O PostgreSQL foi restaurado manualmente pelo
comando `python -m laboratorio.operar restaurar`. A repetição completa é
a que consta na tabela. Ambos os modos restauraram o ERP com HTTP 200 e
o banco disponível. O teste independente `python -m laboratorio.testar_lab`
também aprovou os quatro cenários e confirmou a restauração.

Arquivos locais em `laboratorio/resultados/` usados para a conferência

- Controle em `v07-windows/controle.json`.
- HTTP em `v07-windows/local/n2-real-20261228-220830-eb817c.json`.
- MCP em `v07-windows/mcp/n2-real-20261228-221403-fe9653.json`.
- Execução parcial excluída das médias em `v07-windows/mcp/n2-real-20261228-221227-79b612.json`.
- Teste independente em `fase1-20261228-221637.json`.

## Limitações da integração

- O servidor stdio é local, acionado pelo processo do ResolveAI. A identidade
  do servidor e os schemas são verificações de contrato, não autenticação
  criptográfica nem garantia da veracidade de um servidor comprometido.
  Não há autorização empresarial por identidade remota. Chamadas de outros
  hosts MCP não passam pelo registro de auditoria do ResolveAI.
- O processo por consulta simplifica o isolamento, mas custa latência; uma
  sessão persistente por investigação é candidato a otimização futura.
  O teste de timeout verifica a rejeição e limpeza em Linux; agendamento do
  sistema operacional e cleanup no Windows podem adicionar variação.
