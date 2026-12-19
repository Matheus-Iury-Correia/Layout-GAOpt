# Roteamento a 45° e regras por tensão

## Decisão (2026-12-18)
Trilhas só a 0°, 45° e 90° (sem arcos). Opção `diag` (`GAConfig.diag`, `route(..., diag=True)`, caixa "Trilhas a 45°" na interface). **Grade 0,25 mm inalterada (R-01).** Desligada = saída idêntica à anterior (24/24 layouts idênticos, trilhas e vias).

## Como funciona
- A*: 4 vizinhos ortogonais (custo 1) + 4 diagonais (custo √2), heurística octil. Passo diagonal só se as **duas células laterais** também estão livres (sem cortar quina). Em modo suave (rip-up) as laterais também recusam cobre alheio.
- Prova de segurança: a máscara de bloqueio é a caixa do obstáculo inflada por `folga + meia largura`. Essa caixa é mais larga que uma célula, então qualquer segmento entre duas células livres com as duas laterais livres não a atravessa.
- Cobre diagonal como obstáculo: cadeia de quadrados (centros e pontos médios) de meia-aresta `g/4 + hw/√2`, que **cobre** a faixa inclinada (a primeira versão usava um quadrado por célula e deixava a borda da faixa descoberta: DRC achou 0,168 mm < 0,200 mm).
- DRC independente com geometria exata: polígono girado da trilha e distância euclidiana polígono–polígono; conectividade por polígono (a caixa envolvente de uma diagonal não prova contato).
- `cleanup`: `_on_seg` exato para diagonais.

## Custo e ganho (mesmos layouts e mesma ordem, rip-up 40; `tools/diag_bench.py`)
| Placa | n | Completos orto→diag | Comprimento | Vias | Trilhas | Tempo/roteamento |
|---|---|---|---|---|---|---|
| meia-ponte | 20 | 20→20 | −10,8 % | +16 % | ×1,7 | ×1,76 |
| inversor | 11 | 8→9 | −6,8 % | +12 % | ×2,6 | ×2,3 |
Violações de DRC: 0 em todos. Aumento de vias não some com `via_cost` maior (12/16/24 ainda ≥ +2 %): vem da geometria (a diagonal bloqueia mais células vizinhas), não do custo.
No GA (meia-ponte, K ± 45°, 6 sementes, 500 aval.): HV 0,546 → 0,558 (4/6 sementes melhores), área 224,5 → 221,4 mm², tempo ×1,9. Ganho pequeno; recomendado ligar quando o comprimento/EMI importa, não por área.

## Bugs que a mudança expôs (todos corrigidos e com teste)
1. **Cobertura da faixa diagonal** (acima): violação de folga 0,168 < 0,200.
2. **Folga entre componentes ignorava a regra de classes** (anterior ao 45°, apareceu no fuzz com folga de alta tensão): `component_gap` era escalar. Agora `Problem.gapm` dá, por par de componentes, `max(component_gap, clearance exigida entre os pads − 2·margem do courtyard)`. Com regras padrão é igual ao anterior.
3. **Busca de ordem ignorava `diag`** no resgate do GA; corrigido (`search_order(..., diag=)`).
4. **JSON com `NaN`** (melhor área sem solução factível) quebrava `GET /api/runs/{id}` no navegador; agora `null`.
5. **Pads de redes diferentes no mesmo footprint** mais próximos que a folga exigida: nem posição nem roteamento resolvem; antes contava como violação do layout e fazia soluções "factíveis" terem DRC ≠ 0. Agora é `footprint_clearance`, reportada à parte (e com aviso antes de rodar).
Fuzz (`tests/test_diag.py` + /tmp/fuzz): 6 sementes × 60 regras aleatórias (folga 0,1–1 mm, largura 0,25–0,5 mm, par de alta tensão até 2 mm, com/sem plano, rip-up, polimento, cleanup): 0 violações em ~700 checagens completas.

## Regras por tensão (placeholder IPC-2221)
`engine/ipc2221.py`: Tabela 6-1 (B1…A8). `ClassRule.voltage` + `Rules.ipc_category`: folga entre duas classes = máx(classe, par, IPC(|ΔV|)). **Placeholder** até haver as regras reais do projeto: não é creepage (IEC 60664-1/62368-1), não considera grupo de material, grau de poluição nem categoria de sobretensão. Dois potenciais altos distintos na mesma classe precisam de `par` explícito.
Fontes: https://docs.rs/crate/pcb-toolkit/latest/source/src/spacing.rs · https://www.ema-eda.com/ema-resources/blog/pcb-clearance-and-creepage-distance-table/ (tabela de creepage dessa página saiu embaralhada na extração, por isso não foi usada).

## Pendente
- Creepage (superfície) e ranhuras; regras com escopo por rede/camada/objeto (Altium) e prioridade; importar regras reais.
- Reduzir o custo do A* diagonal (hoje ×2); suavizar escadas (trilhas ×1,7–2,6).
