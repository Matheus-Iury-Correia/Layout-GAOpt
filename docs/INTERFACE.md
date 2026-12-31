# Interface local (web) — MVC

Uso: `python -m app --port 8765` e abrir http://127.0.0.1:8765 (somente 127.0.0.1; nada sai da máquina; sem CDN).

## Arquitetura
| Camada | Onde | Papel |
|---|---|---|
| Modelo | `engine/` | placa, GA, roteador, DRC (inalterado; ganhou os ganchos `should_stop`, `progress` e `GAConfig.recommended()`) |
| Controlador | `app/controller.py`, `app/schema.py` | `RunManager`: cada execução roda em **processo próprio** (fork), fila (1 por vez), parada suave por evento + `terminate` após 20 s, vigia de tempo (`max_seconds`+120 s), parâmetros validados/limitados (parada forçada ≤ 3600 s), persistência em `runs/finished/` |
| Backend HTTP | `app/server.py`, `app/serializers.py`, `app/boards.py` | API JSON + Server-Sent Events, estáticos de `web/`, importação de `.kicad_pcb`, histórico das baterias; rejeita `Host`/`Origin` não locais (CSRF/DNS rebinding) |
| Visão | `web/` (JS puro, ES modules, sem build) | projeto de front-end independente: fala só com a API |

## API
`GET /api/boards|schema|history|runs`, `POST /api/runs`, `GET /api/runs/{id}`, `GET /api/runs/{id}/events` (SSE: snapshot, row, front, status, end), `POST /api/runs/{id}/stop`, `DELETE /api/runs/{id}`, `GET /api/runs/{id}/solutions[/i]`, `GET /api/boards/{id}/initial`, `POST /api/boards/upload?name=x.kicad_pcb`.
O formulário é montado a partir de `/api/schema`: um parâmetro novo no motor só precisa entrar em `app/schema.py`.

## Cenário e setup (painel "Cenário e setup")
Transparência total por cenário: valores globais de regra, classes de rede (largura, folga, via, furo, tensão), regras por par de classes, categoria IPC-2221, atribuição rede→classe, folga efetiva entre classes (calculada, com a origem: classe, par ou IPC), avisos de consistência e de footprint, e todos os parâmetros do GA e do roteador (incluindo trilhas a 45°). Itens fixos aparecem com cadeado (grade 0,25 mm, camadas, plano de GND). Cada execução guarda o cenário completo; a fonte "Execução ativa" mostra em leitura e "Usar como novo cenário" copia para edição. API: `GET /api/boards/{id}/setup`, `POST /api/setup/preview`, `scenario` em `POST /api/runs`.

## Flexibilidade da tela
- Painéis em grade de 12 colunas: arrastar pelo cabeçalho, redimensionar pelo canto, teclado (setas / Shift+setas), maximizar (duplo clique), fechar, **adicionar quantos painéis quiser** (vários gráficos de convergência com métricas distintas, vários Pareto com eixos distintos, vários layouts para comparar “antes × depois” ou duas execuções).
- Disposições prontas (Monitoramento, Comparação, Foco no layout, Dois layouts) + disposição personalizada salva em `localStorage`.
- Gráficos: zoom por roda/seleção, Shift+arrastar = pan, duplo clique = restaurar, legenda liga/desliga, log Y, métricas e eixos escolhíveis, sobreposição de várias execuções e **média histórica** das baterias (`experiments/bateria_*.json`).
- Layout: camadas, vias, pads, courtyard, refs, destaque por rede, pan/zoom; clicar num ponto do Pareto abre a solução no painel de layout.
- Tema claro/escuro (segue o sistema), responsivo (≤ 820 px os painéis empilham), foco visível, rótulos ARIA.

## Limites conhecidos
Sem edição manual do layout; DRC mostrado é o próprio do projeto; importação KiCad usa `engine/fenolite_io` (Altium segue não validado); sem autenticação (uso local de um usuário).

## Netlist, esquemático, seleção cruzada e botão mágico

- **Painel "Netlist e esquemático"** (preset de tela com o mesmo nome): aba *Tabela* (religar pinos, travar, remover, adicionar componente, classe de cada rede) e aba *Esquemático* (clique numa rede/peça para destacar; Shift = multisseleção). A edição fica em `scenario.netlist` e é mostrada com o hash antes→depois (`docs/PLANO_DFM_E_NETLIST.md`).
- **Seleção cruzada**: o que você seleciona na tabela, no esquemático ou no layout fica selecionado nos três; o Layout escurece o resto, destaca as redes da peça e dá zoom quando a seleção não está visível ("seguir seleção"). Clique no layout: pad = peça + rede; área vazia limpa. A lista "Componente" do Layout seleciona por nome.
- **Layout → Solução → "Rascunho (netlist editada)"**: mostra a placa com as suas edições antes de otimizar.
- **✨ Completar simetria**: após cada edição o botão mostra quantas simetrias parecem faltar (ex.: resistor gate‑fonte só no gate de cima; diodo de turn‑off só num lado). Abra, marque e aplique; nada muda sem clique. API: `POST /api/netlist/suggest`. Limites: só propõe quando acha componentes gêmeos com vizinhança de sinal equivalente; redes de sinal sem correspondente não geram sugestão.

## Esquemático conectado (estilo Altium)
O painel de netlist, aba Esquemático, usa por padrão o estilo ANSI (Altium); IEC e Caixas continuam como opções. A geometria vem de `POST /api/netlist/schematic` (ver `docs/ESQUEMATICO.md`) e é desenhada por `web/js/schematic.js` em SVG, com a paleta clássica (fio e texto #000080, corpo #FFFFB0, portas #800000) e versão escura (variáveis `--sch-*` em `web/styles.css`).
- Roda do mouse dá zoom; arrastar o fundo move; **Ajustar vista** volta ao enquadramento; **Exportar SVG** salva um SVG autônomo (paleta clara, sem camada de interação).
- Clique numa rede (fio, rótulo ou porta) destaca a rede e a seleciona também no Layout e na tabela; clique no símbolo seleciona o componente (Shift soma). Passar o mouse mostra footprint, valor, MPN e a rede de cada pino.
- Duplo clique no valor edita `netlist.values`; arrastar de um pino a outro grava `netlist.connect` (o segundo pino passa para a rede do primeiro ou para uma rede nova `N_<ref>_<pad>`). Edições de valor, MPN, símbolo e motivo agora contam como edições pendentes.
- **Gêmeos A/B** marca os componentes gêmeos (mesma cor e letra). **Completar simetria** mostra as peças sugeridas no próprio desenho, tracejadas em rosa; desmarcar a sugestão a remove do desenho.
- A troca de placa no painel de setup agora recarrega o painel de netlist.

## Painel "BOM e circuitos" (T-070)
Importa BOM XLSX (`POST /api/bom/parse`), confere um gathering contra a placa do rascunho (`POST /api/bom/match`, com debounce de 300 ms) e
mostra a tabela de correspondência manual com sugestões. Aplicar escreve valor e MPN no cenário (fora do hash). Exporta a BOM da solução 0 da
execução ativa via `GET /api/runs/<id>/solutions/0/export?format=bom`. Marca `data-busy` na raiz do painel enquanto há requisição ou timer pendente.
Erros (arquivo inválido) aparecem em `role=alert` sem quebrar o painel. Seleção da solução a exportar não existe ainda (usa a 0).
