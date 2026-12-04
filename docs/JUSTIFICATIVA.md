# Justificativa técnica — Loja

## 1. Problema e decisões de escopo
O sistema mantém clientes, catálogo, pedidos e itens; o estoque representa unidades disponíveis. Criar e montar o pedido não reserva estoque. A confirmação é o momento da baixa. O preço é congelado na inclusão do item, como pede o registro do valor de cada produto inserido. Um pedido aberto pode estar vazio durante a montagem (inclusive depois da remoção do último item); a confirmação exige ao menos um item. Produtos inativos não podem ser incluídos nem confirmados. O cancelamento de um confirmado recompõe o estoque uma única vez; o de um aberto não o altera. Cancelados são terminais e ficam disponíveis para auditoria. Relatórios de vendas e faturamento consideram apenas pedidos atualmente CONFIRMADOS, inclusive o relatório de nunca vendidos; uma compra cancelada não conta como venda efetiva. Caso se deseje um relatório histórico de produtos que chegaram a ser confirmados, substitui-se o filtro de situação por `confirmado_em IS NOT NULL`. O catálogo permite alteração de nome, preço e situação; o estoque inicial é informado no cadastro e depois só é alterado por confirmação/cancelamento. Reposição administrativa não foi exigida e não foi exposta. Nome e e-mail identificam clientes, sendo o e-mail único por decisão de projeto. Produto é identificado pelo ID, não pelo nome. Preço zero é permitido (item gratuito). Datas e períodos usam UTC; o último dia informado é inclusivo.

## 2. MER e cardinalidades
![Modelo ER](modelo_er.svg)

- CLIENTE (0..N pedidos); PEDIDO (exatamente 1 cliente).
- PEDIDO (0..N itens durante montagem; 1..N ao confirmar); ITEM_PEDIDO (exatamente 1 pedido).
- PRODUTO (0..N itens); ITEM_PEDIDO (exatamente 1 produto).
- PEDIDO e PRODUTO: N:N, resolvido pela entidade associativa ITEM_PEDIDO. A entidade registra atributos que pertencem ao relacionamento, quantidade e preço histórico.

## 3. Modelo relacional
```
CLIENTE(id_cliente PK, nome, email UQ, criado_em)
PRODUTO(id_produto PK, nome, preco_atual, estoque, situacao)
PEDIDO(id_pedido PK, id_cliente FK -> CLIENTE, situacao, criado_em,
       confirmado_em, cancelado_em)
ITEM_PEDIDO(id_pedido PK/FK -> PEDIDO, id_produto PK/FK -> PRODUTO,
            quantidade, preco_unitario)
PK de ITEM_PEDIDO = (id_pedido, id_produto)
```

## 4. Dicionário e razões para persistir
| Entidade / campo | Tipo e restrição | Regra e problema evitado |
|---|---|---|
| cliente.id_cliente | INT UNSIGNED, PK, AUTO_INCREMENT | Identidade estável, independente de mudança de e-mail. |
| cliente.nome | VARCHAR(150), NOT NULL, CHECK não vazio | Identificação humana, sem nomes vazios. |
| cliente.email | VARCHAR(254), NOT NULL, UNIQUE, CHECK não vazio | Identificação de contato; impede cadastro repetido do e-mail. Formato validado pela API. |
| cliente.criado_em | DATETIME(6), NOT NULL, default | Registro de quando o cadastro ocorreu. |
| produto.id_produto | INT UNSIGNED, PK, AUTO_INCREMENT | Distingue itens mesmo com nomes iguais. |
| produto.nome | VARCHAR(150), NOT NULL, CHECK não vazio | Descrição necessária para identificar item. |
| produto.preco_atual | DECIMAL(12,2), NOT NULL, CHECK >= 0 | Preço do catálogo; evita aproximações binárias e valores negativos. |
| produto.estoque | INT UNSIGNED, NOT NULL, CHECK >= 0 | Quantidade inteira e não negativa. |
| produto.situacao | ENUM ATIVO/INATIVO, NOT NULL, CHECK domínio | Limita estados de comercialização. |
| pedido.id_pedido | INT UNSIGNED, PK, AUTO_INCREMENT | Identifica compras distintas do mesmo cliente. |
| pedido.id_cliente | INT UNSIGNED, NOT NULL, FK | Impede pedido órfão. |
| pedido.situacao | ENUM ABERTO/CONFIRMADO/CANCELADO, NOT NULL | Estados válidos, combinados com CHECK de datas. |
| pedido.criado_em | DATETIME(6), NOT NULL, default | Data de criação e referência temporal. |
| pedido.confirmado_em | DATETIME(6), NULL | Momento da confirmação para faturamento; preservado ao cancelar. |
| pedido.cancelado_em | DATETIME(6), NULL | Evidência temporal de cancelamento. |
| item_pedido.id_pedido | INT UNSIGNED, PK parcial, FK | Vincula a compra existente. |
| item_pedido.id_produto | INT UNSIGNED, PK parcial, FK | Vincula produto existente; PK composta proíbe repetição. |
| item_pedido.quantidade | INT UNSIGNED, NOT NULL, CHECK > 0 | Impede item sem unidades ou quantidade negativa. |
| item_pedido.preco_unitario | DECIMAL(12,2), NOT NULL, CHECK >= 0 | Preserva o preço histórico sem depender do catálogo. |

## 5. Normalização e integridade
Na 1FN os atributos são atômicos; não existe lista de IDs dentro de PEDIDO. Na 2FN os atributos quantidade e preço histórico dependem da chave inteira de ITEM_PEDIDO. Na 3FN dados do cliente e do catálogo não são repetidos em pedidos; preço histórico é um fato da compra, não uma cópia que deva acompanhar o catálogo. O total não é persistido porque deriva de SUM(quantidade * preco_unitario). As FKs usam RESTRICT para impedir exclusão ou alteração de identificadores referenciados. CHECK de datas impede que um confirmado não tenha data de confirmação, que um aberto tenha datas de encerramento ou que a cronologia seja inválida. CHECK não consulta outras tabelas: a existência de itens, o estado para mutação e a baixa de estoque são garantidos por procedimentos e privilégios. A conta da API não tem INSERT/UPDATE/DELETE direto em pedido e item_pedido nem UPDATE em estoque; apenas EXECUTE nos procedimentos autorizados e permissões de catálogo/cadastro limitadas a colunas. Um administrador com privilégios totais é responsável por não contornar essas operações.

## 6. Atomicidade, concorrência e isolamento
As procedures de inclusão, remoção, confirmação e cancelamento iniciam transação, bloqueiam primeiro o pedido pela PK com SELECT FOR UPDATE, verificam a situação e terminam com COMMIT ou ROLLBACK. Isso impede confirmar enquanto outro cliente altera itens do mesmo pedido. Confirmação exige itens e percorre produtos na ordem crescente de ID. A leitura bloqueante de estoque consulta o valor corrente, mesmo sob REPEATABLE READ (padrão InnoDB). Cada UPDATE é protegido adicionalmente por estoque >= quantidade. Se algum produto estiver inativo ou não tiver saldo, SIGNAL ativa o tratador de exceções, que executa ROLLBACK e RESIGNAL; baixa anterior e alteração de estado não sobrevivem. Locks duram até o fim da transação. Cancelar confirmado usa incremento atômico, sob bloqueio do pedido; cancelamentos repetidos não repõem estoque. Ordenação dos bloqueios reduz, mas não elimina deadlocks. O tratador desfaz a transação inclusive em timeout de lock; a API responde 503 nessas situações. Não há retry automático: após perda de conexão a confirmação pode já ter sido efetivada, devendo consultar o estado antes de repetir. Operações de cadastro são INSERT atômico em autocommit. Procedures são chamadas em conexão autocommit, sem transação externa aberta, pois elas próprias controlam a transação. Após o commit a API consulta o estado atual; uma operação concorrente posterior pode já estar refletida nessa resposta.

Exemplo: estoque 1; A e B querem 1. A obtém lock, reduz para zero e confirma; B aguarda, lê zero e falha. Exemplo multi-item: saldo A=5 e B=0, pedido solicita um de cada; a baixa de A é desfeita quando B falha. A PK composta também protege contra duplicidade em chamadas simultâneas.

## 7. Consultas e índices
| Índice | Uso |
|---|---|
| PK de cada entidade | Busca pontual, FKs, bloqueios direcionados. |
| UNIQUE cliente(email) | Unicidade e busca por e-mail. |
| pedido(id_cliente,id_pedido) | Pedidos por cliente, em ordem de ID. |
| pedido(situacao,confirmado_em) | Filtro de faturamento por situação e intervalo. |
| item_pedido(id_pedido,id_produto) | Itens por pedido, total e travessia ordenada. |
| item_pedido(id_produto,id_pedido) | Relatórios por produto e integridade referencial. |

JOIN recupera cabeçalho e itens do pedido em uma leitura consistente; SUM e GROUP BY calculam valores no banco; LEFT JOIN inclui produtos sem vendas; NOT EXISTS encontra produtos sem compras confirmadas. O filtro de datas usa intervalo semiaberto, sem aplicar função à coluna indexada. A API envia valores como parâmetros, evitando concatenação de entradas em SQL. Apenas nomes de colunas previamente validados são usados no PATCH. Valores monetários retornam como strings decimais para preservar precisão.

## 8. Limites de escopo e referências
Projeto acadêmico local: não inclui autenticação HTTP, autorização por cliente, pagamentos, frete, reservas temporárias, reposição de estoque ou deploy público. O usuário do banco possui privilégios mínimos, não equivale à autenticação dos consumidores da API. Para produção, usar gestão de segredos, autenticação, migrations e observabilidade.

- MySQL 8.4 — Transações: https://dev.mysql.com/doc/refman/8.4/en/commit.html
- MySQL 8.4 — Isolamento: https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html
- MySQL 8.4 — Locks: https://dev.mysql.com/doc/refman/8.4/en/innodb-locks-set.html
- FastAPI — Corpos de requisição: https://fastapi.tiangolo.com/tutorial/body/

## 10. Resistência a carga e abuso
A versão 2 estabelece limites operacionais sem substituir as garantias transacionais. O pool reaproveita até 12 conexões por worker (24 no total com dois workers), em vez de criar uma nova conexão por chamada. A admissão ASGI é limitada a 12 chamadas simultâneas por worker, com rejeição rápida (503) quando saturado. O token bucket por worker limita frequência sustentada (100/s) e rajadas (200); ao exceder, retorna 429. O limite de corpo de 16 KiB e prazo de 5 segundos antecedem a validação Pydantic e a aquisição de conexão; listagens retornam no máximo 100 registros em paginação por chave. Esses números são escolhas técnicas iniciais, não regras explícitas do case nem capacidade medida.

Para impedir transações excessivamente longas e respostas gigantes, a procedure de inclusão impõe até 100 produtos distintos por pedido, sob o mesmo bloqueio do pedido. Dois pedidos podem ser tratados em paralelo, e duas inclusões no mesmo pedido não podem ultrapassar o limite. O novo SELECT COUNT usa o prefixo da PK composta (id_pedido, id_produto). Relatórios paginados usam a PK dos produtos e o índice de cliente/pedido; agregações ainda podem custar proporcionalmente ao histórico. O MySQL limita espera por lock e duração de SELECT elegíveis, não todas as instruções de uma transação inteira. Locks, handlers de rollback e a PK composta continuam protegendo contra corrida de estoque e duplicidade independentemente da proteção HTTP.

Erros de sobrecarga não indicam confirmação bem-sucedida: a aplicação não repete escritas automaticamente. Uma perda de conexão depois do commit pode tornar a resposta ambígua, por isso o cliente consulta o estado antes de reenviar. Criação de pedidos ainda não possui chave de idempotência (não exigida); a mesma solicitação de criação pode gerar dois pedidos abertos distintos. O ambiente local não inclui autenticação nem proteção de rede distribuída; limites por processo não equivalem a um rate limit global distribuído. A avaliação deve medir disponibilidade e integridade separadamente, com testes de carga em uma instância descartável.
