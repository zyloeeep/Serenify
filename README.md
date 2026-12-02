
# Mental Health Check-In

A full-stack mental health check-in web application developed to give students a simple and convenient way to check in on their well-being, manage their account and profile, and, as the system grows, book appointments and access support resources. Student and admin access are kept separate, so each role gets its own area of the system.

The system is developed using **Django, HTML, Tailwind CSS, and JavaScript,** with a structured backend and database architecture designed to support a complete check-in and appointment workflow.

---

## Features

- **Login** with email or Student ID
- **Create Account** (name, student ID, email, password, confirm password)
- **Role-based access**
  - Students are redirected to `/home/`
  - Admins (Django `is_staff`) are redirected to `/admin-panel/`
- **Home page** with a personalized greeting ("Good Day, (student name)!")
- **Student Profile**
  - Name, email, and student ID are based on the information entered during Create Account
  - Fields are read-only by default
  - Clicking **Edit Profile** makes the name and email editable, and the button changes to **Save Changes**
  - Changes are saved to the database and a "Profile updated!" popup is shown
  - Student ID cannot be edited
- **Forgot Password** via email link (Gmail SMTP)
- **Sidebar navigation** that highlights the current page
- **Check-In** with 5 randomized questions, repeat prevention, and an optional follow-up question (see [Check-In System](#check-in-system))
- **Counselor / admin view** of saved check-in answers, limited to the students they are authorized to see

### In progress

- Appointments
- Resources
- Admin profile

---

## Motivational Quotes and Supportive Messages

All wording lives in **one file**: `motivation/catalog.py`. Add, edit or remove a message by editing the plain strings there. No migration is needed. Use original wording only, never invent an author.

- **Login reminder** ("A Little Reminder for You"): one random quote is chosen at every successful login (students, counselors and administrators) and shown on the dashboard. It is kept in the login session, so refreshing or moving around does not change it. The next login avoids repeating the previous quote (the only thing stored is the key of the last quote, in `motivation.LoginQuoteState`).
- **Resources page** ("Words of Encouragement"): several random messages on every open or refresh, rendered by `templates/components/motivation/resources_quotes.html`. The rest of the page is left for the main Resources content.
- **After a check-in** ("A Message for You"): the server picks a message from the student's own saved scores (`motivation/personalization.py`) and returns it only in the submit response. Unanswered questions and the optional follow-up are never used, nothing is stored or logged, and the scoring in `checkins/scoring.py` is untouched. Messages are never a substitute for counseling; a note says so.

## Student Look and Mascots

Student pages (home, check-in, Resources) use glossy kawaii blob mascots and soft lavender / pink / peach / mint / yellow gradients on top of the navy (`#2e3a8f`) and ink (`#25285e`) brand colors. The mascots are SVG files in `static/icons/moods/` (the five mood buttons) and `static/images/mascots/`. All new styles are the `sx-` classes at the end of `static/src/input.css` (also present in the built `static/css/output.css`). Motivational quotes appear only on student pages, never on counselor or administrator pages.

## Check-In System

### How a check-in works

1. The student opens **Check In**. The page asks the server for the questions of the current check-in.
2. The server picks **exactly 5 different questions** at random from the question bank and saves them with the check-in.
3. Next / Back only move between those 5 questions. They are never re-randomized during the same check-in, even after a page reload.
4. On **Submit**, the answers are validated on the server and saved. The next check-in gets a new selection.

### Repeat prevention

- Questions used in the student's **last 2 completed check-ins** are avoided.
- The history is stored in the database, so it works across devices and browsers (not `localStorage`).
- If there are not enough unused questions, the ones used longest ago become eligible again, so a student can always start a check-in.
- An unfinished check-in is reused for up to 6 hours, then replaced by a new one.

### Conditional follow-up question

- Question 1 ("How have you been feeling lately?") has an optional follow-up: "Would you like to share what's been making you feel this way?"
- It appears only when the answer is **Not Good** or **Bad**.
- Choices: School or academic pressure, Family problems, Friends or relationships, Personal problems, Other reasons, Prefer not to say.
- It does not count toward the 5 questions, can be skipped, and is cleared if the main answer changes.
- Answers are saved as supportive check-in responses only. They are not a diagnosis.

### Question bank

The questions are rows of the `Question` model, seeded by the migration `checkins/migrations/0002_seed_questions.py` (the original 5 questions plus 18 more). Questions can be added, edited, or turned off (`is_active`) in the Django admin under **Checkins > Questions**.

### Who can see the answers

| Role | Access |
|---|---|
| Student | Only the questions of their own active check-in. Saved answers are never shown to other students. |
| Counselor (staff) | Completed check-ins of students they have a non-cancelled appointment with |
| Administrator | Everything (superuser, or staff with the `checkins.view_all_checkins` permission) |

Answers are not registered in the Django admin site. They are shown only on `/admin-panel/check-ins/`, which checks permissions on every request, and are never returned by a JSON endpoint to anyone except the student who owns the active check-in's questions.

### JavaScript files (`static/js/student/`)

| File | Responsibility |
|---|---|
| `student_check_in.js` | Main controller and rendering |
| `question_randomizer.js` | Loads the check-in's questions from the server |
| `follow_up_questions.js` | Conditional follow-up behavior |
| `check_in_navigation.js` | Next, Back, and progress bar |
| `check_in_validation.js` | Answer validation and submission data |
| `check_in_ui.js` | Shared option-row styling |

The scripts are loaded in this order in `templates/pages/students/check_in.html`.

### Tests

```
python manage.py test checkins
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Django (Python) |
| Frontend | Django templates, Tailwind CSS v4, Bootstrap Icons |
| Database | SQLite (development) |
| Email | Gmail SMTP |

---

## Project Structure

```
Mental_Health_Check-In/
├── apps/
│   ├── accounts/          # login, signup, profile, backends, forms
│   └── core/
├── appointments/          # appointment booking
├── checkins/              # question bank, check-ins, selection logic, counselor views, tests
├── config/                # Django settings and root URLs
├── static/
│   ├── css/               # compiled Tailwind output (output.css)
│   ├── icons/             # sidebar and UI icons
│   ├── images/
│   ├── js/                # page scripts (e.g. students_profile.js)
│   └── src/               # Tailwind input (input.css)
├── templates/
│   ├── accounts/          # login, signup, students_profile, password_reset/
│   ├── components/layout/sidebar/
│   ├── layouts/           # base.html, auth_base.html
│   └── pages/             # home, admin_home
├── manage.py
├── package.json
├── requirements.txt
└── .env.example
```

---

## Getting Started

### Prerequisites

- Python 3.x
- Node.js and npm
- Git

### 1. Clone the repository

```
git clone https://github.com/zyloeeep/Mental_Health_Check-In.git
cd Mental_Health_Check-In
```

If the project is inside another folder after cloning, `cd` into the folder that contains `manage.py` and `package.json`.

### 2. Set up the Python environment

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Install Tailwind and other npm packages

```
npm install
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and fill in your values:

```
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-gmail-app-password
DEFAULT_FROM_EMAIL=your-email@gmail.com
```

`EMAIL_HOST_PASSWORD` must be a Gmail **App Password**, not your normal Gmail password.

> Never commit your `.env` file. It is already listed in `.gitignore`.

### 5. Set up the database

```
python manage.py migrate
python manage.py createsuperuser
```

The superuser is used as an admin account (`is_staff`).

`migrate` also creates the check-in tables and fills the question bank. To confirm the migrations match the models, run `python manage.py makemigrations --check --dry-run` (it should say "No changes detected").

### 6. Run the project

You need **two terminals** running at the same time.

**Terminal 1: Tailwind (watches and compiles CSS)**

```
npm run dev
```

**Terminal 2: Django server**

```
python manage.py runserver
```

Then open [http://127.0.0.1:8000/](http://127.0.0.1:8000/).

If styles are missing, make sure `npm run dev` is running, then hard refresh the browser (`Ctrl + Shift + R`).

---

## Main Routes

| URL | Description |
|---|---|
| `/` | Login page |
| `/signup/` | Create account |
| `/logout/` | Log out |
| `/home/` | Student home |
| `/student/profile/` | Student profile |
| `/check-in/` | Student check-in page |
| `/check-in/start/` | (POST, student) Get this check-in's questions |
| `/check-in/submit/` | (POST, student) Submit answers |
| `/admin-panel/` | Admin home |
| `/admin-panel/check-ins/` | Counselor / admin list of check-ins |
| `/admin-panel/check-ins/<id>/` | Counselor / admin check-in answers |
| `/password-reset/` | Forgot password |

---

## Common Issues

**Page has no styling or new classes are not applied**
`npm run dev` is not running, or it was run in the wrong folder. Run it in the folder that contains `package.json`.

**`npm error ENOENT ... package.json`**
You are in the wrong folder. `cd` into the folder that contains `package.json`.

**`Can't resolve 'tailwindcss'`**
Run `npm install` first.

**Forgot Password email is not sent**
Check your `.env` values and make sure you are using a Gmail App Password.

---

## Team

| Name | Role |
|Savannah De Mesa|------|
|John Mark De Villa|------|
|Franz Jowen Rances|------|
|Cielo Seco|------|


---

## Counseling Follow-ups (Phase 3.1)

Counselors and administrators manage follow-ups from **Follow-ups** in the sidebar (`/admin-panel/follow-ups/`).

- A follow-up is always created by a counselor or administrator. It is never created automatically from a score.
- Create one from the Follow-ups page, or with **Create Follow-up** on a student's results page or a check-in's detail page (the student and check-in are preselected).
- Statuses: **Pending → Scheduled → In Progress → Completed**, and **Cancelled** from any open status. Completed and Cancelled are final. Scheduling needs a date and a time.
- A scheduled follow-up creates a linked appointment on the existing appointments system. Students see it on their normal **Appointments** page (date, time, method, status only). If the student cancels it, the follow-up returns to Pending.
- Private counselor notes are stored separately from the follow-up details, so editing a follow-up never overwrites them. They are never shown on any student page.
- Every status change is recorded in the follow-up history.

### Who can see what

- **Administrators** (superusers, or staff with `checkins.view_all_checkins`): every follow-up.
- **Counselors** (other staff): follow-ups assigned to them or created by them. They can create a follow-up only for a student they are authorized to handle (a check-in they can see, a non-cancelled appointment together, or an existing follow-up).
- **Students**: no access to any follow-up page. Anonymous users are sent to the login page.

Run the tests with `python manage.py test followups`.
