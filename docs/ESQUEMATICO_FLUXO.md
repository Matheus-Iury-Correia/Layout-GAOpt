# Fluxo de dados do esquemático: revisão crítica (29/dez/2026)

Escopo: para onde vai cada informação que o usuário edita ou vê no esquemático e se ela chega à otimização.

## 1. Mapa

```
painel (web/js/panels/netlist.js)  --scenario.netlist-->  servidor (app/server.py)
  edição: remove, add, connect, lock, unlock, place      --> app/netlist.apply_netlist --> Board (engine)  [entra no hash]
  apresentação: values, mpn, symbols, notes              --> só app/netlist.netlist_json / app/schematic  [fora do hash]
                                                           |
  /api/setup/preview  -> SC.describe  -> netlist_json (tabela)
  /api/netlist/suggest   -> magic.suggest(base, editada) (gêmeos por cor WL)
  /api/netlist/schematic -> schematic.generate -> geometria (símbolos, fios, rótulos) -> web/js/schematic.js
  execução: RunManager.create(scenario) -> _worker -> SC.apply_full -> engine (GA, router, DRC)
```

## 2. O que chega ao motor e o que não chega

| Informação | Onde nasce | Chega ao GA, roteador ou DRC? |
|---|---|---|
| Ligações (connect, add, remove) | cenário | Sim: `Board.nets` e `netlist_hash` |
| Travas (lock/unlock) | cenário | Sim: `Component.fixed` |
| Classe e plano da rede | `Net.cls`, `Net.plane`, `net_classes` | Sim (larguras, folgas, plano) |
| `pair_clearance`, regras | cenário | Sim |
| Corte do footprint (T-066) | `Footprint.slots` | Sim |
| Valor, MPN, nota da trava | cenário (mapas) | Não: só tabela, esquemático e JSON do cenário gravado |
| Símbolo escolhido | cenário (`symbols`) | Não |
| Papel dos pinos (A, K, G, S, D, IN+...) | `data/symbols/*.json` | Não |
| Grupos de gêmeos (`twin_groups`) | `app/magic.py` | Não |
| Tipo de rede por nome (GND, VCC, sinal) | regex em `app/schematic.py` | Não |

## 3. Pontos fracos

1. **Duas fontes de verdade para "o que é terra e alimentação".** O motor usa `Net.plane` e `Net.cls`; o esquemático infere por regex no nome (`_GND`, `_SUPPLY`) e só soma `net.plane`. Em placas com nomes fora do padrão, ou com GND que não é plano (GND_F da UART isolada), o motor e o desenho podem discordar. Nada testa a concordância.
2. **Mistura de dois tipos de dado no mesmo objeto.** `scenario.netlist` guarda edição estrutural (muda o hash) e apresentação (não muda) lado a lado; `is_empty` precisa conhecer a diferença. Quem adicionar uma chave nova precisa lembrar de decidir de que lado ela fica.
3. **Os gêmeos só servem à interface.** `twin_groups` descobre canais simétricos (por cor de vizinhança), mas o GA nunca recebe essa informação. Ele poderia usar para um objetivo ou semente de simetria (posição espelhada, rotas casadas) em meia-ponte, canais gêmeos e UART. Hoje a simetria que o usuário vê no esquemático não é incentivada no layout.
4. **Gêmeos calculados sobre a placa base.** `suggest` e o esquemático usam `twin_groups(board)` da placa sem edição. Se a edição mudar os canais, a marcação de gêmeos fica defasada até a recarga.
5. **Valor e MPN não saem da ferramenta.** Ficam só no JSON do cenário da execução; a exportação `.kicad_pcb` e as soluções não os carregam, e não existe BOM. Para o fluxo ponta a ponta (otimizar, exportar, fabricar), o esquemático gera informação que se perde.
6. **Atualização do painel sem controle de corrida.** Tabela, sugestões e esquemático disparam três requisições (`/setup/preview`, `/netlist/suggest`, `/netlist/schematic`) e cada resposta pode refazer o DOM inteiro. É a causa provável do teste instável (T-068). O servidor recalcula o esquemático sempre que a chave muda; há cache só no cliente (`geoCache`).
7. **Geometria do esquemático é determinística, mas sem identidade estável.** O posicionamento por blocos é recalculado do zero a cada edição; a ordem dos blocos pode mudar com uma edição pequena. O usuário perde a referência visual; não há layout salvo.
8. **Pinos nomeados vs numerados.** O mapeamento de símbolo usa o nome do pad (G, S, D, IN+...) ou a ordem canônica; isso é implícito na biblioteca. Dois footprints iguais com nomes diferentes dão símbolos diferentes. Na T-065 isso exigiu renomear os pads do amp-op.
9. **Creepage e domínios.** A informação "domínio SELV" existe só como combinação de classes com `pair_clearance`; não há objeto "domínio" que o esquemático e o DRC compartilhem (R-14).

## 4. Sugestões (ainda sem tarefa)

- **A.** Um único módulo de semântica de rede (tipo: terra, alimentação, sinal) derivado de `Net.plane`/`cls` com o nome só como fallback, usado pelo motor e pelo esquemático, com teste de concordância nas placas de exemplo.
- **B.** Separar no cenário `netlist.edit` (estrutural) de `netlist.present` (apresentação), mantendo compatibilidade de leitura.
- **C.** Pesquisa e depois tarefa: usar `twin_groups` como entrada do GA (objetivo de simetria opcional, desligado por padrão para manter `RESULT_COMPAT`).
- **D.** Exportar BOM (valor, MPN) junto da solução.
- **E.** Servidor com cache do esquemático por hash de edição e um único endpoint de "visão" que devolva prévia, sugestões e geometria numa só resposta.
