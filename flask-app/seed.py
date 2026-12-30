"""Rebuild the database.

    python seed.py                     empty system: the four login accounts only
    python seed.py --with-sample-data  also loads a small set of demonstration rows

The application does NOT run this script when it starts. A missing database is
built empty by the app itself, so the normal start always begins with every
count at zero. Run this file only when you want to wipe the data and start again.

Every record this script can create is fictional.
"""
import os
import sys
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from db import ACCOUNTS, DEMO_PASSWORD, create_empty_database

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "database", "checkpost.db")


def stamp(days_ago=0, hours_ago=0):
    moment = datetime.now() - timedelta(days=days_ago, hours=hours_ago)
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def add_sample_data(conn):
    """Optional demonstration rows. Never called by the normal start."""
    posts = [
        ("CP-01", "Vinoba Nagar Check Post", "Vinoba Nagar main road, Shivamogga City", 13.9310, 75.5680, "Kote PS", "08182-220101", "Active"),
        ("CP-02", "Tunga Bridge Check Post", "Tunga bridge north end, Shivamogga City", 13.9905, 75.5450, "Kote PS", "08182-220102", "Active"),
        ("CP-03", "Bhadravati Bypass Check Post", "Bypass junction on NH-69, Bhadravati", 13.8430, 75.7020, "Bhadravati Town PS", "08182-266201", "Inactive"),
        ("CP-04", "Sagar Road Check Post", "Sagar road near bus stand, Shivamogga", 14.0110, 75.5240, "Doddapete PS", "08182-222301", "Maintenance"),
    ]
    for code, name, location, lat, lon, station, contact, status in posts:
        conn.execute(
            """INSERT INTO check_posts (code, name, location, latitude, longitude, police_station,
                                        contact_number, status, notes, last_updated, is_demo)
               VALUES (?,?,?,?,?,?,?,?,?,?,1)""",
            (code, name, location, lat, lon, station, contact, status,
             "Sample record created by seed.py --with-sample-data.", stamp(2)),
        )

    officers = [
        ("OFF-01", "Ravi Kumar S", "Police Constable", "Kote PS", "9480801015", "On Duty", 1),
        ("OFF-02", "Manjunath B", "Head Constable", "Kote PS", "9480801016", "On Duty", 2),
        ("OFF-03", "Shwetha R", "Police Sub-Inspector", "Bhadravati Town PS", "9480801017", "Off Duty", 3),
        ("OFF-04", "Girish Naik", "Police Constable", "Doddapete PS", "9480801018", "On Duty", None),
    ]
    for code, name, designation, station, contact, duty, post_id in officers:
        conn.execute(
            """INSERT INTO officers (code, name, designation, police_station, contact_number,
                                     duty_status, check_post_id, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (code, name, designation, station, contact, duty, post_id, stamp(1)),
        )

    # The check post officer login is joined to its officer record by name.
    conn.execute("UPDATE users SET officer_id = 1 WHERE username = 'anusha.officer'")

    conn.execute(
        """INSERT INTO reports (code, check_post_id, officer_id, report_date, category, description,
                                status, review_notes, reviewed_by, reviewed_at, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        ("RPT-0001", 1, 1, stamp(1)[:10], "Daily Status Report",
         "Vehicles checked through the day, papers verified, nothing seized.", "Reviewed",
         "Checked and closed.", "SP Vinay Hegde", stamp(0, 3), stamp(1)),
    )
    conn.execute(
        """INSERT INTO reports (code, check_post_id, officer_id, report_date, category, description,
                                status, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("RPT-0002", 2, 2, stamp(0)[:10], "General Update",
         "Bridge approach barrier repainted, reflectors replaced.", "Submitted", stamp(0, 5)),
    )

    conn.execute(
        """INSERT INTO alerts (alert_type, message, priority, check_post_id, is_read, created_at)
           VALUES (?,?,?,?,0,?)""",
        ("Inactive Check Post", "CP-03 Bhadravati Bypass was marked inactive.", "High", 3, stamp(0, 6)),
    )
    conn.execute(
        """INSERT INTO alerts (alert_type, message, priority, check_post_id, is_read, created_at)
           VALUES (?,?,?,?,0,?)""",
        ("Unassigned Officer", "Girish Naik (OFF-04) has no check post yet.", "Medium", None, stamp(0, 7)),
    )

    conn.execute(
        """INSERT INTO vehicle_checks (check_post_id, officer_id, vehicle_number, vehicle_type,
                                       checked_at, remarks, photo_path, photo_bytes, created_by, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (1, 1, "KA 14 AB 1234", "Car / Jeep", stamp(0, 4), "Licence, RC and insurance verified.",
         None, 0, "anusha.officer", stamp(0, 4)),
    )

    conn.execute(
        """INSERT INTO activity_logs (actor, action_type, description, check_post_id, created_at)
           VALUES (?,?,?,?,?)""",
        ("SP Vinay Hegde", "checkpost_created", "New check post CP-01 Vinoba Nagar Check Post registered", 1, stamp(2)),
    )


def main():
    with_sample = "--with-sample-data" in sys.argv
    if os.path.exists(DATABASE):
        os.remove(DATABASE)
        print("Removed the old database.")
    create_empty_database(DATABASE)
    print(f"Created {DATABASE} with the four login accounts and no operational records.")
    if with_sample:
        import sqlite3
        conn = sqlite3.connect(DATABASE)
        conn.execute("PRAGMA foreign_keys = ON")
        add_sample_data(conn)
        conn.commit()
        conn.close()
        print("Loaded the optional demonstration rows (--with-sample-data).")
    print("Logins: anusha.sp, anusha.dysp, anusha.psi, anusha.officer - password " + DEMO_PASSWORD)


if __name__ == "__main__":
    main()
