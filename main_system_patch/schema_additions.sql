-- =============================================================================
-- ALTERAÇÕES ADITIVAS NO GESTÃO DE LOTAÇÃO (DATAPGE v2.3)
-- Executar no banco `gestao_lotacoes`. Nenhuma tabela existente é alterada.
-- Perfil RH: inserir/atualizar em `acessos_sistema` com perfil='rh'
-- (a coluna já é VARCHAR(30); não requer DDL).
-- =============================================================================
USE `gestao_lotacoes`;

CREATE TABLE IF NOT EXISTS `pre_cadastro` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `codigo_externo` CHAR(36) NOT NULL COMMENT 'UUID gerado pelo RH e compartilhado com o sistema externo',
    `nome` VARCHAR(255) NOT NULL,
    `cpf` CHAR(11) NOT NULL,
    `setor_id` INT DEFAULT NULL,
    `setor_sigla` VARCHAR(50) NOT NULL,
    `email_externo` VARCHAR(255) NOT NULL,
    `status` VARCHAR(40) NOT NULL DEFAULT 'PRE_CADASTRO_REALIZADO',
    `criado_por` VARCHAR(255) NOT NULL,
    `correcao_pendente` TINYINT(1) NOT NULL DEFAULT 0,
    `data_convite` DATETIME DEFAULT NULL,
    `data_conclusao` DATETIME DEFAULT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY `uk_pre_cadastro_codigo_externo` (`codigo_externo`),
    INDEX `idx_pre_cadastro_cpf` (`cpf`),
    INDEX `idx_pre_cadastro_status` (`status`),
    INDEX `idx_pre_cadastro_setor` (`setor_id`),
    CONSTRAINT `fk_pre_cadastro_setor` FOREIGN KEY (`setor_id`) REFERENCES `setor` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `pre_cadastro_documento` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `pre_cadastro_id` INT NOT NULL,
    `codigo_externo_documento` CHAR(36) NOT NULL COMMENT 'UUID de verificação pública',
    `codigo_modelo` VARCHAR(60) NOT NULL,
    `titulo` VARCHAR(255) NOT NULL,
    `versao` VARCHAR(20) NOT NULL,
    `modalidade` VARCHAR(60) DEFAULT NULL,
    `sha256_documento` CHAR(64) NOT NULL,
    `gcs_path` VARCHAR(500) NOT NULL,
    `receipt_json` JSON DEFAULT NULL,
    `assinada_em` DATETIME DEFAULT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY `uk_pcd_uuid` (`codigo_externo_documento`),
    UNIQUE KEY `uk_pcd_pre_cadastro_modelo` (`pre_cadastro_id`, `codigo_modelo`, `versao`),
    CONSTRAINT `fk_pcd_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `pre_cadastro_correcao` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `pre_cadastro_id` INT NOT NULL,
    `justificativa` TEXT NOT NULL,
    `status` VARCHAR(30) NOT NULL DEFAULT 'ABERTA',
    `solicitado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `resolvida_em` DATETIME DEFAULT NULL,
    `resolvido_por` VARCHAR(255) DEFAULT NULL,
    `resposta` TEXT DEFAULT NULL,
    INDEX `idx_pcc_pre_cadastro` (`pre_cadastro_id`),
    CONSTRAINT `fk_pcc_pre_cadastro` FOREIGN KEY (`pre_cadastro_id`) REFERENCES `pre_cadastro` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Anti-replay de requisições S2S recebidas do sistema externo
CREATE TABLE IF NOT EXISTS `s2s_nonce_integracao` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `nonce` VARCHAR(64) NOT NULL,
    `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY `uk_s2s_nonce_integracao` (`nonce`),
    INDEX `idx_s2s_nonce_integracao_data` (`criado_em`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Exemplo (ajustar e-mail do servidor de conta do RH):
-- INSERT INTO acessos_sistema (email, perfil, atribuido_por)
-- VALUES ('rh@pge.pr.gov.br', 'rh', 'master@pge.pr.gov.br')
-- ON DUPLICATE KEY UPDATE perfil = IF(perfil = 'master', perfil, 'rh');
