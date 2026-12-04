# Loja — FastAPI + MySQL

Projeto acadêmico de persistência de dados. O MySQL/InnoDB é responsável pela integridade e pelas transações críticas; a API valida entradas e expõe as operações HTTP.

## Pré-requisitos e execução
Instale Docker com Compose v2 (Docker Desktop no Windows/macOS). Abra o terminal nesta pasta, onde está `docker-compose.yml`.

```sh
docker compose up --build -d
docker compose ps
```
Abra http://localhost:8000/docs para testar as rotas pelo Swagger. A saúde do banco pode ser consultada em http://localhost:8000/health. O Compose cria a estrutura e as permissões automaticamente na primeira inicialização. O banco não é publicado para fora da rede Docker. A API é publicada apenas no localhost. A configuração padrão usa senhas locais de demonstração; opcionalmente copie `.env.example` para `.env` e altere as senhas **antes** da primeira execução. A senha da conta da API deve usar letras, números, `_` e `-`.

```sh
docker compose logs -f api db
# parar sem apagar dados
docker compose down
# reconstruir do zero (ATENÇÃO: apaga todos os dados!)
docker compose down -v
docker compose up --build -d
```
Scripts de inicialização do MySQL são executados apenas quando o volume está vazio. Alterar o SQL não modifica automaticamente um banco previamente inicializado.

## Estrutura
- `app/main.py`: rotas e consultas SQL.
- `app/schemas.py`: validação das entradas.
- `app/db.py`: conexão, execução parametrizada e serialização.
- `sql/01_schema.sql`: tabelas, restrições, índices e procedimentos.
- `sql/02_permissions.sh`: usuário de aplicação com privilégios mínimos.
- `sql/03_demonstracao.sql`: comandos de demonstração (execução manual).
- `docs/JUSTIFICATIVA.md`: análise de negócio, modelo relacional, dicionário e decisões.
- `docs/modelo_er.svg`, `.png`, `.dot`: MER visual e fonte editável.
- `tests/test_api.py`: testes de integração HTTP, inclusive concorrência.

## Rotas
| Método | Caminho | Corpo ou filtro |
|---|---|---|
| POST | /clientes | nome, email |
| POST | /produtos | nome, preco_atual, estoque, situacao |
| GET | /produtos/{id} | — |
| PATCH | /produtos/{id} | nome, preco_atual e/ou situacao |
| POST | /pedidos | id_cliente |
| POST | /pedidos/{id}/itens | id_produto, quantidade |
| DELETE | /pedidos/{id}/itens/{id_produto} | — |
| POST | /pedidos/{id}/confirmar | — |
| POST | /pedidos/{id}/cancelar | — |
| GET | /pedidos/{id} | — |
| GET | /clientes/{id}/pedidos | — |
| GET | /pedidos/{id}/total | — |
| GET | /relatorios/produtos-vendidos | — |
| GET | /relatorios/faturamento | inicio e fim no formato AAAA-MM-DD (UTC, inclusivos) |
| GET | /relatorios/produtos-nunca-vendidos | — |

## Demonstração pelo Swagger
1. POST `/clientes` com `{"nome":"Ana","email":"ana@example.com"}`. Anote o id_cliente retornado.
2. POST `/produtos` com `{"nome":"Teclado","preco_atual":"100.00","estoque":5}`. Anote o id_produto retornado.
3. POST `/pedidos` com `{"id_cliente":1}` (substitua pelo ID real). Anote id_pedido.
4. POST `/pedidos/1/itens` com `{"id_produto":1,"quantidade":2}` (use os IDs reais).
5. PATCH `/produtos/1` com `{"preco_atual":"120.00"}`.
6. POST `/pedidos/1/confirmar`. O pedido deve totalizar 200.00, e o estoque deve ser 3.
7. GET `/pedidos/1`, `/produtos/1` e `/relatorios/produtos-vendidos` para verificar.
8. POST `/pedidos/1/cancelar`. O estoque deve voltar a 5. Repetir o cancelamento deve devolver 409 sem aumentar o estoque.

### Demonstração diretamente no MySQL
Abra um terminal na pasta do projeto. Em Linux/macOS ou Git Bash:
```sh
docker compose exec -T db sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot loja' < sql/03_demonstracao.sql
```
No PowerShell, alternativamente:
```powershell
Get-Content sql/03_demonstracao.sql -Raw | docker compose exec -T db sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot loja'
```
Use apenas uma vez em um banco vazio ou altere o e-mail de exemplo. Para abrir o cliente SQL interativo: `docker compose exec db mysql -uroot -p loja` (informe a senha root definida). O script SQL da estrutura é `sql/01_schema.sql`; a configuração de privilégios está em `sql/02_permissions.sh` e é executada automaticamente pelo Compose. Não execute a demonstração como root em produção.

## Testes
Com os serviços em execução e Python 3.10+ instalado na máquina:
```sh
python -m unittest discover -s tests -v
```
Os testes usam apenas a biblioteca padrão de Python, criam registros isolados com identificadores únicos e verificam preço histórico, integridade, cancelamento, relatórios, falha atômica e confirmações concorrentes. Os dados de teste permanecem no banco; utilize uma instância descartável. `API_URL` pode ser configurada para outro endereço base.

## Erros HTTP
201 criação; 200 consulta/alteração; 204 remoção; 404 referência inexistente; 409 duplicidade, estado incompatível ou falta de estoque; 422 dados inválidos; 503 falhas temporárias de concorrência/conexão. Após falha de conexão, consulte o pedido antes de repetir a operação.

## Escopo
Decisões complementares e limitações estão em `docs/JUSTIFICATIVA.md`. Não há autenticação HTTP, nem reposição administrativa de estoque. O sistema usa UTC, valores monetários decimais em strings nas respostas e relatórios baseados em pedidos atualmente confirmados. Projeto local, não preparado para publicação aberta na internet.

## Versão 2 — proteção contra sobrecarga

A API usa dois processos Uvicorn, cada um com pool de 12 conexões e no máximo 12 requisições admitidas simultaneamente. O limite é por processo: até 24 operações admitidas no conjunto, não uma promessa de throughput. O MySQL admite até 64 conexões (incluindo administração e healthcheck). O middleware aplica um token bucket global por processo de 100 req/s, com rajada de 200; não é uma quota individual por IP nem um limite distribuído exato. O Uvicorn também limita conexões/tarefas a 64 por processo, backlog a 128 e keep-alive a 3 segundos. Esses limites iniciais são ajustáveis conforme os recursos da máquina.

- `429`: taxa excedida; aguarde `Retry-After` quando presente.
- `503`: saturação, pool indisponível, deadlock, timeout de lock ou falha de conexão. Se gerado pelo Uvicorn, pode ser texto simples e não conter `Retry-After`.
- `413`: corpo acima de 16 KiB; `414`: caminho ou query acima de 2 KiB; `408`: corpo não recebido em até 5 s.
- `GET /live`: processo responde sem usar MySQL; `GET /health`: consulta o banco.
- Listagens de pedidos e relatórios de produtos são paginados por `limite` (1–100, padrão 100) e `apos_id` (padrão 0). Exemplo: `/relatorios/produtos-vendidos?limite=25&apos_id=0`. Para a próxima página use o último ID retornado. O faturamento continua aceitando um período completo; consultas SELECT elegíveis têm limite de execução de 5 s.
- No máximo 100 produtos distintos por pedido (regra operacional adicional, garantida pela procedure sob lock do pedido). Isso limita o tamanho da resposta e o trabalho por confirmação/cancelamento.
- O banco aguarda lock por até 3 s por espera; o conector tem limites de conexão (3 s), leitura (10 s) e escrita (5 s). Esses limites não constituem um prazo absoluto de execução de toda a requisição. Não há repetição automática de escritas; consulte o pedido após uma falha ambígua.

### Atualização de uma instalação anterior
Para uma avaliação com banco de teste descartável, execute na pasta desta versão `docker compose down -v` **somente se não precisar preservar os dados**, e depois `docker compose up --build -d`. O SQL de inicialização só roda em volume vazio. Para preservar dados, faça backup e aplique uma migração da procedure `sp_adicionar_item` (incluída em `sql/04_migracao_limite_itens.sql`, execute como administrador, com a API parada). A nova pasta do projeto possui nome Compose diferente por padrão; confira `docker compose ls` e a porta 8000 antes de iniciar. Pare o projeto antigo na pasta original, se estiver rodando.

### Validação da resistência
Instale as dependências locais em um ambiente virtual para executar todos os testes:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p test_protecao.py -v
python -m unittest discover -s tests -p test_api.py -v
python -m unittest discover -s tests -p test_carga.py -v
```

Os testes de carga usam apenas uma instância local e incluem 32 confirmações/cancelamentos do mesmo pedido, 20 pedidos disputando cinco unidades e 64 consultas simultâneas seguidas de verificação de recuperação. Os testes geram dados de demonstração, não use em banco real. `429`/`503` durante uma rajada podem ser uma resposta correta de proteção, mas o estoque, as quantidades e o estado precisam continuar corretos. Em outra janela use `docker stats` e `docker compose logs api db` para acompanhar consumo e falhas. Ajuste os limites somente após medir latência, erros e recursos disponíveis.

Esta configuração é para avaliação local. Não garante disponibilidade sob carga arbitrária, nem protege integralmente contra DDoS de rede, conexões com cabeçalhos lentos ou criação ilimitada de dados ao longo do tempo. Uma implantação pública exige autenticação/autorização, proxy com limites de conexões e cabeçalhos, quotas, monitoramento e política de armazenamento. O rate limit global pode rejeitar clientes legítimos durante um pico. Não há retry automático ou chave de idempotência para criação de novos pedidos; repetir um POST de criação após perda de resposta pode criar outro pedido. A repetição de confirmação/cancelamento não duplica a baixa/devolução.

Referências técnicas: https://www.uvicorn.org/settings/ ; https://dev.mysql.com/doc/connector-python/en/connector-python-connectargs.html ; https://dev.mysql.com/doc/connector-python/en/connector-python-connection-pooling.html .
