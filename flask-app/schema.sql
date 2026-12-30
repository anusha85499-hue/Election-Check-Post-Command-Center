-- Election Check Post Command Centre - database schema
-- Shivamogga District Police (demonstration system, fictional data only)
--
-- The application starts empty: this file creates the tables only. The four login
-- accounts are created by db.create_empty_database() and by "python seed.py".
-- Run "python seed.py" to rebuild the database from scratch; it loads no sample
-- records unless you ask for them with --with-sample-data.

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS vehicle_checks;
DROP TABLE IF EXISTS activity_logs;
DROP TABLE IF EXISTS alerts;
DROP TABLE IF EXISTS reports;
DROP TABLE IF EXISTS officers;
DROP TABLE IF EXISTS check_posts;
DROP TABLE IF EXISTS users;

-- 1. users ------------------------------------------------------------
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('sp', 'dysp', 'psi', 'officer')),
    officer_id    INTEGER REFERENCES officers(id) ON DELETE SET NULL,
    created_at    TEXT NOT NULL
);

-- 2. check_posts ------------------------------------------------------
CREATE TABLE check_posts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    code           TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    location       TEXT NOT NULL,
    latitude       REAL NOT NULL,
    longitude      REAL NOT NULL,
    police_station TEXT NOT NULL,
    contact_number TEXT,
    status         TEXT NOT NULL DEFAULT 'Active'
                   CHECK (status IN ('Active', 'Inactive', 'Maintenance')),
    notes          TEXT,
    last_updated   TEXT NOT NULL,
    is_demo        INTEGER NOT NULL DEFAULT 0
);

-- 3. officers ---------------------------------------------------------
CREATE TABLE officers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    code           TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    designation    TEXT NOT NULL,
    police_station TEXT NOT NULL,
    contact_number TEXT,
    duty_status    TEXT NOT NULL DEFAULT 'On Duty'
                   CHECK (duty_status IN ('On Duty', 'Off Duty', 'Leave')),
    check_post_id  INTEGER REFERENCES check_posts(id) ON DELETE SET NULL,
    created_at     TEXT NOT NULL
);

-- 4. reports ----------------------------------------------------------
CREATE TABLE reports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT NOT NULL UNIQUE,
    check_post_id INTEGER NOT NULL REFERENCES check_posts(id) ON DELETE CASCADE,
    officer_id    INTEGER NOT NULL REFERENCES officers(id) ON DELETE CASCADE,
    report_date   TEXT NOT NULL,
    category      TEXT NOT NULL CHECK (category IN
                  ('Daily Status Report', 'Maintenance Report', 'General Update', 'Incident Report')),
    description   TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'Submitted'
                  CHECK (status IN ('Pending', 'Submitted', 'Reviewed')),
    review_notes  TEXT,
    reviewed_by   TEXT,
    reviewed_at   TEXT,
    created_at    TEXT NOT NULL
);

-- 5. alerts -----------------------------------------------------------
CREATE TABLE alerts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_type    TEXT NOT NULL CHECK (alert_type IN
                  ('Inactive Check Post', 'Pending Report', 'Maintenance',
                   'Unassigned Officer', 'System Update')),
    message       TEXT NOT NULL,
    priority      TEXT NOT NULL DEFAULT 'Medium'
                  CHECK (priority IN ('Critical', 'High', 'Medium', 'Low')),
    check_post_id INTEGER REFERENCES check_posts(id) ON DELETE SET NULL,
    is_read       INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

-- 6. vehicle_checks ---------------------------------------------------
-- The photo is not stored in this table. It is written to
-- static/uploads/vehicle_checks/ and only its path and size are kept here.
CREATE TABLE vehicle_checks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    check_post_id INTEGER NOT NULL REFERENCES check_posts(id) ON DELETE CASCADE,
    officer_id    INTEGER NOT NULL REFERENCES officers(id) ON DELETE CASCADE,
    vehicle_number TEXT NOT NULL,
    vehicle_type  TEXT NOT NULL CHECK (vehicle_type IN
                  ('Two-wheeler', 'Car / Jeep', 'Auto-rickshaw', 'Goods lorry',
                   'Bus / Minibus', 'Tractor', 'Other')),
    checked_at    TEXT NOT NULL,
    remarks       TEXT,
    photo_path    TEXT,
    photo_bytes   INTEGER NOT NULL DEFAULT 0,
    photo_width   INTEGER NOT NULL DEFAULT 0,
    photo_height  INTEGER NOT NULL DEFAULT 0,
    created_by    TEXT,
    created_at    TEXT NOT NULL
);

-- 7. activity_logs ----------------------------------------------------
CREATE TABLE activity_logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    actor         TEXT NOT NULL,
    action_type   TEXT NOT NULL CHECK (action_type IN
                  ('checkpost_created', 'checkpost_updated', 'checkpost_status',
                   'checkpost_deleted', 'officer_added', 'officer_assigned',
                   'officer_updated', 'officer_removed', 'report_submitted',
                   'report_reviewed', 'alert_acknowledged', 'vehicle_check',
                   'vehicle_check_deleted', 'login')),
    description   TEXT NOT NULL,
    check_post_id INTEGER REFERENCES check_posts(id) ON DELETE SET NULL,
    created_at    TEXT NOT NULL
);

CREATE INDEX idx_reports_post     ON reports(check_post_id);
CREATE INDEX idx_reports_officer  ON reports(officer_id);
CREATE INDEX idx_reports_date     ON reports(report_date);
CREATE INDEX idx_officers_post    ON officers(check_post_id);
CREATE INDEX idx_alerts_read      ON alerts(is_read);
CREATE INDEX idx_activity_created ON activity_logs(created_at);
CREATE INDEX idx_vehicle_post     ON vehicle_checks(check_post_id);
CREATE INDEX idx_vehicle_officer  ON vehicle_checks(officer_id);
CREATE INDEX idx_vehicle_checked  ON vehicle_checks(checked_at);
