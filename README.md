# Serenify – Student Mental Health Check-In System

Serenify is a web-based student well-being check-in and support system designed to help students monitor their emotional well-being. It allows students to complete daily check-ins, review their results and check-in history, access supportive resources, and request counseling appointments.

The system also provides administrators and authorized counselors with tools to monitor student check-ins and manage counseling follow-ups.

> **Important:** Serenify is a supportive self-check-in tool. Its scores and result levels are based on students' self-reported answers and are not a medical diagnosis or clinical assessment. It does not replace professional mental health care.

---

## Main Features

### Student Features

- **Account Management:** Create an account and log in using email or Student ID.
- **Student Dashboard:** View a personalized greeting and supportive reminders.
- **Profile Management:** View and update personal account information.
- **Forgot Password:** Request a password-reset link through email.
- **Daily Check-In:** Answer five different questions randomly selected from the question bank.
- **Question Repeat Prevention:** Avoid questions from the student's two most recent completed check-ins whenever enough unused questions are available.
- **Optional Follow-Up Question:** Answer an additional question when the student selects Not Good or Bad on the first question.
- **Check-In Results:** View the calculated score and corresponding well-being level.
- **Mental Health Monitoring:** Review previous check-ins, scores, results, and saved answers.
- **Appointment Alerts:** Receive an alert when the three most recent completed check-ins indicate Moderately Severe or Severe Distress.
- **Appointments:** Book and manage counseling appointments.
- **Mental Health Resources:** Access inspirational messages, motivational quotes, and helpline information.
- **Notifications:** View notifications related to check-ins, appointments, results, and counseling follow-ups.

### Administrator and Counselor Features

- **Admin Dashboard:** Access administrative features based on assigned permissions.
- **User Management:** View and manage student accounts and profiles.
- **Check-In Monitoring:** Review student check-ins and answers according to access permissions.
- **Results Monitoring:** View student results, monitoring records, and charts.
- **Appointment Management:** View appointments and update appointment statuses.
- **Counseling Follow-Ups:** Create, assign, schedule, and manage student follow-ups.
- **Private Counselor Notes:** Add notes to counseling follow-ups that are not visible to students.
- **Follow-Up History:** Track changes made to follow-up statuses.

---

## Check-In System

### How It Works

1. The student opens the Check-In page.
2. The system randomly selects exactly five different questions from the active question bank.
3. The selected questions remain the same throughout the current check-in, even after reloading the page.
4. The student answers all five questions.
5. The system validates and saves the answers.
6. The system calculates the student's score and determines the corresponding result level.
7. The student can view the results and review them later through Mental Health Monitoring.

### Question Repeat Prevention

- Questions from the student's last two completed check-ins are avoided whenever possible.
- Question history is stored in the database.
- If there are not enough unused questions, previously used questions may become available again.
- An unfinished check-in can be reused for up to six hours.

### Optional Follow-Up Question

The first question includes an optional follow-up:

"Would you like to share what's been making you feel this way?"

This appears when the student selects **Not Good** or **Bad**.

Available choices include:

- School or academic pressure
- Family problems
- Friends or relationships
- Personal problems
- Other reasons
- Prefer not to say

The follow-up question is optional and does not count toward the five main questions or their scoring.

---

## Check-In Results and Scoring

Each main question is scored from 1 to 5 points. The five answers produce a total score ranging from 5 to 25 points.

### Result Levels

| Total Score | Result Level |
|---|---|
| 21–25 | Normal / Optimal Well-being |
| 17–20 | Mild / Low Stress |
| 13–16 | Moderate Stress |
| 9–12 | Moderately Severe |
| 5–8 | Severe Distress |

These results are based on students' self-reported answers and are intended for personal awareness and monitoring only.

### Mental Health Monitoring

Students can review their previous check-ins, including:

- Check-in date and time
- Total score
- Corresponding result level
- Individual answers and their points

Students can only access their own check-in records.

### Appointment Alert

The system monitors the student's three most recent completed check-ins.

When all three results fall under either Moderately Severe or Severe Distress, the system displays an alert recommending that the student book a counseling appointment.

The alert threshold is configurable through `ALERT_STREAK` in `checkins/results.py`.

---

## Counseling Follow-Ups

The follow-up feature allows authorized administrators and counselors to organize additional support for students.

Features include:

- Creating counseling follow-ups
- Assigning counselors
- Setting follow-up reasons and priorities
- Scheduling follow-up dates and times
- Updating follow-up statuses
- Adding private counselor notes
- Viewing follow-up history

Available follow-up statuses:

- Pending
- Scheduled
- In Progress
- Completed
- Cancelled

When a follow-up is scheduled, the system creates a linked appointment that can also appear on the student's Appointments page.

---

## Mental Health Resources

Serenify provides a Resources page with three main sections:

1. **Quotes** – Motivational quotes that encourage students.
2. **Inspirational Messages** – Supportive messages for students.
3. **Helplines** – Contact information for mental health support services.

The system also provides personalized supportive messages after students complete their check-ins.

These messages are intended to encourage students and do not replace professional counseling.

---

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python |
| Web Framework | Django 6.1.3 |
| Frontend | HTML |
| Styling | Tailwind CSS v4 |
| JavaScript | JavaScript |
| Database | SQLite |
| Charts | Chart.js |
| Icons | Bootstrap Icons and SVG assets |
| Package Management | npm |
| Email | Django Email Backend / Gmail SMTP |
| Version Control | Git and GitHub |

---

## Project Structure

```text
Serenify/
│
├── appointments/           # Appointment booking and management
│
├── apps/
│   ├── accounts/           # Authentication, registration, and profiles
│   └── core/               # Shared utilities and access decorators
│
├── checkins/               # Check-in questions, scoring, and results
│
├── config/                 # Django settings and URL configuration
│
├── followups/              # Counseling follow-up management
│
├── motivation/             # Motivational quotes and supportive messages
│
├── notifications/          # System notifications
│
├── static/
│   ├── css/                # Compiled CSS files
│   ├── icons/              # SVG icons
│   ├── images/             # Image assets
│   ├── js/                 # JavaScript files
│   └── src/                # Tailwind CSS source files
│
├── templates/              # HTML templates and page layouts
│
├── .gitignore              # Files excluded from Git
├── manage.py               # Django command-line utility
├── package.json            # Frontend dependencies and scripts
├── package-lock.json       # Locked npm dependencies
├── requirements.txt        # Python dependencies
└── README.md               # Project documentation
```

Getting Started
Prerequisites
Before running the project, make sure you have installed:
- Python 3.12 or a compatible version
- Node.js and npm
- Git (optional)
1. Clone the Repository
git clone <repository-url>
cd Serenify


2. Create a Virtual Environment
python -m venv venv


Activate the virtual environment.

Windows:
venv\Scripts\activate


macOS / Linux:
source venv/bin/activate


3. Install Python Dependencies
pip install -r requirements.txt


4. Install Frontend Dependencies
npm install


5. Configure Environment Variables
Create a .env file in the project root directory.

Example configuration:
DEBUG=True
SECRET_KEY=your-secret-key
EMAIL_MODE=console
DEFAULT_FROM_EMAIL=noreply@serenify.local

Note: Keep your .env file and credentials private. Never upload them to GitHub.
6. Apply Database Migrations
python manage.py migrate


7. Create an Administrator Account
python manage.py createsuperuser


Follow the instructions in the terminal to create your administrator account.
8. Build Tailwind CSS
npm run build


To automatically rebuild CSS while developing:
npm run dev


9. Run the Development Server
python manage.py runserver


Open your browser and visit:

http://127.0.0.1:8000/

Useful Django Commands
Command	Description
python manage.py runserver	Start the development server
python manage.py migrate	Apply database migrations
python manage.py makemigrations	Create new migrations
python manage.py createsuperuser	Create an administrator account
python manage.py test	Run project tests

Tailwind CSS Commands
Command	Description
npm install	Install frontend dependencies
npm run dev	Watch and rebuild CSS during development
npm run build	Compile and minify CSS


Main System Routes
Route	Description
/	Login page
/signup/	Student registration
/logout/	Logout
/profile/	User profile
/password-reset/	Password reset
/student-home/	Student dashboard
/check-in/	Daily check-in
/check-in/start/	Start or retrieve check-in questions
/check-in/submit/	Submit check-in answers
/check-in/results/<id>/	View check-in results
/monitoring/	Mental health monitoring
/monitoring/<id>/	View saved check-in details
/appointments/	Student appointments
/appointments/slots/	Available appointment slots
/resources/	Mental health resources
/notifications/	Student notifications
/admin-panel/	Administrator dashboard
/admin-panel/users/	User management
/admin-panel/appointments/	Appointment management
/admin-panel/check-ins/	Check-in monitoring
/admin-panel/results/	Results monitoring
/admin-panel/follow-ups/	Counseling follow-ups


GitHub and Collaboration
GitHub is used to store, manage, and track changes to the Serenify source code.

The team uses Git for version control and GitHub for repository management and collaboration.

Important Git concepts used in the project:
- Repository: The storage location of the project's source code.
- Commit: A saved record of changes made to the project.
- Branch: A separate development line used to work on features or updates.
- Push: Upload local commits to the remote repository.
- Pull: Download and integrate changes from the remote repository.
- Merge: Combine changes from different branches.
These tools help the team organize development work, track progress, and collaborate efficiently.

Important Notes
- Student check-in records are private to their respective owners.
- Administrators and counselors have access based on their assigned permissions.
- Counseling notes are restricted to authorized personnel.
- Check-in scores are not medical diagnoses.
- Students are encouraged to seek professional assistance when needed.
- Configure production security settings before deploying the application.

Contributors
- Savannah De Mesa
- John Mark De Villa
- Franz Jowen Rances
- Cielo Seco

Serenify – Student Mental Health Check-In System
