# Plano: regras de fabricação (DFM) e editor de netlist/esquemático

## Medição inicial (via em pad)
Soluções do GA (halfbridge e inverter, 30 s cada): **86 % (57/66) e 62 % (255/414) das vias tocam um pad TOP**, todas da mesma rede
(por isso o DRC não acusa). Causa: o roteador permite via sobre célula de pad da própria rede (típico: pino de GND → plano).

## Regras candidatas (fontes: Altium "Manufacturing Rule Types", Altium DFM guides)
| ID | Regra | Valor padrão sugerido | Faz sentido? | Custo |
|----|-------|-----------------------|--------------|-------|
| M-01 | Via sob/sobre pad SMD proibida (borda da via a ≥ X do pad; "Vias under SMD") | proibir, folga 0,1 mm; opção "permitir tampada/preenchida" | **Sim, prioridade 1** | roteador: bloquear via em células de pad e folga; DRC: nova violação `via_in_pad` |
| M-02 | Anel anular mínimo | 0,13 mm (já parcial) | Sim (já existe) | revisar |
| M-03 | Sliver mínimo de máscara entre aberturas (expansão de máscara) | 0,1 mm | Sim, afeta passo fino | DRC: aberturas = pad + expansão |
| M-04 | Via a pad: distância da via à abertura de máscara (via tendida/tenting) | ≥ expansão + 0,05 mm | Sim (junto de M-01) | idem |
| M-05 | Distância cobre–borda da placa | 0,3–0,5 mm (já há edge_clearance) | Já existe | — |
| M-06 | Furo–furo | 0,25–0,5 mm | Já existe | — |
| M-07 | Ângulo agudo (acid trap) | ≥ 90° | Atendida pelo 45°/90° | teste |
| M-08 | Antenas (stubs abertos) | ≤ 0,2 mm | Sim, cleanup remove | DRC |
| M-09 | Serigrafia–pad / serigrafia–serigrafia | — | Não (não geramos silk) | — |
| M-10 | Balanço térmico de pad (tombstoning): trilha estreita saindo de pad de 2 terminais, saídas simétricas | — | Talvez (avisar) | aviso |
| M-11 | Razão de aspecto do furo | ≤ 8:1 por espessura | Só com espessura da placa | opcional |
| M-12 | Cobre mínimo ao plano / thermal relief | — | Depende do CAD | fora |

## Status
- **M-01/M-04 implementados** (R-10): via proibida sobre/junto de pad, placeholder 0,1 mm, opção de permitir; 0 violações `via_in_pad` em halfbridge/inverter; `tests/test_dfm.py`.
- Próximos: M-03/M-08 (sliver de máscara, antenas). Editor de netlist e esquemático: feitos (R-11, U-06).

## Ordem de implementação proposta
1. M-01/M-04 (bloqueia o defeito observado) + `via_in_pad` no DRC + parâmetro `via_in_pad: proibir|permitir` na aba Regras (e em `ClassRule`/`Rules`); teste de fuzz e re-medição.
2. M-03 (sliver de máscara), M-08.
3. Editor de netlist (tabela): ver abaixo.
4. Esquemático (visão/edição simples) e reotimização.

## Editor de netlist e esquemático
- Etapa A: tabela editável (componentes: ref, footprint, travado, incluir/excluir da otimização; nets: classe, tensão, pinos). Excluir componente = remove do problema (e nets que ficam com <2 pinos); `netlist_hash` passa a ser por cenário, registrado no setup.
- Etapa B: vista de esquemático gerada da netlist (SVG, símbolos genéricos, sem importar `.kicad_sch`), com seleção cruzada com o layout; adicionar/remover componentes a partir da biblioteca de footprints da placa carregada.
- Saída: nova otimização (nova execução) comparável com a anterior; mudanças de netlist sempre explícitas no cenário (a regra R-06 vale por execução).

## Decisões necessárias
1. Via em pad: proibir sempre, ou permitir como opção (via preenchida/tampada, mais cara)?
2. Qual a folga mínima via–pad e a expansão de máscara do seu fabricante (ou use placeholder 0,1/0,05 mm)?
3. Esquemático: só visualização/edição da netlist, ou importar esquemático do Altium (via Fenolite)?
