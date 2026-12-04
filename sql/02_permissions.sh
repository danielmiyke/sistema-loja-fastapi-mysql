#!/bin/sh
set -eu
# Senha local definida no compose; restringe caracteres para interpolacao segura.
case "$MYSQL_APP_PASSWORD" in ''|*[!a-zA-Z0-9_-]*) echo 'MYSQL_APP_PASSWORD deve conter apenas letras, numeros, _ e -' >&2; exit 1;; esac
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --protocol=socket -uroot <<SQL
CREATE USER 'loja_api'@'%' IDENTIFIED BY '$MYSQL_APP_PASSWORD';
GRANT SELECT ON loja.* TO 'loja_api'@'%';
GRANT INSERT (nome,email) ON loja.cliente TO 'loja_api'@'%';
GRANT INSERT (nome,preco_atual,estoque,situacao), UPDATE (nome,preco_atual,situacao) ON loja.produto TO 'loja_api'@'%';
GRANT EXECUTE ON PROCEDURE loja.sp_criar_pedido TO 'loja_api'@'%';
GRANT EXECUTE ON PROCEDURE loja.sp_adicionar_item TO 'loja_api'@'%';
GRANT EXECUTE ON PROCEDURE loja.sp_remover_item TO 'loja_api'@'%';
GRANT EXECUTE ON PROCEDURE loja.sp_confirmar_pedido TO 'loja_api'@'%';
GRANT EXECUTE ON PROCEDURE loja.sp_cancelar_pedido TO 'loja_api'@'%';
SQL
