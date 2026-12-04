"""Integration tests against a running API/MySQL; no third-party test packages."""
import json
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from threading import Barrier
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BASE = os.getenv('API_URL', 'http://localhost:8000').rstrip('/')


def req(method, path, data=None):
    body = json.dumps(data).encode() if data is not None else None
    request = Request(BASE + path, data=body, method=method,
                      headers={'Content-Type': 'application/json'})
    try:
        response = urlopen(request, timeout=30)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read()
        try:
            result = json.loads(raw) if raw else None
        except (ValueError, UnicodeError):
            result = raw.decode(errors='replace')
        return response.status, result


class LojaTest(unittest.TestCase):
    def call(self, method, path, data=None, expected=200):
        code, result = req(method, path, data)
        self.assertEqual(code, expected, result)
        return result

    def cliente(self):
        return self.call('POST', '/clientes', {'nome': 'Teste', 'email': f'{uuid.uuid4().hex}@example.com'}, 201)['id_cliente']

    def produto(self, estoque=5, preco='10.50', situacao='ATIVO'):
        return self.call('POST', '/produtos', {'nome': 'Produto teste', 'preco_atual': preco, 'estoque': estoque, 'situacao': situacao}, 201)['id_produto']

    def pedido(self, cliente):
        return self.call('POST', '/pedidos', {'id_cliente': cliente}, 201)['id_pedido']

    def item(self, pedido, produto, quantidade=1, expected=201):
        return self.call('POST', f'/pedidos/{pedido}/itens', {'id_produto': produto, 'quantidade': quantidade}, expected)

    def estoque(self, produto):
        return self.call('GET', f'/produtos/{produto}')['estoque']

    def estado(self, pedido):
        return self.call('GET', f'/pedidos/{pedido}')['situacao']

    def test_preco_historico_cancelamento_relatorios(self):
        cliente, produto = self.cliente(), self.produto()
        pedido = self.pedido(cliente)
        self.item(pedido, produto, 2)
        self.item(pedido, produto, 1, 409)
        self.call('PATCH', f'/produtos/{produto}', {'preco_atual': '15.00'})
        self.assertEqual(self.estoque(produto), 5)
        self.call('POST', f'/pedidos/{pedido}/confirmar')
        self.assertEqual(self.estoque(produto), 3)
        self.assertEqual(Decimal(self.call('GET', f'/pedidos/{pedido}/total')['total']), Decimal('21.00'))
        self.call('POST', f'/pedidos/{pedido}/confirmar', expected=409)
        self.call('DELETE', f'/pedidos/{pedido}/itens/{produto}', expected=409)
        self.item(pedido, produto, expected=409)
        lista = self.call('GET', f'/clientes/{cliente}/pedidos')
        self.assertIn(pedido, [p['id_pedido'] for p in lista])
        vendas = self.call('GET', f'/relatorios/produtos-vendidos?apos_id={produto-1}')
        self.assertEqual(next(p['quantidade_vendida'] for p in vendas if p['id_produto']==produto), 2)
        nunca = self.call('GET', f'/relatorios/produtos-nunca-vendidos?apos_id={produto-1}')
        self.assertNotIn(produto, [p['id_produto'] for p in nunca])
        hoje = datetime.now(timezone.utc).date().isoformat()
        faturamento = self.call('GET', f'/relatorios/faturamento?inicio={hoje}&fim={hoje}')
        self.assertGreaterEqual(Decimal(faturamento['total']), Decimal('21.00'))
        self.call('POST', f'/pedidos/{pedido}/cancelar')
        self.assertEqual(self.estoque(produto), 5)
        self.call('POST', f'/pedidos/{pedido}/cancelar', expected=409)
        self.assertEqual(self.estoque(produto), 5)
        self.assertEqual(self.estado(pedido), 'CANCELADO')
        nunca = self.call('GET', f'/relatorios/produtos-nunca-vendidos?apos_id={produto-1}')
        self.assertIn(produto, [p['id_produto'] for p in nunca])

    def test_rollback_multiplos_produtos(self):
        a, b = self.produto(5), self.produto(0)
        pedido = self.pedido(self.cliente())
        self.item(pedido, a, 2)
        self.item(pedido, b, 1)
        self.call('POST', f'/pedidos/{pedido}/confirmar', expected=409)
        self.assertEqual(self.estoque(a), 5)
        self.assertEqual(self.estoque(b), 0)
        self.assertEqual(self.estado(pedido), 'ABERTO')
        self.call('DELETE', f'/pedidos/{pedido}/itens/{b}', expected=204)
        self.call('POST', f'/pedidos/{pedido}/confirmar')
        self.assertEqual(self.estoque(a), 3)

    def test_concorrencia(self):
        produto = self.produto(1)
        a, b = self.pedido(self.cliente()), self.pedido(self.cliente())
        self.item(a, produto)
        self.item(b, produto)
        barreira = Barrier(2)
        def confirmar(pedido):
            barreira.wait(timeout=10)
            return req('POST', f'/pedidos/{pedido}/confirmar')[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            codigos = list(pool.map(confirmar, [a,b]))
        self.assertEqual(sorted(codigos), [200,409])
        self.assertEqual(self.estoque(produto), 0)
        self.assertEqual(sorted([self.estado(a), self.estado(b)]), ['ABERTO','CONFIRMADO'])

    def test_validacoes(self):
        email = f'{uuid.uuid4().hex}@example.com'
        self.call('POST', '/clientes', {'nome':'Teste','email':email}, 201)
        self.call('POST', '/clientes', {'nome':'Teste','email':email}, 409)
        self.call('POST', '/pedidos', {'id_cliente':4294967295}, 404)
        self.call('POST', '/produtos', {'nome':'Invalido','preco_atual':'-1','estoque':0}, 422)
        self.call('POST', '/produtos', {'nome':'Invalido','preco_atual':'1','estoque':-1}, 422)
        pedido = self.pedido(self.cliente())
        ativo, inativo = self.produto(), self.produto(situacao='INATIVO')
        self.call('POST', f'/pedidos/{pedido}/confirmar', expected=409)
        self.item(pedido, ativo, 0, 422)
        self.item(pedido, 4294967295, expected=404)
        self.item(pedido, inativo, expected=409)
        self.item(pedido, ativo)
        self.call('PATCH', f'/produtos/{ativo}', {'situacao':'INATIVO'})
        self.call('POST', f'/pedidos/{pedido}/confirmar', expected=409)
        self.call('POST', f'/pedidos/{pedido}/cancelar')
        self.assertEqual(self.estoque(ativo), 5)
        self.call('PATCH', f'/produtos/{ativo}', {'estoque':10}, 422)

    def test_cancelamento_concorrente(self):
        produto = self.produto(2)
        pedido = self.pedido(self.cliente())
        self.item(pedido, produto)
        self.call('POST', f'/pedidos/{pedido}/confirmar')
        barreira = Barrier(2)
        def cancelar(_):
            barreira.wait(timeout=10)
            return req('POST', f'/pedidos/{pedido}/cancelar')[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            codigos = list(pool.map(cancelar, [1,2]))
        self.assertEqual(sorted(codigos), [200,409])
        self.assertEqual(self.estoque(produto), 2)


if __name__ == '__main__':
    unittest.main()
