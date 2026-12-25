# Esquemático: ideias para ciclos futuros (fora da PoC)

- Gerar imagem do esquemático pela engine do Altium (SchDoc para SVG/PNG) e usar como fundo com *hotspots* clicáveis (seleção cruzada com o layout).
- Banco de imagens/símbolos de componentes: importar SchLib do usuário; vincular símbolo a footprint e MPN; estilos ANSI/IEC por projeto.
- Folhas hierárquicas e canais repetidos (multi-channel) como entidade: o botão mágico passaria a operar em canais declarados, não só por isomorfismo.
- Diff e versionamento de esquemático entre rodadas (netlist antes/depois, já há hash); relatório de alterações para revisão.
- BOM, variantes e exportação documental; checagem de ERC leve (pinos sem rede, redes de 1 pino).
- Biblioteca PTH, modelos 3D e dados DFM por footprint (alturas, polaridade); fora do escopo SMT atual.
- Regras M-03 (sliver de máscara) e M-08 (antenas) seguem pendentes: ver tarefas T-037 e T-038.

## Entrou na fila (Dez/2026)
Esquemático conectado no estilo Altium com banco de símbolos em dados: T-061 (pesquisa P-13), T-062 (banco de símbolos, valor e MPN), T-063 (posicionamento automático e fios, com teste de conectividade), T-064 (interface e conferência de simetria). O visualizador de calor 3D (T-060) vem depois deles, porque compartilha arquivos.
