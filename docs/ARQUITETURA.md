# Arquitetura da prova de conceito (estado em 2026-12-16)

Ferramenta local e offline que reposiciona componentes SMD (TOP, rotações de 90°) e refaz o roteamento de uma PCB
com um NSGA-II próprio. Unidades: inteiros em nm, Y para cima. Grade do roteador: 0,25 mm (fixa).

## 1. Fluxo geral

```mermaid
flowchart LR
  A["Projeto Altium<br/>.PrjPcb / .PcbDoc"] -->|"processo externo<br/>convert_with_fenolite"| B["Fenolite<br/>Altium → KiCad"]
  B --> C[".kicad_pcb + .kicad_pro + .kicad_dru"]
  C --> D["load_kicad_board<br/>(leitor S-expression próprio)"]
  S["synth.py<br/>halfbridge / chain / inverter35"] --> E
  D --> E["Board + Rules<br/>+ posições iniciais<br/>+ ImportReport"]
  E --> F["ga.run<br/>NSGA-II + ilhas"]
  F --> G["History: arquivo de soluções<br/>factíveis, métricas por geração,<br/>snapshots"]
  G --> H["best_solution"]
  H --> I["drc.check<br/>(independente do roteador)"]
  I --> J["write_kicad_pcb<br/>posições, trilhas, vias, contorno"]
  J --> K[".kicad_pcb otimizado<br/>para revisão"]
  G --> L[("tools/: ablation, camadas,<br/>cache e registro")]
```

## 2. Um indivíduo, do gene ao objetivo

```mermaid
flowchart TD
  I["Ind: pos (n,2) nm · rot (n,) · key (m,)"] --> L["legalize<br/>região, keepouts, folga entre courtyards"]
  L --> CF{"conflicts == 0?"}
  CF -- não --> X["não roteia: todos os pinos abertos<br/>(viol = 1000·conflitos)"]
  CF -- sim --> R["route(board, placements, ordem das redes)"]
  R --> F["_finish: caixa de cobre + borda → área<br/>comprimento · vias · pinos abertos"]
  X --> F
  F --> O{"mode"}
  O -- deb --> D1["f = (área, comprimento, vias)<br/>viol = pinos abertos"]
  O -- penalized --> D2["f = (área·(1+α·aberto),<br/>comprimento + β·não roteado, vias)"]
  D1 --> E["Eval (cache por genes + modo)"]
  D2 --> E
```

## 3. Laço do GA (por geração e por ilha)

```mermaid
flowchart TD
  P0["População inicial<br/>seed_mode: random | mixed<br/>(aleatória · força · prateleiras · perturbação)"] --> EV0["evaluate_many (paralelo)"]
  EV0 --> G{"P.evals < max_evals?"}
  G -- sim --> SEL["pais: aleatórios da ilha<br/>(+ nichos com qd_frac)"]
  SEL --> CX["crossover por peça + mistura das chaves"]
  CX --> MU["mutate: deslocamento σ · rotação · troca de posições ·<br/>chave de rede · attract · compactação global"]
  MU --> LG["legalize"]
  LG --> CP["compact local (compact_frac)"]
  CP --> PX["pré-triagem por proxy (área × HPWL)<br/>oversample ×2"]
  PX --> EV["evaluate_many → route em processos"]
  EV --> RS["resgate (rescue_k, desligado por padrão)"]
  RS --> AR["arquivo de factíveis (não dominados em área × comprimento)"]
  AR --> NS["NSGA-II: domínio de Deb ou penalizado, crowding"]
  NS --> ST{"estagnação?"}
  ST -- sim --> RE["reinício parcial + σ adaptativo"]
  ST -- não --> MG
  RE --> MG["migração entre ilhas (a cada 5 gerações)"]
  MG --> MT["métricas: HV, melhor área, diversidade, cobertura, % factível"]
  MT --> G
  G -- não --> FIM["History + arquivo"]
```

## 4. Roteador (uma chamada de `route`)

```mermaid
flowchart TD
  A["janela = caixa dos courtyards + 2 mm"] --> B["itens de cobre: pads, keepouts"]
  B --> C["para cada rede, na ordem do gene"]
  C --> D["pintar máscaras por camada:<br/>cobre de outras redes expandido por<br/>folga(par de classes) + meia largura"]
  D --> E{"rede de plano (GND)?"}
  E -- sim --> F["A*: do pad até uma célula onde cabe via curta → plano L1"]
  E -- não --> G["Prim: liga o pino mais próximo da árvore<br/>A* multi-fonte, via_cost 8, orçamento max_expand"]
  F --> H["emit: trilhas + vias viram novo cobre"]
  G --> H
  H --> C
  C --> Z["RouteResult: trilhas, vias, pinos abertos,<br/>comprimento, estimativa não roteada"]
  Z --> Q{"abertos e retries > 0?"}
  Q -- sim --> RO["redes que falharam vão para a frente da ordem<br/>e roda de novo"]
  RO --> C
```

## 5. Objetos (o que existe no código)

### engine/model.py
| Objeto | Campos / papel |
|---|---|
| `Rect` | x0,y0,x1,y1 (nm); `inflate`, `intersects` (borda que toca não conta), `union`, `contains`, `gap` (distância euclidiana) |
| `Pad` | nome, `off` (centro no frame do footprint), `size`, `thru` (furo passante: todas as camadas) |
| `Footprint` | nome + pads |
| `Placement` | x, y, rot ∈ {0,90,180,270}, layer (0 TOP, 3 BOTTOM só para peças fixas) |
| `Component` | ref, footprint, `fixed` (None = o GA pode mover) |
| `Net` | nome, classe (`signal`/`power`/nome do Fenolite), pinos (ref, pad), `plane` (GND ao plano L1) |
| `Board` | componentes, redes, `Rules`, `region`, `blocked` (keepouts), `hot_nets`; `movable` |
| `Layout` | placements + trilhas + vias (resultado) |
| funções | `rotate`, `pad_rect`, `pads_bbox`, `courtyard`, `netlist_hash`, `validate_board`, `all_placements`, `pad_net_map`, `mm`/`to_mm` |

### engine/rules.py
`ClassRule(width, clearance, via_dia, via_drill)` e `Rules`: classes, `default_class`, `pair_clearance`, `grid` (250 000 nm),
`min_width`, `edge_clearance` (0,5 mm), `hole_gap` (0,25), `annular_min` (0,1), `courtyard_margin` (0,15),
`component_gap` (0,2), `route_margin` (2 mm), `via_cost` (8), `layers` (0,2,3), `ground_plane` (True).
Padrões: potência 1,0 mm, sinal 0,3 mm, folga 0,2 mm, via 0,6/0,3 mm. Métodos: `rule`, `clearance(a,b)`, `net_width`
(GND em plano usa a largura padrão), `is_plane`, `cells`.

### engine/router.py
`Track(net, layer, a, b, width)`, `Via(net, at, drill, dia)`, `RouteResult` (trilhas, vias, `open_pins`, `total_pins`,
`open_nets`, `length`, `unrouted_est`, `expansions`, `window`; `complete`), `route(board, placements, order, max_expand,
retries)`.

### engine/drc.py
`Violation(kind, detail)` e `check(board, layout, outline)`: courtyards (sobreposição, `component_gap`), região, keepouts,
folga cobre-cobre por camada e par de classes, largura mínima e da classe, anel da via, furo-furo, borda, conectividade.

### engine/ga.py
| Objeto | Papel |
|---|---|
| `GAConfig` | todos os fatores do GA (seção 7) |
| `Ind` | `pos`, `rot`, `key` (prioridade das redes) e o `Eval` mais recente |
| `Eval` | área, comprimento, vias, pinos abertos, `f` (objetivos de seleção), `RouteResult`, conflitos; `feasible` |
| `Problem` | contexto de uma placa: `legalize`, `compact`, `conflicts`, sementes (`random_ind`, `force_ind`, `rows_ind`, `seed_ind`), `descriptor`, `evaluate_many`/`evaluate`, `proxy`, cache e pool |
| NSGA-II | `nds`, `crowding`, `select` (domínio de Deb), `hv2d` |
| operadores | `crossover`, `mutate`, `spread` |
| `History` | linhas por geração, arquivo de factíveis, snapshots (até 6), contagem de resgates e reinícios |
| funções | `run`, `reference_point`, `efficiency`, `best_solution` |

### engine/fenolite_io.py e synth.py
`parse_sexp`, `load_rules` (.kicad_pro/.kicad_dru), `load_kicad_board` → `Imported(board, initial, report, ...)`,
`convert_with_fenolite` (processo externo), `write_kicad_pcb`. `synth`: `make_halfbridge` (10 peças), `make_chain`,
`make_inverter` (35 peças, 88 pinos, 29 redes).

## 6. Saídas do otimizador
- `History.rows[g]`: gen, evals, hv, best_area, feas_frac, diversity, coverage, qd_cells, mean_open, rescues, restarts.
- `History.archive`: soluções factíveis não dominadas (área, comprimento, vias, indivíduo com `Eval`).
- `best_solution` → (indivíduo, Eval, `Layout`, violações do DRC). Meta: lista de violações vazia.
- `History.snapshots`: até 6 melhores ao longo da convergência (gerações 1, 2, 5, 10, 20, 40).
- Arquivos: `.kicad_pcb` reescrito (posições/rotações, trilhas, vias, contorno), JSON de experimentos, cache e registro.

## 7. Fatores que mais importam (o que a medição já mostrou)
| Fator | Padrão | Efeito medido |
|---|---|---|
| `mode="penalized"` | deb | +22 % de diversidade, HV igual (E-01) |
| `islands=3`, `stagnation=4`, `adaptive_sigma` | 1 / 0 / False | HV +3,5 %, diversidade +23 % (E-02) |
| `seed_mode="mixed"` | random | HV +4,8 %, p=0,039 (E-05) |
| `compact_frac=0.7` | 0 | HV +7,6 %, área −7,7 % sobre E-05, p=0,015 (E-07) |
| `rescue_k`, `qd_frac` | 0 | sem ganho de HV (E-03, E-04) |
| `eval_workers=2` | 1 | 1,6× mais rápido, resultado idêntico |
| `Rules.layers`/`ground_plane` | (0,2,3)/True | ver docs/PLANO_ROTEAMENTO_E_CAMADAS.md |
| `component_gap`, larguras, folgas | ver acima | regras mais duras → áreas ~70 % acima do piso |
Configuração recomendada hoje: variante `J_F+compacta70` de `tools/ablation.py`.

## 8. Limitações conhecidas
TOP apenas; roteador guloso (sem rip-up real); sem comprimento casado, par diferencial, térmica, indutância do laço; GND
só como plano ou rede comum; Fenolite Altium→KiCad é experimental e suas placas de exemplo têm 1 peça móvel.
