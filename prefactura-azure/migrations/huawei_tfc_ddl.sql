CREATE TABLE IF NOT EXISTS `huawei-tfc-billing_period` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `period` CHAR(7) NOT NULL,
  `period_date` DATE NOT NULL,
  `period_year` INT NOT NULL,
  `period_month` INT NOT NULL,
  `source` ENUM('DETAIL', 'HISTORICAL') NOT NULL,
  `default_margin_pct` DECIMAL(6,4) NULL,
  `margin_overrides` JSON NULL,
  `source_filename` VARCHAR(255) NULL,
  `file_sha256` CHAR(64) NULL,
  `row_count` INT NULL,
  `loaded_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `huawei_tfc_uq_period` (`period`),
  KEY `huawei_tfc_ix_year` (`period_year`),
  CONSTRAINT `huawei_tfc_ck_period_month`
    CHECK (`period_month` BETWEEN 1 AND 12),
  CONSTRAINT `huawei_tfc_ck_default_margin`
    CHECK (`default_margin_pct` IS NULL OR
      (`default_margin_pct` >= 0 AND `default_margin_pct` < 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `huawei-tfc-bill_detail` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `period_id` INT NOT NULL,
  `row_number` INT NOT NULL,
  `customer_id` VARCHAR(64) NOT NULL,
  `account_name` VARCHAR(150) COLLATE utf8mb4_bin NOT NULL,
  `partner_account_name` VARCHAR(150) NULL,
  `product_type` VARCHAR(150) NULL,
  `product_name` VARCHAR(255) NULL,
  `product_id` VARCHAR(100) NULL,
  `billing_item` VARCHAR(100) NULL,
  `region` VARCHAR(100) NULL,
  `unit_price` DECIMAL(28,10) NULL,
  `usage_amount` DECIMAL(30,10) NULL,
  `usage_unit` VARCHAR(50) NULL,
  `customer_expenditure_usd` DECIMAL(28,10) NOT NULL,
  `coupons_used_usd` DECIMAL(28,10) NOT NULL,
  `amount_after_coupons_usd` DECIMAL(28,10) NOT NULL,
  `settlement_type` VARCHAR(50) NULL,
  `settlement_discount_pct` DECIMAL(6,4) NULL,
  `pretax_amount_usd` DECIMAL(28,10) NOT NULL,
  `tax_amount_usd` DECIMAL(28,10) NOT NULL,
  `amount_due_usd` DECIMAL(28,10) NOT NULL,
  `margin_pct_applied` DECIMAL(6,4) NOT NULL,
  `ingreso_usd` DECIMAL(28,10) NOT NULL,
  `start_time_raw` VARCHAR(40) NULL,
  `end_time_raw` VARCHAR(40) NULL,
  `extra_json` JSON NULL,
  PRIMARY KEY (`id`),
  KEY `huawei_tfc_ix_bd_acc` (`period_id`, `account_name`),
  KEY `huawei_tfc_ix_bd_prod` (`period_id`, `product_type`),
  CONSTRAINT `huawei_tfc_fk_bd_period`
    FOREIGN KEY (`period_id`) REFERENCES `huawei-tfc-billing_period` (`id`)
    ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `huawei-tfc-period_account_summary` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `period_id` INT NOT NULL,
  `account_name` VARCHAR(150) COLLATE utf8mb4_bin NOT NULL,
  `customer_id` VARCHAR(64) NULL,
  `ingreso_usd` DECIMAL(28,10) NOT NULL,
  `costo_usd` DECIMAL(28,10) NOT NULL,
  `margin_pct_applied` DECIMAL(6,4) NULL,
  `row_count` INT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `huawei_tfc_uq_pas` (`period_id`, `account_name`),
  CONSTRAINT `huawei_tfc_ck_pas_margin`
    CHECK (`margin_pct_applied` IS NULL OR
      (`margin_pct_applied` >= 0 AND `margin_pct_applied` < 1)),
  CONSTRAINT `huawei_tfc_fk_pas_period`
    FOREIGN KEY (`period_id`) REFERENCES `huawei-tfc-billing_period` (`id`)
    ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `huawei-tfc-period_summary` (
  `period_id` INT NOT NULL,
  `ingresos_usd` DECIMAL(28,10) NOT NULL,
  `costos_usd` DECIMAL(28,10) NOT NULL,
  `margen` DECIMAL(14,10) NULL,
  `account_count` INT NULL,
  `calculated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`period_id`),
  CONSTRAINT `huawei_tfc_fk_ps_period`
    FOREIGN KEY (`period_id`) REFERENCES `huawei-tfc-billing_period` (`id`)
    ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
