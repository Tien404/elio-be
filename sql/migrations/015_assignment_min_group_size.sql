ALTER TABLE assignments
    ADD COLUMN min_group_size INT NULL,
    ADD CONSTRAINT CK_assignments_min_group_size CHECK (
        min_group_size IS NULL OR (
            is_group_work = 1 AND max_group_size IS NOT NULL
            AND min_group_size BETWEEN 1 AND max_group_size
        )
    );
