import os
from contextlib import contextmanager
from decimal import Decimal
from datetime import datetime, date
import mysql.connector

from threading import Lock
import logging
from mysql.connector.pooling import MySQLConnectionPool

_pool = None
_pool_lock = Lock()
log = logging.getLogger(__name__)


def pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = MySQLConnectionPool(
                    pool_name='loja', pool_size=int(os.getenv('DB_POOL_SIZE','12')),
                    pool_reset_session=True,
                    host=os.getenv('DB_HOST','127.0.0.1'), port=int(os.getenv('DB_PORT','3306')),
                    user=os.getenv('DB_USER','loja_api'), password=os.getenv('DB_PASSWORD','loja_dev_password'),
                    database=os.getenv('DB_NAME','loja'), autocommit=True, time_zone='+00:00',
                    connection_timeout=3, read_timeout=10, write_timeout=5,
                )
    return _pool


@contextmanager
def banco():
    conn = pool().get_connection()
    try:
        conn.autocommit = True
        # Reaplica limites apos cada reset de sessao no pool.
        with conn.cursor() as cur:
            cur.execute("SET SESSION innodb_lock_wait_timeout=3, max_execution_time=5000, time_zone='+00:00'")
        yield conn
    finally:
        # Nao mascarar o erro original nem transformar commit em retry automatico.
        try:
            conn.close()
        except mysql.connector.Error:
            log.warning('Falha ao devolver conexao ao pool', exc_info=True)


def consultar(conn, sql, params=()):
    with conn.cursor(dictionary=True, buffered=True) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def executar(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid


def procedimento(conn, nome, *args):
    # Nome definido pelo codigo, nunca pelo usuario. Valores parametrizados.
    with conn.cursor(dictionary=True, buffered=True) as cur:
        cur.execute(f"CALL {nome}({','.join(['%s']*len(args))})", args)
        resultado = cur.fetchall() if cur.with_rows else []
        while cur.nextset():
            if cur.with_rows:
                cur.fetchall()
        return resultado


def serializar(valor):
    # Valores monetarios sao strings decimais, sem conversao para float.
    if isinstance(valor, Decimal):
        return format(valor, 'f')
    if isinstance(valor, datetime):
        return valor.isoformat() + 'Z'
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {k: serializar(v) for k,v in valor.items()}
    if isinstance(valor, list):
        return [serializar(v) for v in valor]
    return valor
