# ADR-004 — Regras de projeto, roteamento incompleto e exploração do GA

Status: **aceito** (extensão do ADR-003; interfaces novas, nenhuma removida).

## Regras (engine/rules.py)
- Larguras de trabalho: **potência 1,0 mm; demais redes 0,3 mm** (decisão do usuário). Redes de plano (GND) só têm
  um stub curto até a via, com a largura da classe padrão (`Rules.net_width`).
- Folga 0,2 mm (por classe; maior folga entre duas classes por `pair_clearance`, p.ex. alta tensão), via 0,6/0,3 mm
  (anel mín. 0,1), borda 0,5 mm, furo-furo 0,25 mm, margem de courtyard 0,15 mm e folga mínima entre courtyards
  0,2 mm (componentes não ficam colados), keepouts em `Board.blocked`. Valores iniciais vêm do Fenolite.
- **Grade do roteador: 0,25 mm, imutável** (parte da simulação). Larguras/folgas são tratadas com aritmética
  inteira em nm sobre retângulos de cobre: a folga é exata, a grade só decide onde ficam os centros. A largura de
  0,3 mm é a real (não arredondada para 2 células).
- O DRC (`engine/drc.py`) é independente do roteador (geometria exata, sem grade). A melhor solução do GA tem de
  passar nele (teste).

## Fenolite (engine/fenolite_io.py)
Só como processo externo (`PCBOPT_FENOLITE` ou `PCBOPT_FENOLITE_SRC`), `--dry-run` e depois `--confirm --plan`.
Lemos `.kicad_pcb`, `.kicad_pro`, `.kicad_dru` com leitor próprio. Otimizáveis: SMD no TOP, destravados, rotação
múltipla de 90°; o resto vira obstáculo fixo. Perdas e divergências viram avisos (ex.: 1,0 mm acima do máximo
0,5 mm do `.kicad_dru`). A saída reescreve posições, roteamento e contorno num novo `.kicad_pcb`.

## GA (engine/ga.py)
- `mode="penalized"`: indivíduo com roteamento incompleto compete com objetivos penalizados
  (área·(1+α·pinos_abertos/total); comprimento + β·Manhattan não roteado); só soluções completas entram no
  arquivo/HV. `mode="deb"` mantém o feasível-primeiro anterior.
- Resgate: para `rescue_k` indivíduos por geração, escolhidos pela métrica de eficiência
  `(1 − abertos/total) / (área/piso)` (só com ≤ 35 % abertos), afasta os componentes (+7 % por passo, até 5 passos,
  último passo com nova rodada de ordem das redes) até rotear. Conta no orçamento de avaliações.
- Diversidade: ilhas com σ e `p_attract` distintos + migração, reinício parcial por estagnação, mutação adaptativa.
