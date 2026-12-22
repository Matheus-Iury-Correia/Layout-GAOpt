# Biblioteca de footprints e símbolos

- **Footprints** (`engine/library.py`, 37 entradas, só SMT, TOP): chips 0201–2512 (aliases `R0603`, `C0805`, `L1206`…), diodos SOD/SMA/SMB/SMC, SOT-23/SC70/SOT-23-5/6/SOT-223, DPAK, D2PAK, PowerPAK-SO8, SOIC, TSSOP, MSOP, DFN, QFN, LQFP.
- **Dimensões são nominais (placeholder)**: confirmar com datasheet/IPC-7351 (pesquisas T-035 e T-037) antes de uso real. "0804" foi interpretado como 0805.
- **PTH**: adiado. A biblioteca recusa pads passantes; o formulário só lista SMD.
- **Símbolos** (`app/symbols.py`, `web/js/symbols.js`): resistor, capacitor, indutor, diodo, LED, N/P-MOS, NPN/PNP, CI; estilos caixa/ANSI/IEC; escolha por componente na tabela (`netlist.symbols`, só apresentação).
- **Como adicionar**: nova função geradora em `engine/library.py` + entrada em `entries()` + teste automático (`tests/test_library.py` valida pads únicos e sem sobreposição).
- Futuro (imagens de símbolos, SchLib, 3D): `docs/FUTURO_ESQUEMATICO.md`.
