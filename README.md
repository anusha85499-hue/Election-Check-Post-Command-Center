# Election Check Post Command Centre

## Live demo

[https://anusha85499-hue.github.io/Election-Check-Post-Command-Center/demo/](https://anusha85499-hue.github.io/Election-Check-Post-Command-Center/demo/)

The root address https://anusha85499-hue.github.io/Election-Check-Post-Command-Center/ is the blank build, kept to show the system starting from scratch.

The demonstration logins are listed below.

PS-04, District Innovation Hackathon 2026. A GIS-enabled election check post
management system for Shivamogga District Police. Fictional demonstration data only.

## What is in this repository

- `index.html` is the whole application as a single self-contained file. Open it
  in a browser and it runs, with no install and no server. The seeded copy to
  demonstrate is `demo/index.html`, and GitHub Pages serves it at
  https://anusha85499-hue.github.io/Election-Check-Post-Command-Center/demo/.
- `flask-app/` is the same application as a real Flask and SQLite project, which
  is the source of record. Run instructions are in `flask-app/README.md`.

## Logins

All four accounts use the password `prtvi@1234590`.

- `anusha.sp` is SP. Whole district, manages check posts and officers.
- `anusha.dysp` is Dy.SP. Same as SP.
- `anusha.psi` is PSI. District read and report review only.
- `anusha.officer` is Check Post Officer. Own post, own reports, own vehicle checks.

The officer account finds its post by officer name, so add an officer called
exactly "Ravi Kumar S" and assign them to a post.

## Running the Flask version

    cd flask-app
    python -m venv venv
    venv\Scripts\activate          (Windows)  or  source venv/bin/activate  (macOS, Linux)
    pip install -r requirements.txt
    python app.py

Then open http://127.0.0.1:5000.

It starts empty. For the twelve post demonstration district, run
`python seed.py --with-sample-data` once.

## Honest scope

Working prototype on fictional seeded data. No field deployment, no real police
data, no evaluation yet. Passwords in the single file version are demonstration
credentials held in the page; the Flask version hashes them and enforces roles on
the server. The map basemap needs an internet connection; everything else works
without one.
