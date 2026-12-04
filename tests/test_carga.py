"""Teste controlado de concorrencia; execute apenas contra a instancia local do projeto."""
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.parse import urlparse
import test_api
from test_api import req, BASE

# Nao herdar os testes anteriores (evita executar tudo duas vezes).
class CargaTest(unittest.TestCase):
    def setUp(self):
        if urlparse(BASE).hostname not in ('localhost', '127.0.0.1', '::1'):
            self.skipTest('Teste de carga restrito a instancia local')
        self.loja = test_api.LojaTest()

    def simultaneas(self, n, func):
        barreira = Barrier(n)
        def tarefa(i):
            barreira.wait(timeout=15)
            return func(i)
        with ThreadPoolExecutor(max_workers=n) as pool:
            return list(pool.map(tarefa, range(n)))

    def test_32_confirmacoes_mesmo_pedido(self):
        t = self.loja
        produto = t.produto(10)
        pedido = t.pedido(t.cliente())
        t.item(pedido, produto, 3)
        codigos = self.simultaneas(32, lambda _: req('POST', f'/pedidos/{pedido}/confirmar')[0])
        self.assertEqual(codigos.count(200), 1, codigos)
        self.assertTrue(set(codigos) <= {200,409,429,503}, codigos)
        self.assertEqual(t.estoque(produto), 7)
        self.assertEqual(t.estado(pedido), 'CONFIRMADO')
        codigos = self.simultaneas(32, lambda _: req('POST', f'/pedidos/{pedido}/cancelar')[0])
        self.assertEqual(codigos.count(200), 1, codigos)
        self.assertTrue(set(codigos) <= {200,409,429,503}, codigos)
        self.assertEqual(t.estoque(produto), 10)

    def test_20_pedidos_disputam_5_unidades(self):
        t = self.loja
        produto = t.produto(5)
        cliente = t.cliente()
        pedidos = [t.pedido(cliente) for _ in range(20)]
        for pedido in pedidos:
            t.item(pedido, produto)
        codigos = self.simultaneas(20, lambda i: req('POST', f'/pedidos/{pedidos[i]}/confirmar')[0])
        self.assertTrue(set(codigos) <= {200,409,429,503}, codigos)
        confirmados = sum(t.estado(p) == 'CONFIRMADO' for p in pedidos)
        self.assertLessEqual(confirmados, 5)
        self.assertGreater(confirmados, 0)
        self.assertEqual(t.estoque(produto), 5-confirmados)
        # Reenvio apos consultar estado: deve ocupar todas as unidades restantes.
        for pedido in pedidos:
            if t.estado(pedido) == 'ABERTO':
                self.assertIn(req('POST', f'/pedidos/{pedido}/confirmar')[0], (200,409))
        self.assertEqual(t.estoque(produto), 0)
        self.assertEqual(sum(t.estado(p) == 'CONFIRMADO' for p in pedidos), 5)

    def test_64_consultas_e_recuperacao(self):
        codigos = self.simultaneas(64, lambda _: req('GET','/health')[0])
        self.assertTrue(set(codigos) <= {200,429,503}, codigos)
        self.assertIn(200, codigos)
        time.sleep(1.1)
        self.assertEqual(req('GET','/live')[0], 200)
        self.assertEqual(req('GET','/health')[0], 200)

    def test_paginacao(self):
        t = self.loja
        c = t.cliente()
        ids = [t.pedido(c) for _ in range(3)]
        pagina = t.call('GET', f'/clientes/{c}/pedidos?limite=2')
        self.assertEqual([p['id_pedido'] for p in pagina], ids[:2])
        pagina = t.call('GET', f'/clientes/{c}/pedidos?limite=2&apos_id={ids[1]}')
        self.assertEqual([p['id_pedido'] for p in pagina], ids[2:])
        t.call('GET', f'/clientes/{c}/pedidos?limite=101', expected=422)
