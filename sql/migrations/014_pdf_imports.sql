CREATE TABLE pdf_imports (
    job_id INT AUTO_INCREMENT PRIMARY KEY,
    offering_id INT NOT NULL,
    created_by INT NOT NULL,
    kind ENUM('ASSIGNMENT', 'QUIZ') NOT NULL,
    status ENUM('QUEUED', 'PROCESSING', 'READY', 'FAILED', 'EXPIRED', 'SAVED') NOT NULL DEFAULT 'QUEUED',
    schema_version INT NOT NULL DEFAULT 1,
    version INT NOT NULL DEFAULT 1,
    attempts INT NOT NULL DEFAULT 0,
    lease_token CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NULL,
    lease_expires_at DATETIME(6) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
    expires_at DATETIME(6) NOT NULL,
    source_key CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NULL,
    source_name VARCHAR(255) NULL,
    source_size INT NULL,
    source_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
    preview JSON NULL,
    issues JSON NULL,
    failure_code VARCHAR(64) NULL,
    retryable BOOLEAN NOT NULL DEFAULT FALSE,
    group_plan JSON NULL,
    roster_fingerprint CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
    create_key VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    create_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    confirm_key VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NULL,
    confirm_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
    draft_id INT NULL,
    receipt JSON NULL,
    UNIQUE KEY UQ_pdf_imports_create (offering_id, created_by, create_key),
    UNIQUE KEY UQ_pdf_imports_source (source_key),
    KEY IX_pdf_imports_queue (status, lease_expires_at, job_id),
    KEY IX_pdf_imports_expiry (expires_at, job_id),
    CONSTRAINT FK_pdf_imports_offering FOREIGN KEY (offering_id) REFERENCES course_offerings (offering_id),
    CONSTRAINT FK_pdf_imports_actor FOREIGN KEY (created_by) REFERENCES users (user_id),
    CONSTRAINT CK_pdf_imports_saved CHECK (
        (status = 'SAVED' AND confirm_key IS NOT NULL AND confirm_hash IS NOT NULL
            AND draft_id IS NOT NULL AND receipt IS NOT NULL)
        OR (status <> 'SAVED' AND confirm_key IS NULL AND confirm_hash IS NULL
            AND draft_id IS NULL AND receipt IS NULL)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;
