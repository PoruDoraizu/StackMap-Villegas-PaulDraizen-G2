# STACKMAP

**A Microcredential-to-Course Learning Outcome Equivalency Review Information System for College Students**

STACKMAP is a web-based information system for managing the evaluation of external
microcredentials for possible recognition toward college course requirements.
Students register earned microcredentials and submit equivalency requests; academic
evaluators map credential learning outcomes to course learning outcomes and record
decisions; administrators maintain programs, courses, issuers and accounts.

## Technology stack

- Full-stack Django 6.1 (backend and Django templates)
- PostgreSQL / Supabase
- Pillow (profile photos), WhiteNoise (static files), python-dotenv (configuration)

## Phase 1: Account Feature

| Requirement | Implementation |
|---|---|
| Registration | `/register/`: required fields, email format, unique username, email and student ID, password confirmation, Django password validators. Passwords are hashed by Django's auth system. |
| Login / logout | `/login/` accepts username **or** email; invalid credentials show an error. Logout (`POST /logout/`) ends the session. Protected pages use `@login_required` and redirect to the login page. |
| Role-based dashboards | Roles: **Student**, **Academic Evaluator**, **Administrator**. `/dashboard/` sends each user to their own dashboard; opening another role's dashboard by URL returns **403 Access denied**. |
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
     (Supabase: *Project Settings → Database → Connection string → URI*, add `?sslmode=require`).

3. Create the tables and an administrator account:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

4. (Optional) Create one demo account per role:

   ```bash
   python manage.py seed_demo_users --password "Choose-A-Password"
   ```

   This creates `admin_demo`, `evaluator_demo` and `student_demo`.

5. Run the server and open http://127.0.0.1:8000/:

   ```bash
   python manage.py runserver
   ```

## Tests

```bash
python manage.py test accounts
```

The tests cover registration validation, password hashing, login and logout,
redirects for logged-out users, blocking of other roles' dashboards, admin role
management, and profile editing.

## Project structure

```
accounts/            custom User model, forms, views, role decorator, tests
  management/        seed_demo_users command
stackmap/            project settings and root URLs
templates/           base layout, account pages, role dashboards, 403/404
static/css/          stylesheet
```
