-- Execute como administrador, com a API parada e backup disponivel.
-- Nao remove dados. Revise pedidos antigos com mais de 100 itens antes de atualizar.
USE loja;
DROP PROCEDURE IF EXISTS sp_adicionar_item;
DELIMITER $$
CREATE PROCEDURE sp_adicionar_item(IN p_pedido INT UNSIGNED, IN p_produto INT UNSIGNED, IN p_quantidade INT UNSIGNED)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_estado VARCHAR(12) DEFAULT NULL;
  DECLARE v_produto_estado VARCHAR(8) DEFAULT NULL;
  DECLARE v_preco DECIMAL(12,2);
  DECLARE v_itens INT;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  SELECT situacao INTO v_estado FROM pedido WHERE id_pedido=p_pedido FOR UPDATE;
  IF v_estado IS NULL THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30001, MESSAGE_TEXT='Pedido inexistente'; END IF;
  IF v_estado <> 'ABERTO' THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30002, MESSAGE_TEXT='Pedido nao esta aberto'; END IF;
  IF p_quantidade IS NULL OR p_quantidade=0 THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30007, MESSAGE_TEXT='Quantidade invalida'; END IF;
  SELECT situacao,preco_atual INTO v_produto_estado,v_preco FROM produto WHERE id_produto=p_produto FOR UPDATE;
  IF v_produto_estado IS NULL THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30003, MESSAGE_TEXT='Produto inexistente'; END IF;
  IF v_produto_estado <> 'ATIVO' THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30004, MESSAGE_TEXT='Produto inativo'; END IF;
  SELECT COUNT(*) INTO v_itens FROM item_pedido WHERE id_pedido=p_pedido;
  IF v_itens >= 100 THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30010, MESSAGE_TEXT='Limite de 100 itens distintos por pedido'; END IF;
  INSERT INTO item_pedido(id_pedido,id_produto,quantidade,preco_unitario) VALUES(p_pedido,p_produto,p_quantidade,v_preco);
  COMMIT;
END$$
DELIMITER ;
GRANT EXECUTE ON PROCEDURE loja.sp_adicionar_item TO 'loja_api'@'%';
