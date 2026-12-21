# Mapa do projeto (leia isto em vez de varrer o repositório)

- Produto: GA (NSGA-II) que compacta PCB SMD TOP e refaz o roteamento; local, Python+numpy. `engine/` (modelo, roteador grid 0.25 mm, DRC, GA), `app/` (servidor stdlib, netlist, magic, símbolos), `web/` (UI ES-modules).
- Regras fixas: R-01 grade 0.25 mm; R-02 sem C/C++; R-03 offline; R-04 Fenolite só externo; R-05 larguras 1.0/0.3 mm, plano GND; R-06 travados não mexem. Netlist do **engine** nunca muda (edição de netlist só em `app/netlist.py`, R-11).
- Ponto de entrada de dados: `engine/model.py` (Board, Layout, nm inteiros), `engine/rules.py` (Rules), `engine/ga.py` (`run`, `GAConfig`).
- Decisões: `memory/DECISOES.md` (tabela; use `tools/registro.py buscar`), ADRs em `memory/adr/`, glossário `memory/GLOSSARIO.md`.
- Tarefas: `tasks/T-xxx.yaml`; atas `memory/atas/`; pesquisa `docs/pesquisa/` (Digests via `tools/memo.py`).
- Verificação: `python tools/verify.py --task T-xxx`; testes `python -m pytest tests -q` (~4 min; use `-k`).
- Interface/uso: `docs/INTERFACE.md`, `docs/TUTORIAL_RAPIDO.md`; bugs `docs/BUGS.md`; testes por estado `docs/TESTES_AUTOMATICOS.md`.
- `RESULT_COMPAT` em `engine/__init__.py`: aumentar se operador/semente/roteador/regra mudar resultados.
