# Biblioteca de footprints e símbolos

- **Footprints** (`engine/library.py`, 39 entradas, só SMT, TOP): chips 0201–2512 (aliases `R0603`, `C0805`, `L1206`…), diodos SOD/SMA/SMB/SMC, SOT-23/SOT23-BJT (pads B, E, C)/SC70/SOT-23-5/6/SOT-223, **SOP4** (optoacoplador SMD: pino 1 anodo, 2 catodo, 3 emissor, 4 coletor; fileiras a 6,8 mm; traz um **corte** `Footprint.slots` de 1,0 x 5,74 mm entre as fileiras, ver `docs/CUTOUT.md`), DPAK, D2PAK, PowerPAK-SO8, SOIC, TSSOP, MSOP, DFN, QFN, LQFP.
- **Dimensões são nominais (placeholder)**: confirmar com datasheet/IPC-7351 (pesquisas T-035 e T-037) antes de uso real. "0804" foi interpretado como 0805.
- **PTH**: adiado. A biblioteca recusa pads passantes; o formulário só lista SMD.
- **Símbolos** (banco de dados em `data/symbols/<tipo>.json`, 19 tipos: optoacoplador, resistor, capacitor, capacitor polarizado, indutor, diodo, zener, LED, N/P-MOS, NPN/PNP, amp-op, fonte de tensão, portas VCC/GND, rótulo de rede, CI genérico e conector): geometria em unidades de 10 mil (grade do esquemático = 10 u = 100 mil, P-13), pinos na grade de 50 mil, estilos `ansi` (obrigatório) e `iec` (opcional; senão usa ansi). `app/symbols.py` carrega e valida; `web/js/symbols.js` só desenha a partir dos dados (o servidor manda `geom` por componente). CI e conector crescem com o número de pads (`generic`).
- **Valor e MPN** por componente: `netlist.values` e `netlist.mpn` (≤60 caracteres, só apresentação, fora do hash e de `is_empty`), editáveis na tabela.
- `Footprint.slots` (T-066): cortes da placa que acompanham a peça; só o SOP4 tem. Valores nominais, placeholder como os demais.
- Mapeamento pad→papel: por nome quando os papéis existem (G/S/D…), senão por ordem numérica (diodo 1=K; MOSFET 1,2,3=G,S,D; BJT 1,2,3=B,E,C).
- **Como adicionar um símbolo**: um JSON em `data/symbols/` (nome do arquivo = `kind`; campos em `app/symbols.py`) — `tests/test_symbols_db.py` valida sozinho (pinos únicos, dentro da caixa, na grade, papéis coerentes, primitivas conhecidas). Nenhum código novo.
- **Como adicionar um footprint**: nova função geradora em `engine/library.py` + entrada em `entries()` + teste automático (`tests/test_library.py` valida pads únicos e sem sobreposição).
- Futuro (imagens de símbolos, SchLib, 3D): `docs/FUTURO_ESQUEMATICO.md`.
