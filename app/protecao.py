"""Admissao limitada por processo ASGI, antes de ler/validar o corpo."""
import asyncio
import os
import time
from starlette.responses import JSONResponse


class Protecao:
    def __init__(self, app, *, concorrencia=None, taxa=None, rajada=None,
                 max_body=16384, body_timeout=5):
        self.app = app
        self.limite = concorrencia if concorrencia is not None else int(os.getenv('DB_POOL_SIZE', '12'))
        self.taxa = taxa if taxa is not None else float(os.getenv('API_RATE', '100'))
        self.rajada = rajada if rajada is not None else int(os.getenv('API_BURST', '200'))
        if self.limite < 1 or self.taxa <= 0 or self.rajada < 1:
            raise ValueError('Limites devem ser positivos')
        self.tokens = float(self.rajada)
        self.ultimo = time.monotonic()
        self.ativos = 0
        self.max_body = max_body
        self.body_timeout = body_timeout

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def rejeitar(status, msg):
            headers = {'Retry-After': '1'} if status in (429, 503) else {}
            # Nao reutilizar conexao com corpo possivelmente nao consumido.
            if scope.get('http_version') == '1.1':
                headers['Connection'] = 'close'
            await JSONResponse({'detail': msg}, status_code=status, headers=headers)(scope, receive, send)

        if len(scope.get('query_string', b'')) > 2048 or len(scope.get('raw_path', b'')) > 2048:
            return await rejeitar(414, 'URI muito longa')
        # Um endpoint simples sem DB para verificar recuperacao do processo.
        if scope.get('path') == '/live' and scope.get('method') == 'GET':
            return await JSONResponse({'status': 'ok'})(scope, receive, send)
        agora = time.monotonic()
        self.tokens = min(self.rajada, self.tokens + (agora - self.ultimo) * self.taxa)
        self.ultimo = agora
        if self.tokens < 1:
            return await rejeitar(429, 'Limite de requisicoes; tente mais tarde')
        self.tokens -= 1
        if self.ativos >= self.limite:
            return await rejeitar(503, 'Capacidade temporariamente esgotada')
        # Sem await entre verificacao e incremento: atomico neste event loop.
        self.ativos += 1
        try:
            for nome, valor in scope['headers']:
                if nome == b'content-length':
                    try:
                        if len(valor) > 20 or int(valor) < 0:
                            return await rejeitar(400, 'Content-Length invalido')
                        if int(valor) > self.max_body:
                            return await rejeitar(413, 'Corpo muito grande')
                    except ValueError:
                        return await rejeitar(400, 'Content-Length invalido')
            async def ler():
                corpo = bytearray()
                while True:
                    evento = await receive()
                    if evento['type'] == 'http.disconnect':
                        return None
                    parte = evento.get('body', b'')
                    if len(corpo) + len(parte) > self.max_body:
                        raise OverflowError
                    corpo.extend(parte)
                    if not evento.get('more_body', False):
                        return bytes(corpo)
            try:
                corpo = await asyncio.wait_for(ler(), timeout=self.body_timeout)
            except OverflowError:
                return await rejeitar(413, 'Corpo muito grande')
            except TimeoutError:
                return await rejeitar(408, 'Tempo de envio do corpo excedido')
            if corpo is None:
                return
            entregue = False
            async def replay():
                nonlocal entregue
                if not entregue:
                    entregue = True
                    return {'type': 'http.request', 'body': corpo, 'more_body': False}
                return await receive()
            await self.app(scope, replay, send)
        finally:
            self.ativos -= 1
