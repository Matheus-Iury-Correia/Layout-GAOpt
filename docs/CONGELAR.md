# Congelar componentes (travar posição) — uso e efeito na convergência

## Como usar
- **Tabela de netlist**: marque "travar" no componente (a posição atual do rascunho é a fixada) e escreva o motivo (até 300 caracteres; só documentação, fora do hash).
- **Painel Layout (rascunho)**: arraste a peça (snap 0,05 mm), **R** gira, **L** trava/destrava a peça selecionada na posição atual.
- **Cenário**: `netlist: {place: [...], lock: [...], notes: {ref: motivo}}`. Ordem de aplicação: remove, add, connect, unlock, place, lock. Peça travada nunca se move (R-06) e não é variável do GA.
- Os comentários aparecem na tabela, no esquemático (dica ao passar o mouse) e no relatório (`netlist_report.frozen`).

## Congelar ajuda a convergir? (experimento T-044)
`python tools/congelar_exp.py run --seeds 4 --evals 600` — halfbridge, 4 sementes, 600 avaliações, `GAConfig.recommended`, mesmo ponto de referência (placa livre).
Cenários: livre; F1c/F1e = Q1 travado (centro / perto do canto); F2c/F2e = Q1 e Q2 lado a lado, mesma rotação, folga de courtyard 1,5 mm (centro / canto).

| cenário | HV médio | melhor área mm² | % viáveis | vias | comprimento |
|---|---|---|---|---|---|
| livre | 0,508 | 234,1 | 80 | 13,5 | 63 |
| 1 chave, centro | 0,505 | 239,8 | 96 | 15,8 | 76 |
| 1 chave, canto | 0,459 | 257,1 | 93 | 17,3 | 87 |
| 2 chaves, centro | 0,477 | 253,5 | 95 | 15,5 | 103 |
| 2 chaves, canto | 0,413 | 253,7 | 87 | 19,8 | 123 |

Desvio-padrão do HV entre sementes ≈ 0,01.

**Conclusão (n=4, posições arbitrárias):**
1. Congelar **não melhora a qualidade** com o mesmo orçamento: o espaço de busca menor não compensa a restrição. Com 1 chave no centro o efeito é neutro (HV −0,003, dentro do ruído; área +2%); com 2 chaves cai ~6% de HV e +8% de área; perto do canto é pior (até −19% de HV).
2. Congelar **aumenta a fração de soluções viáveis** (≈80% → 87–96%): há menos peças para encaixar no roteamento.
3. Use para **restrições reais** (furo, conector, dissipador), não como atalho. Se a posição vier de um bom layout anterior, o efeito esperado é melhor — **não testado** aqui.
Limitações: uma placa, n=4, posições escolhidas à mão, sem teste com posição "informada". Reprodutível com o script (retomável, `experiments/congelar_halfbridge.json`).
