# Esquemático conectado (geometria automática)

`app/schematic.py` gera a geometria; `POST /api/netlist/schematic` (corpo `{board, scenario, options?}`, igual ao `/api/setup/preview`) a devolve. É só visualização: não altera cenário, netlist nem otimizador.

## Formato (`unit: "10mil"`, `grid: 10`, y para baixo, inteiros)
- `symbols`: `{ref, kind, x, y, rot, mirror, w, h, pins:[{role, pad, x, y, side}]}`; `x,y` é o canto superior esquerdo (múltiplo de 10); pinos já em coordenadas absolutas; `rot` é sempre 0 e `mirror` sempre falso nesta versão (campos reservados).
- `wires`: `{net, pts:[[x,y],…]}` polilinhas ortogonais. Cada pino ligado tem um cotoco de 20 u; depois vem o fio da rede, se couber.
- `junctions`: `{net, x, y}` ponto onde a rede se divide (T).
- `labels`: `{net, x, y, kind:"net"|"power", symbol, dir}`; `power` = porta VCC (barra, `power_vcc`) ou GND (`power_gnd`), desenhada acima/abaixo; `net` = rótulo de rede (`netlabel`).
- `bounds`: `[x0,y0,x1,y1]` com margem; `stats`.
- `options.max_direct` (padrão 5): redes com mais pinos usam rótulo.

## Regras do gerador
- Colunas por profundidade de sinal (varredura em largura a partir de conectores e redes de entrada IN/PWM/EN/CLK/…, senão do componente mais conectado); peças só com alimentação vão para uma faixa embaixo; blocos conexos empilhados.
- Gêmeos (`app/magic.py`) ficam adjacentes, na mesma coluna e com o mesmo símbolo/orientação; as três fases do inversor saem como blocos idênticos deslocados só em y.
- Redes GND/plano e de alimentação (VCC, VDD, VIN, VBUS, 12V…) viram portas; redes de 2 pinos tentam fio direto (reta, L, Z); 3 a 5 pinos tentam tronco com junções; senão rótulo nos dois lados.
- Fios de redes diferentes só se cruzam perpendicularmente em pontos internos; nunca tocam ponta, T sem junção nem se sobrepõem; fios nunca atravessam corpos de símbolos.

## Verificação
`connectivity(geo)` reconstrói as redes só do desenho (vértices coincidentes ou junção ligam; cruzar sem junção não liga; rótulos de mesmo nome ligam). `tests/test_schematic.py` exige que a partição de pinos seja idêntica à da netlist (placas halfbridge, inverter, chain6 e os casos com edições de `tests/cases/netlist_basico.json`).

## Limitações conhecidas
- Sem rotação/espelho; pinos de topo/base saem só com cotoco vertical.
- Cores, textos de designador/valor e junções clássicas do Altium ficam para o renderizador (T-064).
- Redes de sinal com muitos pinos ou sem caminho livre ficam só com rótulos (legível, porém menos "fiado").
