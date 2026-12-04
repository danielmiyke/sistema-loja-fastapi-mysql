CREATE DATABASE IF NOT EXISTS loja CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE loja;

CREATE TABLE cliente (
  id_cliente INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  nome VARCHAR(150) NOT NULL,
  email VARCHAR(254) NOT NULL,
  criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_cliente_email UNIQUE (email),
  CONSTRAINT ck_cliente_nome CHECK (CHAR_LENGTH(TRIM(nome)) > 0),
  CONSTRAINT ck_cliente_email CHECK (CHAR_LENGTH(TRIM(email)) > 0)
) ENGINE=InnoDB;

CREATE TABLE produto (
  id_produto INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  nome VARCHAR(150) NOT NULL,
  preco_atual DECIMAL(12,2) NOT NULL,
  estoque INT UNSIGNED NOT NULL DEFAULT 0,
  situacao ENUM('ATIVO','INATIVO') NOT NULL DEFAULT 'ATIVO',
  CONSTRAINT ck_produto_nome CHECK (CHAR_LENGTH(TRIM(nome)) > 0),
  CONSTRAINT ck_produto_preco CHECK (preco_atual >= 0),
  CONSTRAINT ck_produto_estoque CHECK (estoque >= 0),
  CONSTRAINT ck_produto_situacao CHECK (situacao IN ('ATIVO','INATIVO'))
) ENGINE=InnoDB;

CREATE TABLE pedido (
  id_pedido INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  id_cliente INT UNSIGNED NOT NULL,
  situacao ENUM('ABERTO','CONFIRMADO','CANCELADO') NOT NULL DEFAULT 'ABERTO',
  criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  confirmado_em DATETIME(6) NULL,
  cancelado_em DATETIME(6) NULL,
  CONSTRAINT fk_pedido_cliente FOREIGN KEY (id_cliente) REFERENCES cliente(id_cliente) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT ck_pedido_estado CHECK (
    (situacao = 'ABERTO' AND confirmado_em IS NULL AND cancelado_em IS NULL) OR
    (situacao = 'CONFIRMADO' AND confirmado_em IS NOT NULL AND cancelado_em IS NULL) OR
    (situacao = 'CANCELADO' AND cancelado_em IS NOT NULL)
  ),
  CONSTRAINT ck_pedido_datas CHECK (
    (confirmado_em IS NULL OR confirmado_em >= criado_em) AND
    (cancelado_em IS NULL OR cancelado_em >= criado_em) AND
    (cancelado_em IS NULL OR confirmado_em IS NULL OR cancelado_em >= confirmado_em)
  ),
  INDEX ix_pedido_cliente (id_cliente, id_pedido),
  INDEX ix_pedido_periodo (situacao, confirmado_em)
) ENGINE=InnoDB;

CREATE TABLE item_pedido (
  id_pedido INT UNSIGNED NOT NULL,
  id_produto INT UNSIGNED NOT NULL,
  quantidade INT UNSIGNED NOT NULL,
  preco_unitario DECIMAL(12,2) NOT NULL,
  PRIMARY KEY (id_pedido,id_produto),
  CONSTRAINT fk_item_pedido FOREIGN KEY (id_pedido) REFERENCES pedido(id_pedido) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_item_produto FOREIGN KEY (id_produto) REFERENCES produto(id_produto) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT ck_item_quantidade CHECK (quantidade > 0),
  CONSTRAINT ck_item_preco CHECK (preco_unitario >= 0),
  INDEX ix_item_produto (id_produto,id_pedido)
) ENGINE=InnoDB;

DELIMITER $$
CREATE PROCEDURE sp_criar_pedido(IN p_cliente INT UNSIGNED)
SQL SECURITY DEFINER
BEGIN
  INSERT INTO pedido (id_cliente) VALUES (p_cliente);
  SELECT LAST_INSERT_ID() AS id_pedido;
END$$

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

CREATE PROCEDURE sp_remover_item(IN p_pedido INT UNSIGNED, IN p_produto INT UNSIGNED)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_estado VARCHAR(12) DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  SELECT situacao INTO v_estado FROM pedido WHERE id_pedido=p_pedido FOR UPDATE;
  IF v_estado IS NULL THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30001, MESSAGE_TEXT='Pedido inexistente'; END IF;
  IF v_estado <> 'ABERTO' THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30002, MESSAGE_TEXT='Pedido nao esta aberto'; END IF;
  DELETE FROM item_pedido WHERE id_pedido=p_pedido AND id_produto=p_produto;
  IF ROW_COUNT()=0 THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30005, MESSAGE_TEXT='Item inexistente'; END IF;
  COMMIT;
END$$

CREATE PROCEDURE sp_confirmar_pedido(IN p_pedido INT UNSIGNED)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_estado VARCHAR(12) DEFAULT NULL;
  DECLARE v_prod_estado VARCHAR(8);
  DECLARE v_prod INT UNSIGNED;
  DECLARE v_ultimo INT UNSIGNED DEFAULT 0;
  DECLARE v_qtd INT UNSIGNED;
  DECLARE v_estoque INT UNSIGNED;
  DECLARE v_msg VARCHAR(128);
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  -- Serializa todas as alteracoes deste pedido, inclusive seus itens.
  SELECT situacao INTO v_estado FROM pedido WHERE id_pedido=p_pedido FOR UPDATE;
  IF v_estado IS NULL THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30001, MESSAGE_TEXT='Pedido inexistente'; END IF;
  IF v_estado <> 'ABERTO' THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30002, MESSAGE_TEXT='Pedido nao esta aberto'; END IF;
  SELECT MIN(id_produto) INTO v_prod FROM item_pedido WHERE id_pedido=p_pedido;
  IF v_prod IS NULL THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30006, MESSAGE_TEXT='Pedido sem itens'; END IF;
  WHILE v_prod IS NOT NULL DO
    SELECT quantidade INTO v_qtd FROM item_pedido WHERE id_pedido=p_pedido AND id_produto=v_prod;
    -- Leitura bloqueante da versao atual, em ordem crescente de PK.
    SELECT estoque,situacao INTO v_estoque,v_prod_estado FROM produto WHERE id_produto=v_prod FOR UPDATE;
    IF v_prod_estado <> 'ATIVO' THEN
      SET v_msg=CONCAT('Produto inativo: ',v_prod);
      SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30004, MESSAGE_TEXT=v_msg;
    END IF;
    IF v_estoque < v_qtd THEN
      SET v_msg=CONCAT('Estoque insuficiente para produto ',v_prod);
      SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30008, MESSAGE_TEXT=v_msg;
    END IF;
    UPDATE produto SET estoque=estoque-v_qtd WHERE id_produto=v_prod AND estoque>=v_qtd;
    IF ROW_COUNT()<>1 THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30008, MESSAGE_TEXT='Estoque insuficiente'; END IF;
    SET v_ultimo=v_prod;
    SELECT MIN(id_produto) INTO v_prod FROM item_pedido WHERE id_pedido=p_pedido AND id_produto>v_ultimo;
  END WHILE;
  UPDATE pedido SET situacao='CONFIRMADO',confirmado_em=UTC_TIMESTAMP(6) WHERE id_pedido=p_pedido;
  COMMIT;
END$$

CREATE PROCEDURE sp_cancelar_pedido(IN p_pedido INT UNSIGNED)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_estado VARCHAR(12) DEFAULT NULL;
  DECLARE v_prod INT UNSIGNED;
  DECLARE v_ultimo INT UNSIGNED DEFAULT 0;
  DECLARE v_qtd INT UNSIGNED;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  SELECT situacao INTO v_estado FROM pedido WHERE id_pedido=p_pedido FOR UPDATE;
  IF v_estado IS NULL THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30001, MESSAGE_TEXT='Pedido inexistente'; END IF;
  IF v_estado='CANCELADO' THEN SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30009, MESSAGE_TEXT='Pedido ja cancelado'; END IF;
  IF v_estado='CONFIRMADO' THEN
    SELECT MIN(id_produto) INTO v_prod FROM item_pedido WHERE id_pedido=p_pedido;
    WHILE v_prod IS NOT NULL DO
      SELECT quantidade INTO v_qtd FROM item_pedido WHERE id_pedido=p_pedido AND id_produto=v_prod;
      -- UPDATE bloqueia a linha e usa o estoque atual, mesmo se inativo.
      UPDATE produto SET estoque=estoque+v_qtd WHERE id_produto=v_prod;
      SET v_ultimo=v_prod;
      SELECT MIN(id_produto) INTO v_prod FROM item_pedido WHERE id_pedido=p_pedido AND id_produto>v_ultimo;
    END WHILE;
  END IF;
  UPDATE pedido SET situacao='CANCELADO',cancelado_em=UTC_TIMESTAMP(6) WHERE id_pedido=p_pedido;
  COMMIT;
END$$
DELIMITER ;
