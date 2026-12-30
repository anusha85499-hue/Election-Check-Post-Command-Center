# Election Check Post Command Centre

Shivamogga District Police &middot; demonstration system for problem statement PS-04.

A working web application for managing election check posts: GIS map, check post and
officer management, vehicle checks with a photo taken at the post, reports with
review, alerts, six live charts, an activity timeline and four roles.

**The system starts empty.** There are no sample check posts, officers, reports,
alerts, vehicle checks or activity rows, so every count reads 0 until something is
added. **All data is fictional demonstration data. The coordinates are approximate
town positions used to place map markers, not real police deployment locations.**

---

## 1. Run it on Windows (PowerShell)

Unzip the folder, then run these one at a time. Copy and paste each line.

```
cd path\to\election_check_post_command_centre
python -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000** in your browser.

Leave the terminal window open while you use the app. To stop it, click into the
terminal and press `Ctrl + C`.

The `Set-ExecutionPolicy` line is safe: it only affects that one terminal window and
lets the virtual environment start.

There is no seed step. On the first start the app creates `database/checkpost.db`
with the four login accounts and nothing else.

### Shortcut

There is also `run_windows.bat`. Double click it and it does all of the above, then
opens the browser for you. Use this if you do not want to type commands.

### macOS or Linux

```
cd election_check_post_command_centre
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

---

## 2. Logins

Every account uses the password **`prtvi@1234590`**. Pick the matching role on the
login page, then sign in. A valid username with the wrong role is refused with a
clear message that names the role that account belongs to.

| Username         | Password      | Role                | What they see                                                |
|------------------|---------------|---------------------|--------------------------------------------------------------|
| `anusha.sp`      | `prtvi@1234590` | SP                  | Whole district, every management page, review, vehicle checks |
| `anusha.dysp`    | `prtvi@1234590` | Dy.SP               | Whole district, every management page, review, vehicle checks |
| `anusha.psi`     | `prtvi@1234590` | PSI                 | District read only plus report review                        |
| `anusha.officer` | `prtvi@1234590` | Check Post Officer  | Their own post, own reports, vehicle checks and alerts        |

The login page also has four one click buttons that fill the role, the username and
the password for you.

### How the check post officer gets a post

`anusha.officer` is joined to an officer record by name. Sign in as the SP, add an
officer called exactly **Ravi Kumar S** under Officers, assign them to a check post,
and the officer login then shows that post. Until that officer record exists, the
officer login says so plainly instead of guessing.

### Roles and what each may do

* **SP and Dy.SP**: whole district, add/edit/delete check posts and officers, assign
  officers, file vehicle checks, review reports, read the map, analytics, alerts and
  activity log.
* **PSI**: read every district page (check posts, officers, vehicle checks, reports,
  map, analytics, activity) and review reports. No adding, editing, deleting or
  filing vehicle checks.
* **Check post officer**: their own check post, their own reports, their own vehicle
  checks and the alerts that affect their post.

The permission matrix is enforced on the server for every page and every action, not
only in the templates. A refused page returns a 403 with a plain explanation.

---

## 3. Empty start, and the optional seed script

The application does not load any sample data and never runs the seed script by
itself.

* `python app.py` with no database builds an empty one: the six tables plus the four
  login accounts. Nothing else. Every dashboard count, chart, map marker, table and
  timeline starts empty and says **No data yet**.
* `python seed.py` is there if you ever want to rebuild the database from scratch.
  It removes the old file and creates a fresh empty one. Add `--with-sample-data` if
  you want a small set of fictional rows to demonstrate with:

  ```
  python seed.py                      # empty again, four accounts only
  python seed.py --with-sample-data   # optional demonstration rows
  ```

Signing in is not written to the activity timeline, so the log really does start at
zero.

SP and Dy.SP also have **Clear all data and start empty** in the account menu, which
wipes every record and photo without touching the login accounts.

---

## 4. Dark mode

The app opens in dark mode, which is the default theme chosen for this project. The
sun button in the top bar switches to light mode and the moon button switches back,
and the choice is remembered in the browser. Charts, tables, forms, modals, the map
controls and popups all follow the theme; the six charts redraw in the new palette.

---

## 5. Vehicle checks

Vehicle Checks is a full module of its own, on the sidebar for every role:

* **Add**: check post, vehicle number, vehicle type, officer, date and time, remarks,
  and a photo.
* **Photo**: taken with the device camera or picked from the gallery. The page
  resizes it to 1280 pixels on the long edge and re-encodes it as JPEG before it is
  sent, so a phone photo of several megabytes arrives as a small file. A preview
  shows the compressed size and pixel dimensions before you save.
* **Where the photo lives**: the server writes it to
  `static/uploads/vehicle_checks/` and SQLite stores only the relative path, the byte
  size and the pixel dimensions. No base64 blob is stored in the database.
* **List**: search, check post, vehicle type, officer and date range filters, with a
  thumbnail of each photo.
* **View**: the record, the remarks and the stored photo read back from disk.
* **Delete**: an SP or Dy.SP can delete any record; a check post officer can delete
  their own. The photo file is deleted with the record.

A vehicle check belongs to a check post, so the officer form fills in their own post
and their own officer record. If there is no check post or no officer yet, the form
says what to add first instead of failing.

---

## 6. What is in the folder

```
election_check_post_command_centre/
  app.py               all Flask routes (login, dashboards, CRUD, vehicle checks, map, charts API)
  db.py                SQLite helper, the four accounts, and the empty database builder
  seed.py              optional rebuild script (empty by default, --with-sample-data)
  schema.sql           the seven tables and their relationships
  requirements.txt     Flask and Werkzeug only
  run_windows.bat      double click launcher for Windows
  README.md            this file
  database/            created on first run; holds checkpost.db
  templates/           Jinja pages: login, dashboards, management, vehicle checks, map, workflow
  static/
    css/style.css      the command centre theme, dark and light
    js/app.js          sidebar, theme, confirm dialog, password toggle, demo logins
    js/charts.js       the six Chart.js charts, fed from /api/charts, with empty states
    js/vehicle-photo.js  camera/gallery capture and in-browser photo compression
    uploads/vehicle_checks/   vehicle check photos written by the server
    vendor/            Bootstrap 5, Bootstrap Icons, Chart.js and Leaflet, stored
                       locally so the pages work without an internet connection
```

---

## 7. Pages

* **Login** with a role selector, show/hide password and the four demonstration logins.
* **District dashboard**: twelve statistic cards (check posts by status, officers,
  unassigned officers, vehicle checks, reports, alerts), six charts, alerts, recent
  activity, posts needing attention and the latest vehicle checks.
* **Check post officer dashboard**: assigned post with a status update, own reports,
  own vehicle checks, alerts for the post and a small map.
* **GIS map**: the Shivamogga district boundary shaded and outlined, with every check
  post as a coloured marker inside it (green active, red inactive, orange
  maintenance). A Map layers panel has a tick box, colour, description and live count
  per layer, and the ticks really filter the markers. Popups show name, coordinates,
  jurisdiction, officer and status, with a legend, search and station filters.
* **Check post management**: table with all columns, search, status filter, station
  filter, pagination, add, edit, view, delete (SP and Dy.SP; PSI reads).
* **Officer management**: add, edit, view, remove and assign an officer to a post
  (SP and Dy.SP; PSI reads).
* **Vehicle checks**: list, add, view and delete, with the photo stored on disk.
* **Report management**: officers submit reports (or save a draft), SP, Dy.SP and PSI
  review them, change status, filter by date, category and status, print and export CSV.
* **Alerts**: inactive posts, maintenance, unassigned officers and system updates,
  with read/unread and priority.
* **Analytics**: the six charts at full size plus coverage tables for stations,
  report categories, vehicle types and officers.
* **System workflow**: the eight stage flowchart and the four role paths.
* **Activity log**: every action with actor and time.

Every statistic, chart, map marker and timeline row is read from SQLite on each page
load, so adding a check post, an officer, a report or a vehicle check updates the
dashboard counts, the map, the charts and the timeline straight away.

---

## 8. If something goes wrong

**`python` is not recognised.** Python is not installed, or it was installed without
PATH. Install it from python.org and tick *Add python.exe to PATH* on the first screen.
Then close the terminal, open a new one, and start again from `python -m venv venv`.

**Scripts are disabled / cannot be loaded because running scripts is disabled.** That is
the red message about `activate`. Run the `Set-ExecutionPolicy` line above, then run
`venv\Scripts\activate` again.

**Port 5000 is already in use.** Open `app.py`, find the last line, change `port=5000`
to `port=5001`, save, run `python app.py` again and use
`http://127.0.0.1:5001`.

**I want to start from empty again.** Use **Clear all data and start empty** in the
account menu, or delete `database/checkpost.db` and start the app again. Either way
the four logins stay.

**The map is grey.** The basemap comes from Esri, so it needs an internet connection.
Everything else in the application works without one, and the markers, legend,
popups and list still work if the tiles cannot load.

**A photo will not upload.** The page compresses the photo before sending it. If the
browser refuses to read the file, the record is still saved without a photo and the
view page says so; take the photo again from the form.

---

## 9. Notes for the submission

* Every statistic, chart, map marker and timeline row is read from SQLite on each
  page load. Nothing is hardcoded in the templates.
* Passwords are stored as Werkzeug hashes, sessions are signed cookies, every form
  carries a CSRF token, and every page checks the role on the server.
* Check post officers can only see and file against their own post; PSI can read the
  district and review reports but cannot change records.
* Vehicle check photos are files on disk. The database stores the path, size and
  dimensions only.
* Basemap tiles are served by Esri (dark gray canvas in dark mode, world street map in
  light mode) and need an internet connection. The district boundary comes from
  OpenStreetMap data.
* The database has seven tables: `users`, `check_posts`, `officers`, `reports`,
  `alerts`, `vehicle_checks` and `activity_logs`, linked by foreign keys.
* Coordinates, names, phone numbers and every report are fictional.
