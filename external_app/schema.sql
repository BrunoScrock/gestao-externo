-- =============================================================================
-- DATAPGE · SISTEMA EXTERNO DE PRIMEIRO ACESSO E ASSINATURA (PGE/PR)
-- MySQL 8 | utf8mb4 | utf8mb4_unicode_ci | Cloud SQL
-- Banco dedicado: gestao_externo (mesma instância do gestao_lotacoes)
-- Nenhuma chave original, OTP ou sessão em texto puro é armazenada.
-- =============================================================================
CREATE DATABASE IF NOT EXISTS `gestao_externo`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `gestao_externo`;

CREATE TABLE IF NOT EXISTS `pre_cadastro` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `codigo` CHAR(36) NOT NULL,
  `nome` VARCHAR(255) NOT NULL,
  `cpf` CHAR(11) NOT NULL,
  `setor_sigla` VARCHAR(50) NOT NULL,
  `setor_nome` VARCHAR(255) DEFAULT NULL,
  `email_externo` VARCHAR(255) NOT NULL,
  `criado_por` VARCHAR(255) NOT NULL,
  `status` VARCHAR(40) NOT NULL,
  `correcao_pendente` TINYINT(1) NOT NULL DEFAULT 0,
  `confirmado_em` DATETIME DEFAULT NULL,
  `concluido_em` DATETIME DEFAULT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_pre_cadastro_codigo` (`codigo`),
  INDEX `idx_pre_cadastro_cpf` (`cpf`),
  INDEX `idx_pre_cadastro_email` (`email_externo`),
  INDEX `idx_pre_cadastro_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `token_acesso` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT NOT NULL,
  `token_hash` CHAR(64) NOT NULL,
  `finalidade` VARCHAR(30) NOT NULL DEFAULT 'PRIMEIRO_ACESSO',
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `expira_em` DATETIME NOT NULL,
  `consumido_em` DATETIME DEFAULT NULL,
  `invalidado_em` DATETIME DEFAULT NULL,
  `motivo_invalidacao` VARCHAR(80) DEFAULT NULL,
  `ip_criacao` VARCHAR(64) DEFAULT NULL,
  UNIQUE KEY `uk_token_hash` (`token_hash`),
  INDEX `idx_token_pre_cadastro` (`pre_cadastro_id`),
  CONSTRAINT `fk_token_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `sessao` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT NOT NULL,
  `token_id` BIGINT DEFAULT NULL,
  `sessao_hash` CHAR(64) NOT NULL,
  `csrf_token` CHAR(64) NOT NULL,
  `ip_hash` CHAR(64) NOT NULL,
  `user_agent_hash` CHAR(64) NOT NULL,
  `criada_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `ultima_atividade_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `expira_em` DATETIME NOT NULL,
  `expira_absoluta_em` DATETIME NOT NULL,
  `fator_extra_verificado_em` DATETIME DEFAULT NULL,
  `encerrada_em` DATETIME DEFAULT NULL,
  `motivo_encerramento` VARCHAR(80) DEFAULT NULL,
  UNIQUE KEY `uk_sessao_hash` (`sessao_hash`),
  INDEX `idx_sessao_pre_cadastro` (`pre_cadastro_id`),
  CONSTRAINT `fk_sessao_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_sessao_token` FOREIGN KEY (`token_id`) REFERENCES `token_acesso` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `otp_acesso` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT NOT NULL,
  `codigo_hash` CHAR(64) NOT NULL,
  `expira_em` DATETIME NOT NULL,
  `tentativas` INT NOT NULL DEFAULT 0,
  `consumido_em` DATETIME DEFAULT NULL,
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX `idx_otp_pre_cadastro` (`pre_cadastro_id`),
  CONSTRAINT `fk_otp_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `solicitacao_correcao` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT NOT NULL,
  `justificativa` TEXT NOT NULL,
  `status` VARCHAR(30) NOT NULL DEFAULT 'ABERTA',
  `solicitado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `resolvida_em` DATETIME DEFAULT NULL,
  `resolvido_por` VARCHAR(255) DEFAULT NULL,
  `resposta` TEXT DEFAULT NULL,
  `ip_address` VARCHAR(64) DEFAULT NULL,
  INDEX `idx_correcao_pre_cadastro` (`pre_cadastro_id`),
  CONSTRAINT `fk_correcao_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Modelos jurídicos versionados: cada alteração de texto gera nova linha/versão.
CREATE TABLE IF NOT EXISTS `documento_modelo` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `codigo` VARCHAR(60) NOT NULL,
  `titulo` VARCHAR(255) NOT NULL,
  `versao` VARCHAR(20) NOT NULL,
  `conteudo_html` LONGTEXT NOT NULL,
  `sha256_conteudo` CHAR(64) NOT NULL,
  `modalidade_exigida` VARCHAR(40) NOT NULL DEFAULT 'A_DEFINIR',
  `obrigatorio` TINYINT(1) NOT NULL DEFAULT 1,
  `ativo` TINYINT(1) NOT NULL DEFAULT 1,
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_documento_codigo` (`codigo`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `documento_assinado` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT NOT NULL,
  `documento_modelo_id` BIGINT NOT NULL,
  `codigo_modelo` VARCHAR(60) NOT NULL,
  `titulo` VARCHAR(255) NOT NULL,
  `versao` VARCHAR(20) NOT NULL,
  `sha256_conteudo` CHAR(64) NOT NULL,
  `sha256_documento` CHAR(64) DEFAULT NULL,
  `gcs_path` VARCHAR(500) DEFAULT NULL,
  `uuid_verificacao` CHAR(36) DEFAULT NULL,
  `aceite_registrado_em` DATETIME DEFAULT NULL,
  `aceite_ip` VARCHAR(64) DEFAULT NULL,
  `aceite_user_agent` VARCHAR(500) DEFAULT NULL,
  `assinatura_status` VARCHAR(30) NOT NULL DEFAULT 'PENDENTE',
  `assinatura_modalidade` VARCHAR(60) DEFAULT NULL,
  `assinatura_provedor` VARCHAR(60) DEFAULT NULL,
  `assinatura_receipt` JSON DEFAULT NULL,
  `assinada_em` DATETIME DEFAULT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_doc_pre_cadastro_modelo` (`pre_cadastro_id`, `documento_modelo_id`),
  UNIQUE KEY `uk_doc_uuid_verificacao` (`uuid_verificacao`),
  CONSTRAINT `fk_doc_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_doc_modelo` FOREIGN KEY (`documento_modelo_id`) REFERENCES `documento_modelo` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `evento_auditoria` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT DEFAULT NULL,
  `ator_tipo` VARCHAR(30) NOT NULL,
  `ator_identificador` VARCHAR(255) DEFAULT NULL,
  `evento` VARCHAR(80) NOT NULL,
  `resultado` VARCHAR(20) NOT NULL DEFAULT 'SUCESSO',
  `detalhes` JSON DEFAULT NULL,
  `ip_address` VARCHAR(64) DEFAULT NULL,
  `user_agent` VARCHAR(500) DEFAULT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX `idx_audit_pre_cadastro` (`pre_cadastro_id`),
  INDEX `idx_audit_data` (`created_at`),
  CONSTRAINT `fk_audit_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `controle_tentativas` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `chave_hash` CHAR(64) NOT NULL,
  `tipo` VARCHAR(30) NOT NULL,
  `quantidade` INT NOT NULL DEFAULT 0,
  `primeira_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `ultima_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `bloqueado_ate` DATETIME DEFAULT NULL,
  UNIQUE KEY `uk_tentativas_chave` (`chave_hash`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `s2s_nonce` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `nonce` VARCHAR(64) NOT NULL,
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_s2s_nonce` (`nonce`),
  INDEX `idx_nonce_data` (`criado_em`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `integracao_outbox` (
  `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
  `pre_cadastro_id` BIGINT NOT NULL,
  `tipo_evento` VARCHAR(50) NOT NULL,
  `idempotency_key` VARCHAR(80) NOT NULL,
  `endpoint` VARCHAR(200) NOT NULL,
  `payload` JSON NOT NULL,
  `status` VARCHAR(20) NOT NULL DEFAULT 'PENDENTE',
  `tentativas` INT NOT NULL DEFAULT 0,
  `ultimo_erro` VARCHAR(500) DEFAULT NULL,
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `enviado_em` DATETIME DEFAULT NULL,
  UNIQUE KEY `uk_outbox_idempotency` (`idempotency_key`),
  INDEX `idx_outbox_status` (`status`),
  CONSTRAINT `fk_outbox_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
