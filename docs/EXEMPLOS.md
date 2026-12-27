# Placas de exemplo prontas (T-065)

Valores de componentes são **placeholder**; só a topologia importa. Footprints em `engine/library.py` (nominais).

## uart_isolada — UART isolada SELV (16 peças)
Dois caminhos com optoacoplador SOP4 (com corte da placa entre as fileiras, `docs/CUTOUT.md`), filtro RC e BJT na saída.
`TX`/`RX` = pinos do microcontrolador; `TX_ext`/`RX_ext` = linhas do dispositivo externo (conectores).

| Caminho | Ligações |
|---|---|
| Transmissão (MCU → externo) | R1: TX–TX_LED; OK1.1 TX_LED, OK1.2 GND_M, OK1.3 GND_F, OK1.4 TXO; R3: VCC_F–TXO; C1: TXO–GND_F; R4: TXO–BTX; R6: BTX–GND_F; Q1: B=BTX, E=GND_F, C=RX_ext; R5: VCC_F–RX_ext |
| Recepção (externo → MCU) | R7: TX_ext–RX_LED; OK2.1 RX_LED, OK2.2 GND_F, OK2.3 GND_M, OK2.4 RXO; R9: VDD–RXO; C2: RXO–GND_M; R10: RXO–BRX; R12: BRX–GND_M; Q2: B=BRX, E=GND_M, C=RX; R11: VDD–RX |

Domínios: MCU (`mcu`: TX, TX_LED, RX, RXO, BRX, GND_M [plano]; `mcu_pwr`: VDD) e campo (`campo`: TX_ext, RX_LED, RX_ext, TXO, BTX; `campo_pwr`: VCC_F, GND_F). Larguras 0,3 mm (sinal) e 1,0 mm (potência).
**Regra entre domínios (provisória, R-14):** `pair_clearance` = folga em linha reta entre as fileiras de pads do SOP4 (5,2 mm), calculada do footprint.
É proximidade, **não** creepage nem clearance certificados (creepage seguiria o caminho pela superfície, contornando o corte).
**Estado:** o GA atual não consegue legalizar esta placa com essa regra (nenhum sorteio fica legal); os testes de execução estão marcados xfail até a T-067.

## shunt_diferencial — shunt 0R com amp-op diferencial (9 peças)
RSH (2512): pino 1 VBUS, pino 2 LOAD (classe power, `hot_nets`). U1 SOT23-5 com pads nomeados OUT, V-, IN+, IN-, V+.
R1: VBUS–INP; R2: LOAD–INN; R3: INN–OUT; R4: INP–GND; CD: INP–INN; CF: INN–OUT; C2: VCC–GND; U1: OUT, V-=GND, IN+=INP, IN-=INN, V+=VCC. GND é plano.
Testa: rede de potência larga no shunt, pares diferenciais curtos, amp-op e plano de terra.
