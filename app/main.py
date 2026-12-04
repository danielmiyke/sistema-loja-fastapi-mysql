from datetime import date, timedelta
from typing import Annotated
from fastapi import FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from mysql.connector import Error
from mysql.connector.errors import PoolError, ReadTimeoutError, WriteTimeoutError
from .protecao import Protecao
from .db import banco, consultar, executar, procedimento, serializar
from .schemas import ClienteCriar, ProdutoCriar, ProdutoAlterar, PedidoCriar, ItemCriar

app = FastAPI(title='Loja - API de pedidos', version='2.0.0')
app.add_middleware(Protecao)
IdPath = Annotated[int, Path(gt=0, le=4294967295)]

@app.exception_handler(Error)
async def erro_mysql(request: Request, exc: Error):
    codigo = exc.errno
    if codigo in (30001,30003,30005,1452):
        status, msg = 404, 'Cliente inexistente' if codigo==1452 else exc.msg
    elif codigo in (30002,30004,30006,30008,30009,30010):
        status, msg = 409, exc.msg
    elif codigo==1062:
        status, msg = 409, 'Registro duplicado (e-mail ou produto ja incluido no pedido)'
    elif codigo in (30007,3819,1264,1048,1406,1366):
        status, msg = 422, 'Dados invalidos para as restricoes do banco'
    elif isinstance(exc, (PoolError, ReadTimeoutError, WriteTimeoutError)) or codigo in (1040,1203,1205,1213,1317,2002,2003,2006,2013,2055,3024):
        status, msg = 503, 'Operacao indisponivel temporariamente; consulte o estado antes de repetir'
    else:
        status, msg = 500, 'Falha interna de persistencia'
    return JSONResponse(status_code=status,content={'detail':msg}, headers={'Retry-After':'1'} if status==503 else {})


def primeiro(linhas, recurso):
    if not linhas:
        raise HTTPException(404, f'{recurso} inexistente')
    return linhas[0]


def obter_produto(conn, id_produto):
    return primeiro(consultar(conn,'SELECT * FROM produto WHERE id_produto=%s',(id_produto,)), 'Produto')


def obter_pedido(conn, id_pedido):
    # Uma unica leitura consistente para cabecalho, itens e total.
    linhas = consultar(conn, '''SELECT p.*, i.id_produto, i.quantidade, i.preco_unitario,
        i.quantidade*i.preco_unitario AS subtotal,
        COALESCE(SUM(i.quantidade*i.preco_unitario) OVER (PARTITION BY p.id_pedido),0.00) AS total
        FROM pedido p LEFT JOIN item_pedido i ON i.id_pedido=p.id_pedido
        WHERE p.id_pedido=%s ORDER BY i.id_produto''',(id_pedido,))
    cab = primeiro(linhas,'Pedido')
    resultado = {k:cab[k] for k in ('id_pedido','id_cliente','situacao','criado_em','confirmado_em','cancelado_em','total')}
    resultado['itens'] = [{k:r[k] for k in ('id_produto','quantidade','preco_unitario','subtotal')}
                          for r in linhas if r['id_produto'] is not None]
    return serializar(resultado)

@app.get('/live', tags=['Sistema'])
def live():
    return {'status':'ok'}

@app.get('/health', tags=['Sistema'])
def health():
    with banco() as conn:
        consultar(conn,'SELECT 1')
    return {'status':'ok'}

@app.post('/clientes', status_code=201, tags=['Clientes'])
def cadastrar_cliente(dados: ClienteCriar):
    with banco() as conn:
        id_cliente = executar(conn,'INSERT INTO cliente(nome,email) VALUES (%s,%s)',(dados.nome,str(dados.email)))
        return serializar(primeiro(consultar(conn,'SELECT * FROM cliente WHERE id_cliente=%s',(id_cliente,)), 'Cliente'))

@app.post('/produtos', status_code=201, tags=['Produtos'])
def cadastrar_produto(dados: ProdutoCriar):
    with banco() as conn:
        id_produto = executar(conn, 'INSERT INTO produto(nome,preco_atual,estoque,situacao) VALUES (%s,%s,%s,%s)',
                              (dados.nome,dados.preco_atual,dados.estoque,dados.situacao))
        return serializar(obter_produto(conn,id_produto))

@app.get('/produtos/{id_produto}', tags=['Produtos'])
def consultar_produto(id_produto: IdPath):
    with banco() as conn:
        return serializar(obter_produto(conn,id_produto))

@app.patch('/produtos/{id_produto}', tags=['Produtos'])
def alterar_produto(id_produto: IdPath, dados: ProdutoAlterar):
    campos = dados.model_dump(exclude_unset=True)
    # Os nomes sao limitados pelo schema; os valores sao parametrizados.
    with banco() as conn:
        executar(conn, 'UPDATE produto SET '+','.join(f'{c}=%s' for c in campos)+' WHERE id_produto=%s',
                 (*campos.values(),id_produto))
        return serializar(obter_produto(conn,id_produto))

@app.post('/pedidos', status_code=201, tags=['Pedidos'])
def criar_pedido(dados: PedidoCriar):
    with banco() as conn:
        linhas = procedimento(conn,'sp_criar_pedido',dados.id_cliente)
        return obter_pedido(conn,linhas[0]['id_pedido'])

@app.post('/pedidos/{id_pedido}/itens', status_code=201, tags=['Pedidos'])
def adicionar_item(id_pedido: IdPath, dados: ItemCriar):
    with banco() as conn:
        procedimento(conn,'sp_adicionar_item',id_pedido,dados.id_produto,dados.quantidade)
        return obter_pedido(conn,id_pedido)

@app.delete('/pedidos/{id_pedido}/itens/{id_produto}', status_code=204, tags=['Pedidos'])
def remover_item(id_pedido: IdPath, id_produto: IdPath):
    with banco() as conn:
        procedimento(conn,'sp_remover_item',id_pedido,id_produto)
    return Response(status_code=204)

@app.post('/pedidos/{id_pedido}/confirmar', tags=['Pedidos'])
def confirmar_pedido(id_pedido: IdPath):
    with banco() as conn:
        procedimento(conn,'sp_confirmar_pedido',id_pedido)
        return obter_pedido(conn,id_pedido)

@app.post('/pedidos/{id_pedido}/cancelar', tags=['Pedidos'])
def cancelar_pedido(id_pedido: IdPath):
    with banco() as conn:
        procedimento(conn,'sp_cancelar_pedido',id_pedido)
        return obter_pedido(conn,id_pedido)

@app.get('/pedidos/{id_pedido}', tags=['Pedidos'])
def consultar_pedido(id_pedido: IdPath):
    with banco() as conn:
        return obter_pedido(conn,id_pedido)

@app.get('/clientes/{id_cliente}/pedidos', tags=['Pedidos'])
def listar_pedidos(id_cliente: IdPath, limite: Annotated[int, Query(ge=1, le=100)]=100,
                   apos_id: Annotated[int, Query(ge=0, le=4294967295)]=0):
    with banco() as conn:
        primeiro(consultar(conn,'SELECT id_cliente FROM cliente WHERE id_cliente=%s',(id_cliente,)), 'Cliente')
        return serializar(consultar(conn, '''SELECT p.*,
            COALESCE((SELECT SUM(i.quantidade*i.preco_unitario) FROM item_pedido i WHERE i.id_pedido=p.id_pedido),0.00) AS total
            FROM pedido p WHERE p.id_cliente=%s AND p.id_pedido>%s ORDER BY p.id_pedido LIMIT %s''',(id_cliente,apos_id,limite)))

@app.get('/relatorios/produtos-vendidos', tags=['Relatorios'])
def produtos_vendidos(limite: Annotated[int, Query(ge=1, le=100)]=100,
                      apos_id: Annotated[int, Query(ge=0, le=4294967295)]=0):
    with banco() as conn:
        return serializar(consultar(conn, '''SELECT pr.id_produto,pr.nome,
            CAST(COALESCE(SUM(CASE WHEN p.situacao='CONFIRMADO' THEN i.quantidade ELSE 0 END),0) AS UNSIGNED) AS quantidade_vendida
            FROM (SELECT id_produto,nome FROM produto WHERE id_produto>%s ORDER BY id_produto LIMIT %s) pr
            LEFT JOIN item_pedido i ON i.id_produto=pr.id_produto
            LEFT JOIN pedido p ON p.id_pedido=i.id_pedido
            GROUP BY pr.id_produto,pr.nome ORDER BY pr.id_produto''',(apos_id,limite)))

@app.get('/pedidos/{id_pedido}/total', tags=['Relatorios'])
def total_pedido(id_pedido: IdPath):
    with banco() as conn:
        linhas=consultar(conn, '''SELECT p.id_pedido, COALESCE(SUM(i.quantidade*i.preco_unitario),0.00) AS total
            FROM pedido p LEFT JOIN item_pedido i ON i.id_pedido=p.id_pedido
            WHERE p.id_pedido=%s GROUP BY p.id_pedido''',(id_pedido,))
        return serializar(primeiro(linhas,'Pedido'))

@app.get('/relatorios/faturamento', tags=['Relatorios'])
def faturamento(inicio: Annotated[date, Query(description='Data inicial UTC, inclusiva')],
                fim: Annotated[date, Query(description='Data final UTC, inclusiva')]):
    if inicio>fim or fim==date.max or inicio.year<1000:
        raise HTTPException(422,'Periodo invalido')
    limite = fim+timedelta(days=1)
    with banco() as conn:
        dados=consultar(conn, '''SELECT COALESCE(SUM(i.quantidade*i.preco_unitario),0.00) AS total
            FROM pedido p JOIN item_pedido i ON i.id_pedido=p.id_pedido
            WHERE p.situacao='CONFIRMADO' AND p.confirmado_em >= %s AND p.confirmado_em < %s''',(inicio,limite))[0]
        return serializar({'inicio':inicio,'fim':fim,**dados})

@app.get('/relatorios/produtos-nunca-vendidos', tags=['Relatorios'])
def produtos_nunca_vendidos(limite: Annotated[int, Query(ge=1, le=100)]=100,
                           apos_id: Annotated[int, Query(ge=0, le=4294967295)]=0):
    with banco() as conn:
        return serializar(consultar(conn, '''SELECT pr.id_produto,pr.nome FROM produto pr
            WHERE pr.id_produto>%s AND NOT EXISTS (SELECT 1 FROM item_pedido i JOIN pedido p ON p.id_pedido=i.id_pedido
            WHERE i.id_produto=pr.id_produto AND p.situacao='CONFIRMADO') ORDER BY pr.id_produto LIMIT %s''',(apos_id,limite)))
