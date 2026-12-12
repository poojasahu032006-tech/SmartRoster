# SmartRoster — Smart Roster Management System

SmartRoster is a web-based roster management application designed for D2C customer experience operations. It helps teams manage employees, brands, processes, availability, roster generation, conflicts, and publishing.

## Technology Stack

### Frontend
- React 18
- Vite
- React Router
- Bootstrap 5

### Backend
- Python
- Flask
- Flask-SQLAlchemy
- SQLAlchemy
- PyMySQL
- REST API

### Database
- MySQL 8.0.16+ for the configured database setup
- SQLite for the local development/demo database

### Local Demo Database

The SQLite database used during local development is maintained locally and is excluded from version control. It is not included in the public repository. For a fresh setup, configure the MySQL database using the instructions below.

## Core Features

- Employee, brand, process, and pod management.
- Pod leads and employee assignments.
- Single-resource and multi-resource brand configurations.
- Process-specific operating calendars and staffing requirements.
- Weekly offs, holidays, leave, comp-off, and unavailability handling.
- Employee and process availability management.
- Automated monthly roster generation.
- Mandatory conflict and preference-warning validation.
- Manual roster adjustments and revalidation.
- Roster revisions, version history, and publishing workflow.
- Company, pod, brand, process, and employee-level roster views.
- Sign up, sign in, authentication, and logout functionality.
- Role-based access control for ADMIN, MANAGER, and VIEWER roles.
- Account settings and user profile information.

## Project Structure

```text
SmartRoster/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── models/
│   │   ├── scheduling/
│   │   ├── schemas/
│   │   └── services/
│   ├── tests/
│   ├── instance/
│   ├── requirements.txt
│   ├── run.py
│   ├── schema.sql
│   └── pytest.ini
├── frontend/
│   ├── src/
│   ├── package.json
│   └── vite.config.js
├── .env.example
├── .gitignore
└── README.md
```

## Prerequisites

Install the following before setting up the project:

- Python 3.11 or later
- Node.js and npm
- MySQL 8.0.16+ for a MySQL database setup
- Git

## Backend Setup

Open PowerShell in the project root:

```powershell
cd backend

python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements.txt
```

Configure the backend environment variables in the project root `.env` file.

Example:

```env
FLASK_ENV=development
SECRET_KEY=replace-with-a-secure-random-secret-key
DATABASE_URL=mysql+pymysql://smartroster_user:your-password@localhost:3306/smartroster_db?charset=utf8mb4
CORS_ORIGINS=http://localhost:5173
```

Create the MySQL database and configure the database user with the required permissions. The project provides `backend/schema.sql` for database schema setup.

Start the backend from the `backend` directory:

```powershell
python run.py
```

The backend runs at:

`http://localhost:5000`

## Frontend Setup

Open another PowerShell terminal from the project root:

```powershell
cd frontend
npm install
```

Configure the API URL in `frontend/.env`:

```env
VITE_API_BASE_URL=http://localhost:5000/api/v1
```

Start the frontend:

```powershell
npm run dev
```

The frontend runs at:

`http://localhost:5173`

## Running Tests

Run backend tests from the `backend` directory:

```powershell
pytest -v
```

Check Python compilation:

```powershell
python -m compileall -q app
```

Check backend dependencies:

```powershell
python -m pip check
```

Build the frontend for production:

```powershell
cd ..\frontend
npm run build
```

## Authentication and Roles

SmartRoster supports authenticated access and role-based permissions.

| Role | Access |
|---|---|
| ADMIN | Administrative access and management actions |
| MANAGER | Management-level access and permitted write actions |
| VIEWER | Read access; restricted from protected write actions |

Newly registered accounts receive the VIEWER role by default. Protected API routes require authentication, and write operations are restricted according to the assigned role.

## Roster Validation

The scheduling system considers configured process calendars, employee availability, weekly offs, holidays, staffing requirements, and roster assignments.

Roster validation distinguishes mandatory conflicts from preference warnings. Publishing is subject to mandatory conflict validation.

Roster revisions allow changes to generated schedules while retaining version history.

## Tell Us How You Think

### 1. How did you model employees, brands, processes, pods, and their relationships?

I designed the data model around the operational relationships between employees, pods, brands, and processes rather than treating a roster as a simple employee-to-date mapping.

- **Employees** represent the people who can be assigned to operational work.
- **Pods** group employees under designated pod leads.
- **Brands** represent the D2C clients supported by the operations team.
- **Brand Processes** define the individual operational functions performed for each brand. Each brand can have multiple processes with independent operating rules and staffing requirements.
- **Assignments** connect employees to brands and processes. They support different assignment roles, including primary, secondary, and shared resources, along with workload allocation.

This structure supports employees working across multiple brands or processes, brands with dedicated employees, and processes that require shared coverage. It also allows operational assignments and configurations to change without modifying the application code.

### 2. How does your system generate a roster and determine whether it satisfies the required constraints?

SmartRoster uses a deterministic scheduling engine to generate monthly roster assignments.

The scheduling process considers:

- Brand and process operating calendars.
- Employee-to-brand and employee-to-process assignments.
- Employee availability and weekly-off rules.
- Public holidays, planned leaves, comp-offs, and unavailability.
- Minimum staffing and coverage requirements.
- Assignment roles, shift compatibility, and scheduling constraints.
- Employee preferences where applicable.

After generation, a separate validation process evaluates the roster and identifies mandatory conflicts and preference warnings.

The system checks whether every required operating process has adequate staffing and whether employee assignments satisfy the configured scheduling rules. The roster is considered valid only when mandatory conflicts have been resolved. Publishing is subject to mandatory conflict validation.

The scheduling logic is deterministic so that the same input conditions produce reproducible scheduling decisions.

### 3. How did you handle the difference between single-resource brands and brands with multiple employees?

I handled this through configurable employee-to-brand and employee-to-process assignments rather than using separate scheduling logic for each brand type.

For single-resource brands, one dedicated employee can be assigned across all the processes configured for that brand. The scheduler and validator must ensure that this resource is available whenever those processes require coverage.

For multi-resource brands, multiple employees can be assigned to different processes or share responsibility for the same process. Assignment roles and workload allocations help represent these relationships.

The sample dataset contains 25 brands: 20 single-resource brands and 5 multi-resource brands. This represents an 80:20 distribution and demonstrates both dedicated-resource and shared-resource staffing patterns.

### 4. What happens when an employee manages all processes for a brand but is unavailable on a required working day?

The system evaluates employee availability against the operating requirements of each assigned process.

If the employee becomes unavailable on a day when a process requires coverage, the roster validator identifies the resulting coverage gap and reports it as a mandatory conflict.

The operations manager can review the affected process, examine available staffing options, and make a manual roster adjustment where an eligible alternative resource exists. The updated roster must be validated again before it can be published.

The system does not silently treat an uncovered required working day as a valid assignment.

### 5. How does your system handle conflicting requirements or insufficient staffing?

SmartRoster separates mandatory scheduling constraints from employee preferences.

Mandatory constraints include required process coverage, employee availability, applicable working calendars, and staffing requirements. Preference-related conditions are tracked separately as warnings.

The validation system identifies issues such as insufficient process coverage, unavailable employees, conflicting assignments, incompatible shifts, and scheduling-rule violations.

The application displays unresolved conflicts so that an operations manager can investigate and resolve them. A roster with unresolved mandatory conflicts cannot proceed through the publishing workflow.

This approach prioritizes operational coverage and rule compliance over individual preferences when both cannot be satisfied.

### 6. Which parts of the process did you automate, and which did you leave under human control? Why?

I automated the parts of roster planning that require consistent rule evaluation and repetitive calculations.

**Automated:**
- Monthly roster generation.
- Employee availability and operating-calendar evaluation.
- Weekly-off and holiday handling.
- Staffing and process-coverage validation.
- Mandatory conflict and preference-warning detection.
- Roster revision and revalidation workflows.

**Kept under human control:**
- Creating and modifying employee, brand, process, and pod configurations.
- Reviewing unresolved conflicts.
- Deciding how to resolve exceptional staffing situations.
- Making manual roster adjustments.
- Reviewing and publishing a valid roster.

I chose this approach because scheduling rules can be automated reliably, but operational managers should retain control over decisions involving client priorities, exceptional circumstances, and resource allocation.

### 7. If the company doubled its team and brand count, what would you change about your solution?

The current architecture separates the frontend, backend API, database models, scheduling engine, and validation logic. This provides a foundation for scaling without redesigning the entire application.

If the team and brand count doubled, I would focus on:

- Introducing background job processing for large roster-generation requests.
- Optimizing database queries and adding indexes for frequently accessed scheduling relationships.
- Improving pagination and filtering for large employee, brand, and roster datasets.
- Adding caching for frequently requested read-only information.
- Monitoring scheduling performance and API response times.
- Improving automated load and integration testing.
- Considering a more advanced optimization approach if scheduling constraints become significantly more complex.

I would preserve the existing separation between scheduling, validation, and application APIs so that each area can evolve independently.

### 8. If you had one additional week to work on this, what would you improve first?

My first priority would be to improve scheduling quality and operational visibility rather than adding features that do not directly improve roster reliability.

I would focus on:

1. **Scheduling optimization:** Improve fairness in weekly-off distribution and workload balancing across employees.
2. **Conflict resolution:** Provide clearer explanations and more useful alternative-resource suggestions for unresolved coverage gaps.
3. **Regression testing:** Expand end-to-end tests for complex combinations of leave, comp-offs, overlapping assignments, and process-specific calendars.
4. **Roster reporting:** Add convenient CSV or Excel exports for operations teams.
5. **Approval workflow:** Introduce a structured review and approval process for pod leads and operations managers.
6. **Performance:** Test roster generation with larger datasets and optimize the scheduling engine where necessary.

I would prioritize reliable coverage, explainable scheduling decisions, and a smooth review workflow before introducing more advanced automation.

## Environment and Security Notes

- Do not commit `.env` files or real credentials.
- Keep database passwords and production secret keys outside source control.
- Local database files and database backups are excluded through `.gitignore`.
- Do not upload the local demo database or backup files to a public repository.
- Configure production environment variables separately before deployment.
- Use a secure, unique `SECRET_KEY` in production.

## Current Verification

The following checks have been completed during development:

- Backend automated tests: 47 passed.
- Python compilation check: passed.
- Backend dependency check: no broken requirements found.
- Frontend production build: successful.

## Future Deployment

For production deployment, configure the backend and frontend hosting environments, production database credentials, a secure `SECRET_KEY`, and the allowed CORS origins.

The application should be deployed with realistic sample data and tested through its publicly accessible URL before submission.
