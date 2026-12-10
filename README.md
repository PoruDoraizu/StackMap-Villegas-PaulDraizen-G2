# STACKMAP

**A Microcredential-to-Course Learning Outcome Equivalency Review Information System for College Students**

STACKMAP is a web-based information system for managing the evaluation of external
microcredentials for possible recognition toward college course requirements.
Students register earned microcredentials and submit equivalency requests; academic
evaluators map credential learning outcomes to course learning outcomes and record
decisions; administrators maintain programs, courses, issuers and accounts.

## Live site

**Deployment link:** https://stackmap-xtlh.onrender.com

Hosted on Render (free plan) with a Supabase PostgreSQL database and Supabase Storage. The free
plan sleeps after a period without visitors, so the first page can take up to a minute to load.

### Test accounts (test passwords only)

| Role | Username | Email | Password |
|---|---|---|---|
| Administrator | `admin_demo` | admin@stackmap.test | `StackMap-Demo-2026` |
| Academic Evaluator | `evaluator_demo` | evaluator@stackmap.test | `StackMap-Demo-2026` |
| Student | `student_demo` | student@stackmap.test | `StackMap-Demo-2026` |

You can log in with the username or the email. The student account already has four sample
microcredentials and one equivalency request in each status:

| Request | Course | Status |
|---|---|---|
| REQ-00001 | IT 221 Networking 1 | Approved: every course outcome covered |
| REQ-00002 | IT 314 Cloud Computing | Under review by `evaluator_demo`; CLO2 not yet covered |
| REQ-00003 | IT 225 Data Analytics Fundamentals | Submitted, waiting in the review queue |
| REQ-00004 | IT 331 Information Assurance and Security | Denied, with remarks and a recommendation |

## Technology stack

- Full-stack Django 6.1 (backend and Django templates)
- PostgreSQL / Supabase
- Pillow (profile photos), WhiteNoise (static files), python-dotenv (configuration)
- Supabase Storage through django-storages / boto3 (evidence files and profile photos)
- Render (hosting) with gunicorn as the production server

## Core feature: Microcredential Equivalency Review (Project Development 2)

The core feature is the full equivalency review flow, from a student's microcredential
to an evaluator's final decision.

```
Admin sets up catalog ─► Student registers microcredential ─► Student submits request
                                                                     │
      Student sees decision ◄─ Evaluator records decision ◄─ Evaluator maps outcomes ◄─ Evaluator starts review
```

| Step | Who | What happens |
|---|---|---|
| 1. Academic catalog | Administrator | Creates degree programs, courses, course learning outcomes (CLOs) and credential issuers (`/catalog/`). |
| 2. Register a microcredential | Student | Adds title, issuer, completion/expiry dates, learning hours, verification link, an evidence file (PDF/JPG/PNG, max 5 MB) and the credential's learning outcomes (`/microcredentials/`). |
| 3. Submit an equivalency request | Student | Picks one of their own microcredentials and an eligible course, and writes a justification (`/requests/new/`). |
| 4. Start review | Academic evaluator | Claims a submitted request from the review queue; it becomes *Under review* and is assigned to them. |
| 5. Map outcomes | Assigned evaluator | Links each credential outcome to a course outcome as *Fully*, *Partially* or *Minimally corresponds*, with remarks. |
| 6. Record decision | Assigned evaluator | Approves or denies with required remarks and an optional recommendation. |
| 7. History | Everyone with access | Every submission, edit, review start, mapping change and decision is logged with who and when. |

### CRUD operations

| Record | Create | Read | Update | Delete |
|---|---|---|---|---|
| Program, course, course outcome, issuer | Admin | Admin | Admin | Admin (blocked if in use; mark inactive instead) |
| Microcredential + its learning outcomes | Student (own) | Owner, evaluators, admins | Owner, until a request using it is under review | Owner, if never used in a request |
| Equivalency request | Student (own) | Owner, evaluators, admins | Owner, while *Submitted* | Owner, while *Submitted* |
| Outcome mapping | Assigned evaluator | Owner, evaluators, admins | Assigned evaluator, while *Under review* | Assigned evaluator, while *Under review* |
| Decision | Assigned evaluator | Owner, evaluators, admins | Final once recorded | — |

### Business rules and validation

- A completion date cannot be in the future; an expiry date cannot be before the completion date.
- A microcredential needs at least one learning outcome and an evidence file of an allowed type and size.
- Students can only use their **own** microcredentials, and only **active** courses that are open for equivalency and have learning outcomes.
- Expired microcredentials cannot be submitted.
- A student can have only **one open or approved request per course** (also enforced by a database constraint). A denied request can be resubmitted.
- Only one evaluator can claim a request (row locking prevents two evaluators claiming it at once).
- A mapping must link an outcome of the request's microcredential to an outcome of the request's course, and cannot be duplicated.
- A request can be **approved only when every course learning outcome is covered** by at least one *full* or *partial* mapping. Remarks are required for every decision.
- Evidence files are stored outside the public media folder and served only to the owner, evaluators and admins.

### Role-based access

| Role | Dashboard shows | Can access |
|---|---|---|
| Student | Own microcredentials, request status counts, recent requests | Own microcredentials and requests only |
| Academic Evaluator | Requests waiting for review, own reviews in progress, mapping/decision counts | Review queue with search and filters; maps and decides requests assigned to them |
| Administrator | User counts, request status counts, recent request activity, catalog counts | Users, academic catalog, all microcredentials and requests (read-only for reviews) |

### Data model (relationships)

- `Program` 1─* `Course` 1─* `CourseOutcome`
- `CredentialIssuer` 1─* `Microcredential` *─1 `User` (student); `Microcredential` 1─* `CredentialOutcome`
- `EquivalencyRequest` *─1 `User` (student), *─1 `Microcredential`, *─1 `Course`, *─1 `User` (evaluator)
- `OutcomeMapping` *─1 `EquivalencyRequest`, *─1 `CredentialOutcome`, *─1 `CourseOutcome`, *─1 `User` (mapped by)
- `RequestActivity` *─1 `EquivalencyRequest`, *─1 `User` (actor)

## Account feature (Project Development 1)

| Requirement | Implementation |
|---|---|
| Registration | `/register/`: required fields, email format, unique username, email and student ID, password confirmation, Django password validators. Passwords are hashed by Django's auth system. |
| Login / logout | `/login/` accepts username **or** email; invalid credentials show an error. Logout (`POST /logout/`) ends the session. Protected pages use `@login_required` and redirect to the login page. |
| Role-based dashboards | Roles: **Student**, **Academic Evaluator**, **Administrator**. `/dashboard/` sends each user to their own dashboard; opening another role's dashboard by URL returns **403 Access denied**. |
| Forgot password | `/password-reset/`: the user enters their email and gets a one-time link (valid for 1 hour) to set a new password. The page looks the same whether or not the email has an account. Emails are sent through Brevo's HTTP API (`stackmap/email_backends.py`), because Render's free plan blocks SMTP. |
| User profile | `/profile/` shows only the logged-in user's own data; `/profile/edit/` updates name, email, contact number, student ID and profile photo; `/profile/password/` changes the password. |

Public registration always creates a **Student** account. Evaluator and administrator
accounts are assigned by an administrator at **Users** (`/dashboard/admin/users/`).
A superuser created with `createsuperuser` is automatically an Administrator.

## Setup

1. Clone the repository and create a virtual environment:

   ```bash
   python -m venv venv
   venv\Scripts\activate          # Windows
   # source venv/bin/activate     # macOS / Linux
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and fill in:
   - `SECRET_KEY`: generate one with
     `python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`
   - `DATABASE_URL`: your Supabase or PostgreSQL connection string
     (Supabase: *Connect → Session pooler*, then add `?sslmode=require`).
   - Uploaded files (optional): to keep evidence and profile photos in **Supabase Storage**
     instead of the local disk, create a private bucket `evidence` and a public bucket
     `profile-photos` (Supabase: *Storage → New bucket*), create an S3 access key
     (*Storage → Settings → S3 Access Keys*), and set `USE_SUPABASE_STORAGE=True` with the
     `SUPABASE_*` values shown in `.env.example`. With the keys left empty, files are saved in
     `media/` and `private_media/`. Evidence is never linked directly: it is downloaded through
     a page that checks who is asking.

3. Create the tables and an administrator account:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

4. (Optional) Load sample data and demo accounts:

   ```bash
   python manage.py seed_catalog
   python manage.py seed_demo_users --password "Choose-A-Password"
   python manage.py seed_demo_requests
   ```

   `seed_catalog` adds a BSIT program with four courses (each with three learning outcomes)
   and six credential issuers. `seed_demo_users` creates `admin_demo`, `evaluator_demo`
   and `student_demo`. `seed_demo_requests` gives `student_demo` four sample microcredentials
   and one equivalency request in each status.

5. Run the server and open http://127.0.0.1:8000/:

   ```bash
   python manage.py runserver
   ```

### Trying the core feature

1. Log in as `student_demo` → **My Microcredentials** → *Register a microcredential* (attach any PDF as evidence).
2. Open the credential → *Request equivalency* → choose a course and submit.
3. Log out, log in as `evaluator_demo` → **Review Queue** → open the request → *Start review*.
4. *Add mapping* until every course outcome shows **Covered**, then *Record decision*.
5. Log back in as `student_demo` to see the decision and the request history.

## Tests

The tests use Django's test runner. They create their own empty test database, so they never
touch your real data, and uploaded test files go to temporary folders that are deleted afterwards.

1. Activate the virtual environment and make sure `.env` exists (see [Setup](#setup)).
2. Run every test:

   ```bash
   python manage.py test
   ```

   The run ends with `OK` when every test passes, or lists each `FAIL` / `ERROR` with the reason.

3. Run one app, one file or one test while working on it:

   ```bash
   python manage.py test equivalency
   python manage.py test equivalency.test_core_flow
   python manage.py test microcredentials.tests.OwnershipTests.test_owner_downloads_evidence
   ```

**Using Supabase.** With the Supabase `DATABASE_URL`, Django creates a temporary `test_postgres`
database there. A full run takes several minutes over the network, and the connection pooler can
keep that database open after the run, so add `--keepdb` to reuse it instead of recreating it:

```bash
python manage.py test --keepdb
```

**Faster local run.** To test without the network, point `DATABASE_URL` at SQLite for that one
command (the value set in the shell takes priority over `.env`):

```bash
# Windows PowerShell
$env:DATABASE_URL="sqlite:///test.sqlite3"; python manage.py test; Remove-Item Env:DATABASE_URL
# macOS / Linux / Git Bash
DATABASE_URL=sqlite:///test.sqlite3 python manage.py test
```

### What the tests cover

| File | Covers |
|---|---|
| `accounts/tests.py` | registration and password rules, login by username or email, logout, role dashboards, profile edit, replacing and clearing profile photos |
| `catalog/tests.py` | program, course, outcome and issuer CRUD, duplicate codes, delete protection, admin-only access, database constraints |
| `microcredentials/tests.py` | registering with outcomes and evidence, date, URL, size and file-content validation, duplicate outcomes, ownership, evidence download, old files removed on replace or delete |
| `equivalency/tests.py` | submitting, editing and deleting requests, one active request per course, review, mapping, coverage rule, decisions, list filters, database constraints |
| `equivalency/test_core_flow.py` | the whole workflow end to end: register credential → request → review → map → approve → student sees the decision |
| `stackmap/test_access.py` | every URL: login required, other roles get 403, another student's records get 404, POST-only actions, CSRF |
| `stackmap/tests.py` | custom 404, 500, 400 and CSRF pages, security headers and cookies |
| `stackmap/test_deploy.py` | production settings pass `manage.py check --deploy`; Render host, HTTPS and static file settings; Brevo email backend selected when its key is set |
| `accounts/test_password_reset.py` | forgot password: link sent only to active accounts, same page for unknown emails, full reset, link works once, weak passwords and tampered links refused |
| `stackmap/test_email_backends.py` | Brevo backend: request URL, headers and JSON body; missing key; network errors |
| `equivalency/test_seed.py` | the sample data command: one request per status, safe to run twice, real PDF evidence |

## Deployment

STACKMAP runs on [Render](https://render.com) and deploys automatically from the `main` branch.
The settings are in [`render.yaml`](render.yaml) (a Render Blueprint) and [`build.sh`](build.sh).

### Steps followed

1. **Database.** The Supabase project was already in use. All migrations were applied to it
   (`python manage.py migrate`), and the sample data was loaded with
   `seed_catalog`, `seed_demo_users --password …` and `seed_demo_requests`.
2. **File storage.** Supabase Storage has a private bucket `evidence` and a public bucket
   `profile-photos`, plus an S3 access key (*Storage → Settings → S3 Access Keys*).
3. **Production settings** (PR #24):
   - `DEBUG=False` and `HTTPS=True` turn on the secure cookies, the HTTPS redirect and HSTS.
   - Render's own domain (`RENDER_EXTERNAL_HOSTNAME`) is added to `ALLOWED_HOSTS` and
     `CSRF_TRUSTED_ORIGINS` automatically.
   - `COMPRESS_STATIC=True` makes `collectstatic` save compressed files with hashed names,
     which WhiteNoise serves.
   - The site runs on gunicorn, not `runserver`.
   - `python manage.py check --deploy` passes (tested in `stackmap/test_deploy.py`).
4. **Render.**
   1. Sign in to Render with GitHub.
   2. Choose *New → Blueprint*, select this repository and the `main` branch.
   3. Render reads `render.yaml` and creates the web service. It generates `SECRET_KEY` itself
      and asks once for the values that must stay secret:
      - `DATABASE_URL` (Supabase session pooler URI with `?sslmode=require`)
      - `SUPABASE_PROJECT_URL`, `SUPABASE_STORAGE_ENDPOINT`
      - `SUPABASE_STORAGE_ACCESS_KEY_ID`, `SUPABASE_STORAGE_SECRET_ACCESS_KEY`
      - `BREVO_API_KEY` and `DEFAULT_FROM_EMAIL` (for password reset emails; see below)

      None of these values are in the repository.
5. **Build and start.** On every deploy Render runs `build.sh`:
   1. `pip install -r requirements.txt`
   2. `collectstatic`
   3. `migrate`

   It then starts the site with
   `gunicorn stackmap.wsgi:application --bind 0.0.0.0:$PORT`.
6. **Checks on the live site:**
   - It opens over HTTPS, and HTTP redirects to HTTPS.
   - The security headers are sent.
   - The custom 404 page is shown for unknown URLs.
   - The CSS loads.
   - Each test account logs in to its own dashboard.
   - The sample requests and evidence download work.
   - A student gets 403 on administrator pages.

### Password reset email (Brevo)

Render's free plan blocks outbound SMTP (ports 25, 465 and 587), so STACKMAP sends email over
HTTPS with [Brevo](https://www.brevo.com)'s API (free plan: 300 emails a day).

1. Create a free Brevo account and verify a sender email address
   (*Senders, Domains & Dedicated IPs → Senders*).
2. Create an API key (*SMTP & API → API Keys*).
3. In Render → *stackmap* → *Environment*, add `BREVO_API_KEY` (the key) and
   `DEFAULT_FROM_EMAIL` (`STACKMAP <the verified sender address>`), then save and redeploy.

Without `BREVO_API_KEY`, development prints the email (with the reset link) in the
`runserver` console instead of sending it.

To change an environment value later: Render → *stackmap* → *Environment* → edit → *Save, rebuild,
and deploy*. A merge into `main` redeploys automatically.

## Branching

- `main`: stable code only, updated from `develop` through a pull request
- `develop`: integration branch
- `feature/<name>`: new features (Project Development 1 and 2)
- `fix/<issue>`, `hardening/<area>`, `test/<area>`: fixes, security and validation hardening, and
  tests (Project Development 3), each branched from `develop` and merged back through a pull request
- `deploy/<task>`: deployment work (Project Development 4), e.g. `deploy/production-settings`

## Project structure

```
accounts/            custom User model, roles, registration, login, dashboards, profile
catalog/             programs, courses, course learning outcomes, credential issuers
microcredentials/    student microcredentials, learning outcomes, private evidence files
equivalency/         equivalency requests, outcome mappings, decisions, activity history
stackmap/            settings, root URLs, file cleanup, upload validators, error-page and access tests
templates/           page templates for every app, plus custom 400/403/404/500 pages
static/css/          stylesheet
docs/                project development reports and the Final SDD
render.yaml, build.sh Render deployment settings and build script
```
