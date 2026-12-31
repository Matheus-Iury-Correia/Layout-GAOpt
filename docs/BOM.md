# BOM em XLSX por gathering (T-069)

A BOM da empresa (XLSX) é conferida contra circuitos **que já existem** no otimizador. A BOM não traz conectividade: a ferramenta
não cria circuito novo nem importa redes. Divergência gera relatório; nunca bloqueia a otimização.

## Formato esperado
Primeira linha = cabeçalho. Colunas (nome sem acento nem caixa; o mapeamento é escolhido pelo usuário, com sugestão automática):

| Campo | Obrigatório | Nomes reconhecidos |
|---|---|---|
| designator | sim | Designator, Ref, Reference, RefDes, Referência |
| gathering | sim | Gathering, Circuito, Grupo |
| valor | não | Valor, Value, Comment |
| MPN | não | MPN, Part Number |
| footprint | não | Footprint, Encapsulamento, Package |

Uma célula de designator pode listar vários (`R512, R513`, separados por vírgula, ponto e vírgula ou espaço): vira um item por designator.
**Intervalos (`R512-R516`) não são expandidos**: aviso e linha ignorada. Designator duplicado é erro. Linha sem designator ou sem gathering é ignorada com aviso.

## Gathering e bloco numérico
O gathering vem da **coluna**. O número do designator (por exemplo 500 a 599 no circuito do MCU: IC500, IC501, R512...) só confere: se um gathering
tem designators em mais de uma centena (5xx e 6xx), sai o aviso "espalhado em mais de um bloco" com os que estão fora da centena dominante.
O relatório de cada gathering traz `n`, `bloco_min`, `bloco_max` e a contagem por centena.

## Casamento com o circuito
`POST /api/bom/match` recebe placa, cenário, linhas, mapeamento, gathering e `refmap` (ref da otimização → designator da BOM).
- Refs iguais ao designator casam sem tabela.
- Ref inexistente, designator inexistente no gathering ou designator usado duas vezes entram em `erros`.
- `sugestoes`: só quando o footprint (e o valor, se os dois lados têm) identifica **um único** par recíproco. Nunca são aplicadas sozinhas.
- `fp_status` por componente: `ok` (a BOM resolve para o mesmo footprint, inclusive por apelido: `R0603` = `0603`), `incompativel`, `desconhecido` (vazio ou fora do banco).
- O símbolo padrão do componente vem de `app/symbols.default_symbol`.
Os footprints vêm do mesmo banco da tabela e do esquemático (`engine/library` e `app/netlist.footprints`); não existe tabela própria da BOM.

## O que vai para o cenário
Só apresentação: `scenario.bom = {gathering, refmap, mapping, arquivo, aplicado}`; valor e MPN vão para `scenario.netlist.values` e `.mpn`
(chave = ref da placa), que já ficam fora do hash e de `is_empty`. O servidor devolve esses mapas em `apply`; quem copia é a interface (T-070).
O servidor não grava o arquivo da BOM.

## Exportação
`GET /api/runs/<id>/solutions/<i>/export?format=bom` devolve `<rótulo>_sol<i>_bom.xlsx` com
`Designator, Gathering, Valor, MPN, Footprint, X (mm), Y (mm), Rotacao, Camada`, uma linha por componente da solução, em ordem natural.
Designator = `refmap.get(ref, ref)`; sem correspondência mantém a ref e deixa o Gathering vazio.

## Segurança do leitor
Só `zipfile` e `xml.etree`. Recusa arquivo que não é zip, descompactado acima de 20 MB, mais de 20000 linhas e XML com DOCTYPE/ENTITY.

## Fora do escopo
Criar circuito a partir da BOM (falta conectividade), outros formatos (CSV), expansão de intervalos de designators, bloqueio da otimização.

## Uso na interface (aba "BOM e circuitos")
Layout predefinido "BOM e circuitos" (setup + painel BOM + layout). Fluxo: escolher a placa, carregar o `.xlsx`, conferir o mapeamento de colunas
(sugerido pelos nomes), escolher o gathering (nome, nº de itens, faixa de designators) e preencher a tabela de correspondência
(ref da placa → designator da empresa). "Aceitar sugestões" só preenche pares únicos e recíprocos; "Limpar correspondência" zera a tabela.
O selo de footprint (`ok`, `incompatível`, `desconhecido`) é só aviso. "Aplicar valores e MPN ao cenário" grava em `scenario.netlist.values/mpn`
e `scenario.bom`. "Exportar BOM (XLSX)" usa a solução 0 da execução ativa (designators da tabela).
