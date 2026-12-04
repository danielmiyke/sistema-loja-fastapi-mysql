"""Testes isolados do middleware, sem MySQL nem Docker."""
import asyncio
import unittest
from app.protecao import Protecao


def requisicao(app, chunks=(b'',), headers=(), path='/teste', query=b''):
    async def run():
        saida = []
        entradas = iter(enumerate(chunks))
        async def receive():
            try:
                indice, parte = next(entradas)
            except StopIteration:
                await asyncio.Future()
            return {'type':'http.request','body':parte,'more_body':indice < len(chunks)-1}
        async def send(msg):
            saida.append(msg)
        scope = {'type':'http','method':'POST','path':path,'raw_path':path.encode(),
                 'query_string':query,'headers':headers,'http_version':'1.1'}
        await app(scope, receive, send)
        return saida[0]['status']
    return run()


async def ok(scope, receive, send):
    await receive()
    await send({'type':'http.response.start','status':200,'headers':[]})
    await send({'type':'http.response.body','body':b'ok'})


class ProtecaoTest(unittest.IsolatedAsyncioTestCase):
    async def test_corpo_e_uri(self):
        app = Protecao(ok, max_body=8)
        self.assertEqual(await requisicao(app, (b'1234', b'56789')), 413)
        self.assertEqual(await requisicao(app, headers=[(b'content-length', b'999')]), 413)
        self.assertEqual(await requisicao(app, query=b'x'*2049), 414)
        self.assertEqual(await requisicao(app, (b'123',)), 200)
        self.assertEqual(app.ativos, 0)

    async def test_taxa(self):
        app = Protecao(ok, taxa=0.01, rajada=2)
        self.assertEqual(await requisicao(app), 200)
        self.assertEqual(await requisicao(app), 200)
        self.assertEqual(await requisicao(app), 429)

    async def test_concorrencia_e_recuperacao(self):
        entrou, liberar = asyncio.Event(), asyncio.Event()
        async def lenta(scope, receive, send):
            entrou.set()
            await liberar.wait()
            await ok(scope, receive, send)
        app = Protecao(lenta, concorrencia=1)
        tarefa = asyncio.create_task(requisicao(app))
        await entrou.wait()
        self.assertEqual(await requisicao(app), 503)
        liberar.set()
        self.assertEqual(await tarefa, 200)
        self.assertEqual(await requisicao(app), 200)

    async def test_corpo_lento(self):
        app = Protecao(ok, body_timeout=0.01)
        # Nenhum evento chega dentro do prazo.
        self.assertEqual(await requisicao(app, ()), 408)
        self.assertEqual(app.ativos, 0)
