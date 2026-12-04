-- Executar manualmente em um banco de demonstração recém-criado.
-- Nenhum dado de exemplo é carregado automaticamente.
USE loja;
INSERT INTO cliente(nome,email) VALUES ('Ana Exemplo','ana@example.com');
SET @cliente=LAST_INSERT_ID();
INSERT INTO produto(nome,preco_atual,estoque) VALUES ('Teclado',100.00,5);
SET @teclado=LAST_INSERT_ID();
INSERT INTO produto(nome,preco_atual,estoque) VALUES ('Mouse',50.00,0);
SET @mouse=LAST_INSERT_ID();
CALL sp_criar_pedido(@cliente);
SET @pedido=(SELECT MAX(id_pedido) FROM pedido WHERE id_cliente=@cliente);
CALL sp_adicionar_item(@pedido,@teclado,2);
UPDATE produto SET preco_atual=120.00 WHERE id_produto=@teclado;
CALL sp_confirmar_pedido(@pedido);
SELECT * FROM pedido WHERE id_pedido=@pedido;
SELECT * FROM produto WHERE id_produto=@teclado;
SELECT SUM(quantidade*preco_unitario) AS total FROM item_pedido WHERE id_pedido=@pedido;
-- Esperado: total 200.00, estoque 3, pedido CONFIRMADO.
-- Teste de rollback (executar comandos abaixo separadamente):
-- CALL sp_criar_pedido(@cliente);
-- SET @falha=(SELECT MAX(id_pedido) FROM pedido WHERE id_cliente=@cliente);
-- CALL sp_adicionar_item(@falha,@teclado,1);
-- CALL sp_adicionar_item(@falha,@mouse,1);
-- CALL sp_confirmar_pedido(@falha); -- erro 30008 esperado
-- SELECT estoque FROM produto WHERE id_produto=@teclado; -- continua 3
-- SELECT situacao FROM pedido WHERE id_pedido=@falha; -- ABERTO
