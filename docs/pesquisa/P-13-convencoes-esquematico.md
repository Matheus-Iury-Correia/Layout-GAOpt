# P-13 — Convenções de esquemático (Altium, ANSI/IEEE, IEC)

## Digest
- Grade de trabalho: 100 mil (2,54 mm); pinos e objetos em 100 mil ou 50 mil; textos em 10 mil. Altium usa 1 unidade de coordenada = 10 mil (guia Octopart e Altium; A/B).
- Comprimento de pino: 100 mil em passivos de 2 terminais; 200 mil em CIs multipino; 300 mil se o número do pino tem 3+ caracteres (Octopart; B). O padrão do Altium é "30" com 20 ou 30 típicos; a página não informa a unidade (se for a unidade de 10 mil, 300 mil; não confirmado; C).
- Passo mínimo entre pinos: 100 mil. Nomes de pinos opostos a ≥200 mil; 1 a 2 posições entre grupos funcionais; ≥2 posições entre alimentação e sinais em CI com mais de 10 pinos.
- Corpos (comprimento × altura, mil): resistor 500×200; capacitor 300×200; indutor 600×100 (ar) / 600×200 (núcleo); diodo 300×200; LED 500×400; NPN/PNP 400×600; fusível 400×200.
- Posição dos textos: designador acima e à esquerda do desenho; nome/valor abaixo e à esquerda. Em passivos de 2 terminais esconder nome e número do pino. Fonte Times New Roman 10.
- Fluxo do sinal: entradas à esquerda, saídas à direita, estágios da esquerda para a direita; positivo em cima, terra embaixo, negativo abaixo do terra (TU Delft; B).
- Pinos de CI: entradas à esquerda, saídas à direita, alimentação no alto à esquerda, terra embaixo à direita; regulador: entrada à esquerda, saída à direita, terra embaixo. Amp-op: entradas à esquerda, saída à direita.
- Passivos sempre na horizontal ou vertical; designador na mesma posição relativa em todos os componentes (ex.: sempre acima dos resistores); rótulos não devem esconder a topologia.
- Ligações: ponto (junção) marca conexão intencional; fios que se cruzam sem ponto não se ligam; minimizar cruzamentos (reroteiar, duas junções em T ou rótulo). Rótulos de rede iguais conectam sem fio; globais ajudam a leitura.
- Paleta clássica do Altium, amostrada de uma captura real fornecida pelo usuário: fio, designador e valor azul-marinho #000080; preenchimento do corpo #FFFFB0 (amarelo claro); porta de alimentação/terra e rótulo de fonte #800000 (vinho); contorno do amp-op azul #0000FF (uma amostra).
- Símbolos ANSI/IEEE 315 (zigue-zague para resistor, bobina para indutor) são o padrão visual do Altium; IEC 60617 usa retângulo para resistor e caixa cheia para indutor. O projeto já tem os dois estilos (web/js/symbols.js).
- Proposta para o desenhador automático: coordenadas em múltiplos de 10 mil (0,254 mm); corpo e pinos nos 100 mil; pino de 100 mil nos passivos (corpo + 2 pinos = 700 mil de comprimento para o resistor); 200 mil nos CIs; 1 grade de margem entre corpo e desenho.

## Parâmetros para o projeto
| nome | valor placeholder | unidade | fonte | confiança | campo sugerido |
|---|---|---|---|---|---|
| grade_pinos | 100 | mil | https://octopart.com/documentation/style-guide/symbols | B | Esquematico.grade_mil (novo) |
| grade_texto | 10 | mil | https://www.altium.com/documentation/altium-designer/schematic-pin | A | Esquematico.grade_texto_mil (novo) |
| pino_passivo | 100 | mil | https://octopart.com/documentation/style-guide/symbols | B | Simbolo.pino_mil (novo) |
| pino_ci | 200 | mil | https://octopart.com/documentation/style-guide/symbols | B | Simbolo.pino_mil (novo) |
| pino_numero_longo | 300 | mil | https://octopart.com/documentation/style-guide/symbols | B | Simbolo.pino_mil (novo) |
| passo_min_pinos | 100 | mil | https://octopart.com/documentation/style-guide/symbols | B | Simbolo.passo_pino_mil (novo) |
| corpo_resistor | 500x200 | mil | https://octopart.com/documentation/style-guide/symbols | B | data/symbols/resistor.json (novo) |
| corpo_capacitor | 300x200 | mil | https://octopart.com/documentation/style-guide/symbols | B | data/symbols/capacitor.json (novo) |
| corpo_indutor_nucleo | 600x200 | mil | https://octopart.com/documentation/style-guide/symbols | B | data/symbols/inductor.json (novo) |
| corpo_diodo | 300x200 | mil | https://octopart.com/documentation/style-guide/symbols | B | data/symbols/diode.json (novo) |
| corpo_led | 500x400 | mil | https://octopart.com/documentation/style-guide/symbols | B | data/symbols/led.json (novo) |
| corpo_transistor | 400x600 | mil | https://octopart.com/documentation/style-guide/symbols | B | data/symbols/nmos.json (novo) |
| margem_nome_pino | 50 | mil | https://octopart.com/documentation/style-guide/symbols | B | Simbolo.margem_nome_mil (novo) |
| margem_numero_pino | 80 | mil | https://octopart.com/documentation/style-guide/symbols | B | Simbolo.margem_num_mil (novo) |
| cor_fio_e_texto | #000080 | hex | captura do Altium fornecida pelo usuário (amostra de pixels) | B | Paleta.fio (novo) |
| cor_preenchimento_corpo | #FFFFB0 | hex | captura do Altium fornecida pelo usuário (amostra de pixels) | B | Paleta.corpo (novo) |
| cor_porta_alimentacao | #800000 | hex | captura do Altium fornecida pelo usuário (amostra de pixels) | B | Paleta.porta (novo) |
| cor_contorno_ampop | #0000FF | hex | captura do Altium fornecida pelo usuário (uma amostra) | C | Paleta.contorno (novo) |
| cor_contorno_passivos | #800000 | hex | estimativa por semelhança com a porta de alimentação | C | Paleta.contorno_passivo (novo) |
| fonte_texto | Times New Roman 10 | pt | https://www.altium.com/documentation/altium-designer/schematic-pin | A | Paleta.fonte (novo) |

## Fontes
- https://octopart.com/documentation/style-guide/symbols — grade, comprimentos de pino, tamanhos de corpo, posição de textos e pinos
- https://icdvm5.ewi.tudelft.nl/parts/appendices/schematics — fluxo do sinal, alimentação em cima e terra embaixo, junções, cruzamentos
- https://www.altium.com/documentation/altium-designer/schematic-pin — comprimento padrão de pino, grades 100/50/10 mil, fonte
- https://www.altium.com/documentation/altium-designer/schematic-defaults-preferences?version=18 — unidades do Altium (1 unidade = 10 mil); não lista cores nem tamanhos padrão

## Lacunas e o que NÃO foi confirmado
- O Altium não publica as cores padrão em hexadecimal na documentação lida: as cores vêm de uma única captura de tela (amostra de pixels, bordas suavizadas); conferir com o tema do Altium aberto (Ctrl+O, View > Schematic Colors) antes de fixar.
- Contorno de resistores e capacitores no tema clássico não foi amostrado (só a porta e o amp-op); confiança C.
- Tamanhos de símbolos de MOSFET, amp-op, conector e fonte de tensão não estão na fonte (só NPN/PNP 400×600); usar o desenho da captura como referência.
- Norma ANSI Y32.2/IEEE 315 e IEC 60617 não foram lidas (pagas); formas dos símbolos seguem o que o projeto já desenha.
- Larguras de fio e tamanho do ponto de junção do Altium não foram encontrados.
