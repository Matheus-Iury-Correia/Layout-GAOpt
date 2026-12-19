# pcb-compactor

Ferramenta **local e offline** que reduz a área de PCBs: reposiciona componentes SMD (TOP, rotações 0/90/180/270, peças travadas ficam fixas) e refaz o roteamento (trilhas em 90° ou 45°) com um algoritmo genético multiobjetivo (NSGA-II). A netlist nunca muda.

## Rodar em 3 passos

Requisitos: **Python 3.10+** e **numpy** (nada mais; sem internet em uso).

```bash
git clone https://github.com/Matheus-Iury-Correia/Layout-GAOpt.git
cd Layout-GAOpt
pip install numpy          # ou: pip install -e .
python -m app              # abre o navegador em http://127.0.0.1:8765
```

Opções: `--port 8800` (porta ocupada), `--no-browser` (não abrir o navegador).
Funciona em Linux, macOS e Windows (no Windows o paralelismo usa `spawn`; se travar use `PCBC_MP=spawn`).

## Tutorial (também dentro da interface: botão **? Guia**)

1. **▶ Exemplo rápido** — roda uma placa de demonstração em ~4 s para ver tudo funcionando.
2. **Escolha a placa** no painel *Cenário*: uma de demonstração ou **carregue seu `.kicad_pcb`** (do Altium, via Fenolite).
3. **Regras** (aba *Regras*): larguras (potência 1,0 mm; demais 0,3 mm), folgas, classes de tensão (IPC-2221 como *placeholder*), trilhas 45°. Tudo fica registrado no cenário.
4. **Algoritmo** (aba *Algoritmo*): comece com o preset **Recomendado**; defina o tempo (máx. 1 h) e **Rodar**.
5. **Acompanhe**: *Convergência* (hipervolume sobe), *Pareto* (compromisso HV × área; clique num ponto), *Layout* (visualização).
6. **Exporte** com **⬇ .kicad_pcb** ou **⬇ JSON** e rode o **DRC oficial** da sua ferramenta antes de usar.

Os painéis podem ser arrastados, redimensionados, maximizados e adicionados; o layout é salvo no navegador. Tema claro/escuro na barra superior.

## Limites que você deve conhecer

- Só componentes SMD na camada TOP; número de camadas é fixo por execução (variação à parte: `tools/camadas.py`).
- Grade do roteador fixa em 0,25 mm; DRC é autovalidado — **confirme no CAD**.
- Folgas por tensão usam IPC-2221 como substituto; não é verificação de creepage/IEC 60664.
- Parada automática em no máximo 1 h por execução.

## Problemas comuns

| Sintoma | Solução |
|---|---|
| "A porta N está ocupada" | `python -m app --port 8766` |
| Navegador não abre | abra http://127.0.0.1:8765 manualmente ou use `--no-browser` |
| Exportar .kicad_pcb recusado | só vale para placas importadas de `.kicad_pcb`, não as de demonstração |
| Solução com aviso "⚠ footprint" | pads de redes diferentes no mesmo componente violam a regra escolhida (defeito do footprint, não do layout) |

## Mais informação

`docs/TUTORIAL_RAPIDO.md` · `docs/INTERFACE.md` (painéis e API) · `docs/ROTEAMENTO_45.md` · `docs/DESENVOLVIMENTO.md` (agentes, verificação, experimentos) · `memory/DECISOES.md` (decisões) · testes: `python -m pytest tests -q`.
