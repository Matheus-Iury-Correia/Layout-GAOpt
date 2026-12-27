# Corte (slot) como parte do footprint

Um corte é um retângulo de placa removida (rasgo) que **acompanha a peça**: move e gira com ela. Serve, por exemplo, para
alongar o caminho de superfície sob um optoacoplador. Introduzido na T-066.

## Formato
`Footprint.slots: tuple[Rect, ...] = ()` — retângulos em nm, relativos à origem da peça com rotação 0. `engine.model.slot_rects(c, p)`
devolve os cortes já girados (0/90/180/270, mesma transformação de `pad_rect`) e deslocados, normalizados. Sem cortes nada muda
(`netlist_hash`, JSON e resultados do GA são idênticos aos de antes; `RESULT_COMPAT` não mudou).
`validate_board` recusa corte que intersecte um pad da própria peça.

## O que cada parte faz
- **GA** (`engine/ga.py`): o courtyard de qualquer outra peça não pode intersectar o corte; o corte deve ficar dentro de `board.region`.
  Entra na legalização, na compactação e na contagem de conflitos. Não há novo objetivo.
- **Roteador** (`engine/router.py`): bloqueia cobre em todas as camadas a `edge_clearance` + raio da trilha (ou da via) do corte.
- **DRC** (`engine/drc.py`): `slot_component` (courtyard alheio sobre o corte), `slot_copper` (trilha, via ou pad de outra peça a menos
  de `edge_clearance`), `slot_region` (corte fora da região).
- **Interface**: `layout_json` traz `slots` em cada componente; o painel Layout desenha o corte hachurado (legenda “corte”).
- **Exportação**: `write_kicad_pcb(..., slots=[Rect...])` escreve 4 `gr_line` por corte em Edge.Cuts, depois do contorno, com Y invertido.

## Limitações
- Só camada TOP (peça em BOTTOM ignora o corte) e só retângulos.
- Não há isenção de regras para pads vizinhos ao corte: o DRC continua medindo folga em linha reta. **Creepage** (caminho pela
  superfície contornando o corte) NÃO é calculado (decisão R-14).
- `app/server.py` ainda não passa os cortes ao exportar; a função e o teste existem.
