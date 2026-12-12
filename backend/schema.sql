-- ============================================================================
-- SmartRoster MySQL 8.0.16+ Reference Schema
-- Minimum required MySQL version: 8.0.16 (for native enforced CHECK constraints)
-- 12 Core Tables + 3 Historical Snapshot Tables = 15 Tables
-- ============================================================================

CREATE TABLE IF NOT EXISTS pods (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    pod_lead_id INT NULL,
    description TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS employees (
    id INT AUTO_INCREMENT PRIMARY KEY,
    employee_code VARCHAR(20) NOT NULL UNIQUE,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    role_title ENUM('POD_LEAD', 'SENIOR_EXEC', 'EXEC', 'FLOATER') NOT NULL,
    pod_id INT NOT NULL,
    weekly_off_type ENUM('FIXED', 'ROTATIONAL_1', 'ROTATIONAL_2') NOT NULL DEFAULT 'FIXED',
    fixed_weekly_offs JSON NULL,
    required_weekly_offs_per_week SMALLINT NOT NULL DEFAULT 1,
    preferred_weekly_offs JSON NULL,
    preferred_shift ENUM('GENERAL', 'MORNING', 'EVENING', 'NIGHT') NOT NULL DEFAULT 'GENERAL',
    max_daily_workload DECIMAL(3, 2) NOT NULL DEFAULT 1.00,
    preferred_max_brands_per_day SMALLINT NOT NULL DEFAULT 2,
    is_rosterable BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    joined_on DATE NOT NULL,
    relieved_on DATE NULL,
    CONSTRAINT fk_employees_pod FOREIGN KEY (pod_id) REFERENCES pods(id) ON DELETE RESTRICT,
    CONSTRAINT ck_emp_max_daily_workload CHECK (max_daily_workload > 0.00 AND max_daily_workload <= 1.50),
    CONSTRAINT ck_emp_required_weekly_offs CHECK (required_weekly_offs_per_week >= 1 AND required_weekly_offs_per_week <= 3),
    CONSTRAINT ck_emp_preferred_max_brands CHECK (preferred_max_brands_per_day >= 1),
    INDEX idx_emp_pod_active (pod_id, is_active, is_rosterable)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE pods
    ADD CONSTRAINT fk_pods_pod_lead_id FOREIGN KEY (pod_lead_id) REFERENCES employees(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS brands (
    id INT AUTO_INCREMENT PRIMARY KEY,
    brand_code VARCHAR(16) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL UNIQUE,
    pod_id INT NOT NULL,
    resource_model ENUM('SINGLE_RESOURCE', 'MULTI_RESOURCE') NOT NULL,
    holiday_region VARCHAR(20) NOT NULL DEFAULT 'IN',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT fk_brands_pod FOREIGN KEY (pod_id) REFERENCES pods(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS brand_processes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    brand_id INT NOT NULL,
    process_name VARCHAR(100) NOT NULL,
    operating_rule ENUM('365_DAYS', 'DAILY_EX_HOLIDAYS', 'MON_SAT_EX_HOLIDAYS', 'MON_FRI_EX_HOLIDAYS', 'CUSTOM_DAYS') NOT NULL,
    custom_operating_days JSON NULL,
    observe_public_holidays BOOLEAN NOT NULL DEFAULT TRUE,
    shift_type ENUM('GENERAL', 'MORNING', 'EVENING', 'NIGHT', 'CUSTOM') NOT NULL DEFAULT 'GENERAL',
    shift_start_time TIME NOT NULL,
    shift_end_time TIME NOT NULL,
    min_staff_weekday SMALLINT NOT NULL DEFAULT 1,
    min_staff_weekend SMALLINT NOT NULL DEFAULT 1,
    min_staff_holiday SMALLINT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT fk_bp_brand FOREIGN KEY (brand_id) REFERENCES brands(id) ON DELETE RESTRICT,
    CONSTRAINT uq_brand_process UNIQUE (brand_id, process_name),
    CONSTRAINT ck_bp_non_zero_shift CHECK (shift_start_time <> shift_end_time),
    CONSTRAINT ck_bp_min_weekday CHECK (min_staff_weekday >= 0),
    CONSTRAINT ck_bp_min_weekend CHECK (min_staff_weekend >= 0),
    CONSTRAINT ck_bp_min_holiday CHECK (min_staff_holiday >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS employee_process_assignments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    employee_id INT NOT NULL,
    brand_process_id INT NOT NULL,
    assignment_role ENUM('PRIMARY', 'SECONDARY', 'SHARED') NOT NULL,
    workload_weight DECIMAL(3, 2) NOT NULL DEFAULT 1.00,
    priority_rank SMALLINT NOT NULL DEFAULT 1,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT fk_assign_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT,
    CONSTRAINT fk_assign_process FOREIGN KEY (brand_process_id) REFERENCES brand_processes(id) ON DELETE RESTRICT,
    CONSTRAINT uq_emp_process UNIQUE (employee_id, brand_process_id),
    CONSTRAINT ck_assign_workload_weight CHECK (workload_weight > 0.00 AND workload_weight <= 1.00),
    CONSTRAINT ck_assign_priority_rank CHECK (priority_rank >= 1),
    INDEX idx_assign_proc_active (brand_process_id, is_active, priority_rank)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS public_holidays (
    id INT AUTO_INCREMENT PRIMARY KEY,
    holiday_date DATE NOT NULL,
    name VARCHAR(120) NOT NULL,
    region VARCHAR(20) NOT NULL DEFAULT 'IN',
    CONSTRAINT uq_holiday_date_region UNIQUE (holiday_date, region)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS employee_time_off (
    id INT AUTO_INCREMENT PRIMARY KEY,
    employee_id INT NOT NULL,
    off_type ENUM('PLANNED_LEAVE', 'COMP_OFF', 'EMERGENCY_UNAVAILABLE') NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    status ENUM('APPROVED', 'PENDING', 'CANCELLED') NOT NULL DEFAULT 'APPROVED',
    reason VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_timeoff_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT,
    CONSTRAINT ck_timeoff_date_range CHECK (end_date >= start_date),
    INDEX idx_timeoff_emp_dates (employee_id, status, start_date, end_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS rosters (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_month VARCHAR(7) NOT NULL,
    version INT NOT NULL DEFAULT 1,
    parent_roster_id INT NULL,
    status ENUM('DRAFT', 'VALID', 'HAS_CONFLICTS', 'PUBLISHED') NOT NULL DEFAULT 'DRAFT',
    hard_conflict_count INT NOT NULL DEFAULT 0,
    soft_warning_count INT NOT NULL DEFAULT 0,
    generated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published_at DATETIME NULL,
    generated_by VARCHAR(100) NOT NULL DEFAULT 'Operations Manager',
    CONSTRAINT fk_rosters_parent FOREIGN KEY (parent_roster_id) REFERENCES rosters(id) ON DELETE SET NULL,
    CONSTRAINT uq_roster_month_version UNIQUE (roster_month, version),
    CONSTRAINT ck_roster_version_positive CHECK (version >= 1),
    CONSTRAINT ck_roster_hard_count CHECK (hard_conflict_count >= 0),
    CONSTRAINT ck_roster_soft_count CHECK (soft_warning_count >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_process_snapshots (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    brand_process_id INT NOT NULL,
    brand_id INT NOT NULL,
    pod_id INT NOT NULL,
    pod_name VARCHAR(100) NOT NULL,
    brand_code VARCHAR(16) NOT NULL,
    brand_name VARCHAR(100) NOT NULL,
    process_name VARCHAR(100) NOT NULL,
    resource_model ENUM('SINGLE_RESOURCE', 'MULTI_RESOURCE') NOT NULL,
    holiday_region VARCHAR(20) NOT NULL,
    operating_rule ENUM('365_DAYS', 'DAILY_EX_HOLIDAYS', 'MON_SAT_EX_HOLIDAYS', 'MON_FRI_EX_HOLIDAYS', 'CUSTOM_DAYS') NOT NULL,
    custom_operating_days JSON NULL,
    observe_public_holidays BOOLEAN NOT NULL,
    shift_type ENUM('GENERAL', 'MORNING', 'EVENING', 'NIGHT', 'CUSTOM') NOT NULL,
    shift_start_time TIME NOT NULL,
    shift_end_time TIME NOT NULL,
    min_staff_weekday SMALLINT NOT NULL,
    min_staff_weekend SMALLINT NOT NULL,
    min_staff_holiday SMALLINT NOT NULL,
    CONSTRAINT fk_rps_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_rps_bp FOREIGN KEY (brand_process_id) REFERENCES brand_processes(id) ON DELETE RESTRICT,
    CONSTRAINT fk_rps_brand FOREIGN KEY (brand_id) REFERENCES brands(id) ON DELETE RESTRICT,
    CONSTRAINT fk_rps_pod FOREIGN KEY (pod_id) REFERENCES pods(id) ON DELETE RESTRICT,
    CONSTRAINT uq_rps_roster_proc UNIQUE (roster_id, brand_process_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_employee_snapshots (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    employee_id INT NOT NULL,
    employee_code VARCHAR(20) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    role_title ENUM('POD_LEAD', 'SENIOR_EXEC', 'EXEC', 'FLOATER') NOT NULL,
    pod_id INT NOT NULL,
    weekly_off_type ENUM('FIXED', 'ROTATIONAL_1', 'ROTATIONAL_2') NOT NULL,
    fixed_weekly_offs JSON NULL,
    required_weekly_offs_per_week SMALLINT NOT NULL,
    preferred_weekly_offs JSON NULL,
    preferred_shift ENUM('GENERAL', 'MORNING', 'EVENING', 'NIGHT') NOT NULL,
    max_daily_workload DECIMAL(3, 2) NOT NULL,
    preferred_max_brands_per_day SMALLINT NOT NULL,
    is_rosterable BOOLEAN NOT NULL,
    is_active BOOLEAN NOT NULL,
    joined_on DATE NOT NULL,
    relieved_on DATE NULL,
    CONSTRAINT fk_res_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_res_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT,
    CONSTRAINT fk_res_pod FOREIGN KEY (pod_id) REFERENCES pods(id) ON DELETE RESTRICT,
    CONSTRAINT uq_res_roster_emp UNIQUE (roster_id, employee_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_assignment_snapshots (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    employee_id INT NOT NULL,
    brand_process_id INT NOT NULL,
    assignment_role ENUM('PRIMARY', 'SECONDARY', 'SHARED') NOT NULL,
    workload_weight DECIMAL(3, 2) NOT NULL,
    priority_rank SMALLINT NOT NULL,
    CONSTRAINT fk_ras_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_ras_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ras_bp FOREIGN KEY (brand_process_id) REFERENCES brand_processes(id) ON DELETE RESTRICT,
    CONSTRAINT uq_ras_roster_emp_proc UNIQUE (roster_id, employee_id, brand_process_id),
    CONSTRAINT ck_ras_workload_weight CHECK (workload_weight > 0.00 AND workload_weight <= 1.00)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_process_days (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    work_date DATE NOT NULL,
    brand_process_id INT NOT NULL,
    is_operating BOOLEAN NOT NULL,
    closed_reason ENUM('NONE', 'NON_OPERATING_WEEKDAY', 'PUBLIC_HOLIDAY') NOT NULL DEFAULT 'NONE',
    holiday_name VARCHAR(120) NULL,
    required_min_staff SMALLINT NOT NULL DEFAULT 0,
    CONSTRAINT fk_rpd_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_rpd_bp FOREIGN KEY (brand_process_id) REFERENCES brand_processes(id) ON DELETE RESTRICT,
    CONSTRAINT uq_rpd_roster_date_proc UNIQUE (roster_id, work_date, brand_process_id),
    CONSTRAINT ck_rpd_min_staff CHECK (required_min_staff >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_employee_days (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    work_date DATE NOT NULL,
    employee_id INT NOT NULL,
    day_status ENUM('WORKING', 'WEEKLY_OFF', 'PLANNED_LEAVE', 'COMP_OFF', 'UNAVAILABLE', 'HOLIDAY_OFF', 'IDLE_AVAILABLE') NOT NULL,
    off_source ENUM('NONE', 'FIXED', 'ROTATIONAL', 'TIME_OFF', 'ALL_PROCESSES_HOLIDAY') NOT NULL DEFAULT 'NONE',
    is_manual_override BOOLEAN NOT NULL DEFAULT FALSE,
    notes VARCHAR(255) NULL,
    CONSTRAINT fk_red_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_red_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT,
    CONSTRAINT uq_red_roster_date_emp UNIQUE (roster_id, work_date, employee_id),
    INDEX idx_red_roster_emp (roster_id, employee_id, work_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_allocations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    work_date DATE NOT NULL,
    brand_process_id INT NOT NULL,
    employee_id INT NOT NULL,
    workload_used DECIMAL(3, 2) NOT NULL,
    shift_start_time TIME NOT NULL,
    shift_end_time TIME NOT NULL,
    allocation_source ENUM('AUTO', 'MANUAL', 'RESOLUTION') NOT NULL DEFAULT 'AUTO',
    is_backup_allocation BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT fk_alloc_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_alloc_bp FOREIGN KEY (brand_process_id) REFERENCES brand_processes(id) ON DELETE RESTRICT,
    CONSTRAINT fk_alloc_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT,
    CONSTRAINT uq_alloc_roster_date_proc_emp UNIQUE (roster_id, work_date, brand_process_id, employee_id),
    CONSTRAINT ck_alloc_workload_used CHECK (workload_used > 0.00 AND workload_used <= 1.00),
    INDEX idx_alloc_roster_emp_date (roster_id, employee_id, work_date),
    INDEX idx_alloc_roster_proc_date (roster_id, brand_process_id, work_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS roster_conflicts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roster_id INT NOT NULL,
    conflict_date DATE NOT NULL,
    severity ENUM('MANDATORY', 'PREFERENCE') NOT NULL,
    conflict_type ENUM(
        'UNCOVERED_PROCESS',
        'UNDERSTAFFED',
        'LEAVE_CONFLICT',
        'WEEKLY_OFF_CONFLICT',
        'FIXED_WEEKLY_OFF_VIOLATED',
        'INSUFFICIENT_WEEKLY_OFFS',
        'EXCESS_WEEKLY_OFFS',
        'INCOMPATIBLE_SHIFT',
        'INSUFFICIENT_REST',
        'OVER_CAPACITY',
        'UNASSIGNED_ELIGIBILITY',
        'MULTI_BRAND_GAP',
        'CONSECUTIVE_DAYS_EXCEEDED',
        'PREFERENCE_VIOLATED'
    ) NOT NULL,
    brand_id INT NULL,
    brand_process_id INT NULL,
    employee_id INT NULL,
    message TEXT NOT NULL,
    suggested_resolutions JSON NULL,
    is_resolved BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT fk_conflict_roster FOREIGN KEY (roster_id) REFERENCES rosters(id) ON DELETE CASCADE,
    CONSTRAINT fk_conflict_brand FOREIGN KEY (brand_id) REFERENCES brands(id) ON DELETE SET NULL,
    CONSTRAINT fk_conflict_bp FOREIGN KEY (brand_process_id) REFERENCES brand_processes(id) ON DELETE SET NULL,
    CONSTRAINT fk_conflict_employee FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE SET NULL,
    INDEX idx_conflicts_roster_sev (roster_id, severity, is_resolved, conflict_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS users (id INT AUTO_INCREMENT PRIMARY KEY, full_name VARCHAR(120) NOT NULL, email VARCHAR(255) NOT NULL, password_hash VARCHAR(255) NOT NULL, role ENUM('ADMIN','MANAGER','VIEWER') NOT NULL DEFAULT 'VIEWER', is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE KEY uq_users_email (email)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
