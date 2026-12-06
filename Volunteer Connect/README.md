# VolunteerConnect - Live Shift Planner

**Cybernaut Mini Project · SRS 10 (Django Framework)**  
**Project Title:** `VolunteerConnect - Live Shift Planner`  
**Lead Administrator:** Arun (`arun`)

---

## 1. What Is This Project? (Simple Explanation)

When a college organizes a symposium like **TechNova 2026** or a cultural fest like **KalaiVizha 2026**, different zones—Registration Counter, Stage Management, Food Management, Technical Support, and Event Coordination—need student volunteers across timed shifts.

Without a live coordination system, two volunteers can claim the last remaining seat at the same time, students accidentally register for overlapping shifts, and organizers have outdated headcounts.

**VolunteerConnect - Live Shift Planner** solves this with a role-based Django **Campus Operations Command Center**:
- **Arun (Super Admin)** oversees the whole system, permissions, users, events, and audit logs.
- **Ravi & Srikanth (Event Organizers)** publish college events, create shifts, and adjust capacities.
- **Raj & Krish (Zone Leads)** approve volunteer requests and check in students inside their assigned zones.
- **Rekha, Raju, Priya, Kavin, Divya, Sanjay (Student Volunteers)** browse open shifts, register or withdraw safely, view schedule conflict alerts, and receive live announcements.

---

## 2. Unique UI/UX Design: Campus Operations Command Center

Rather than a generic white CRUD site, this project uses a dark **Campus Operations Command Center** interface (`static/css/command_center.css` + `static/js/live_sync.js`):
- **Deep Obsidian-Navy Canvas** (`#070b14` / `#101829`) with semantic telemetry accents:
  - **Mint Emerald (`#10E09A`)**: Open seats, approved status, live sync heartbeat
  - **Symposium Violet (`#8B5CF6`)**: Events, leadership hierarchy, active navigation
  - **Sky Cyan (`#38BDF8`)**: Checked-in on-site volunteers
  - **Electric Coral (`#FF6B4A`)**: Full/over-capacity alerts, schedule clashes, disconnected/stale banner
- **Visual Timeline Shift Planner**: Plots shift windows on a 07:00–20:00 timeline track so overlapping duties are immediately visible.
- **Live Volunteer Counter Wallboard (`/counter/`)**: High-contrast command display of **Registered**, **Approved**, **Checked In**, and **Open Seats**.
- **Stale / Disconnected Indicator**: Polls `/api/live-snapshot/` every 3 seconds, shows `Last Updated` timestamp, and displays a clear disconnected/stale warning banner (also testable via the **Simulate Offline** button in the top bar).

---

## 3. Sample Roster & Credentials

All seeded demo accounts use password **`campus2026`** (stored with Django PBKDF2 password hashing):

| Name | Username | Role | Scope / Department |
| :--- | :--- | :--- | :--- |
| **Arun** | `arun` | **Super Admin** | Top-level Project Administrator (full access) |
| **Ravi** | `ravi` | Event Organizer | TechNova Lead · Event Coordination Zone |
| **Srikanth** | `srikanth` | Event Organizer | Logistics & Hospitality |
| **Raj** | `raj` | Zone Lead | Registration Counter & Food Management |
| **Krish** | `krish` | Zone Lead | Stage Management & Technical Support |
| **Rekha** | `rekha` | Student Volunteer | `VOL-001` · `23CSE014` (CSE, Yr 3) |
| **Raju** | `raju` | Student Volunteer | `VOL-002` · `23IT022` (IT, Yr 3) |
| **Priya** | `priya` | Student Volunteer | `VOL-003` · `23ECE009` (ECE, Yr 2) |
| **Kavin** | `kavin` | Student Volunteer | `VOL-004` · `23AIDS07` (AI & DS, Yr 3) |
| **Divya** | `divya` | Student Volunteer | `VOL-005` · `23CSE041` (CSE, Yr 2) |
| **Sanjay** | `sanjay` | Student Volunteer | `VOL-006` · `23EEE019` (EEE, Yr 4) |
| **Karthik** | `karthik` | Student Volunteer | `VOL-007` · `23CSE052` (CSE, Yr 3) |
| **Ananya** | `ananya` | Student Volunteer | `VOL-008` · `23IT031` (IT, Yr 2) |
| **Vignesh** | `vignesh` | Student Volunteer | `VOL-009` · `23ECE044` (ECE, Yr 3) |
| **Meena** | `meena` | Student Volunteer | `VOL-010` · `23AIDS18` (AI & DS, Yr 2) |
| **Surya** | `surya` | Student Volunteer | `VOL-011` · `23MECH12` (MECH, Yr 4) |
| **Nandhini** | `nandhini` | Student Volunteer | `VOL-012` · `23CSE067` (CSE, Yr 3) |
| **Praveen** | `praveen` | Student Volunteer | `VOL-013` · `23IT049` (IT, Yr 3) |
| **Deepika** | `deepika` | Student Volunteer | `VOL-014` · `23ECE028` (ECE, Yr 2) |
| **Harish** | `harish` | Student Volunteer | `VOL-015` · `23EEE033` (EEE, Yr 3) |
| **Sneha** | `sneha` | Student Volunteer | `VOL-016` · `23CSE075` (CSE, Yr 2) |

---

## 4. Role-Permission Matrix (FR-03)

| Action / Endpoint | Arun (Admin) | Organizer (Ravi/Srikanth) | Zone Lead (Raj/Krish) | Volunteer (Rekha/Raju...) |
| :--- | :---: | :---: | :---: | :---: |
| View Dashboard, Wallboard & Planner | Yes | Yes | Yes | Yes |
| Register / Withdraw Own Shift | Yes* | Yes* | Yes* | Yes |
| Create Event / Add Zone / Enroll Student | Yes | Yes | No (`403`) | No (`403`) |
| Publish Shift / Adjust Capacity | Yes | Yes | Own Zone Only (`403` outside) | No (`403`) |
| Approve / Reject Signups & Check In | Yes | Yes | Own Zone Only (`403` outside) | No (`403`) |
| Post Announcements | Yes | Yes | Yes | No (`403`) |
| View Full Audit History | Yes | Yes | Yes | Own Actions Only |

*\*Coordinators assign student volunteers directly from the Shift Planner.*

---

## 5. Architecture, Concurrency & Data Integrity (FR-02, FR-05, FR-07)

- **Models**: `User`, `Volunteer`, `Event`, `Zone`, `Shift`, `Signup`, `Attendance`, `Announcement`, `AuditLog`, `IdempotencyRecord`.
- **Database Constraints**:
  - `uniq_active_signup_per_shift_volunteer`: Partial `UniqueConstraint` preventing duplicate `PENDING`/`APPROVED` signups for the same shift & volunteer.
  - `uniq_zone_name_per_event`: Prevents duplicate zone names in an event.
  - `chk_shift_min_capacity` & `chk_shift_valid_window`: Enforces `capacity >= 1` and `end_time > start_time`.
- **Simultaneous Last-Seat Protection**: `shifts/services.py` wraps mutations in `transaction.atomic()`, increments `Shift.version` immediately to acquire a database write lock (preventing SQLite read-then-write races), checks time overlaps and remaining capacity, and retries transient SQLite lock contention cleanly.
- **Idempotency**: Mutation forms include a UUID `idempotency_key` stored in `IdempotencyRecord` so accidental double-clicks replay safely without duplicating signups.
- **Mid-Session Capacity Reduction (CP-5)**: Reducing a shift's capacity below active registrations transitions the shift to `OVER_CAPACITY`, blocks new registrations, emits an urgent `Announcement`, and preserves 100% of existing `Signup` and `AuditLog` records.
- **Privacy**: Only synthetic campus identifiers (`roll_number`, `department`, `year_of_study`) are collected—never Aadhaar, health, financial, or home address data.

---

## 6. Clean Environment Setup & Run Instructions

```powershell
# 1. Create & activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
python -m pip install -r requirements.txt

# 3. Copy environment template (optional for custom local overrides)
Copy-Item .env.example .env

# 4. Run database migrations & seed TechNova 2026 Symposium data
python manage.py migrate
python manage.py seed_symposium --reset

# 5. Run the 16 automated tests
python manage.py test -v 2

# 6. Start the live development server
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

---

## 7. Two-Browser Live Demo & Viva Guide

1. **Window A (Normal Browser)**: Sign in as **Arun** (`arun` / `campus2026`) or **Ravi** (`ravi`) and open **Live Volunteer Counter** (`/counter/`) or **Command Dashboard** (`/`).
2. **Window B (Incognito / Second Browser)**: Sign in as **Kavin** (`kavin`) or **Divya** (`divya`) and open **Shift Planner** (`/planner/`).
3. Register or withdraw on a shift in **Window B** -> Watch **Window A** automatically update **Registered / Open Seats**, zone bars, `Last Synced` timestamp, and the live Audit Pulse within 3 seconds!
4. Click **Simulate Offline** in Window A to demonstrate the **Disconnected / Stale State** banner, then click **Reconnect** to resume live sync.
5. **Viva Quick Answers**:
   - *Why Django?* Built-in ORM, migrations, PBKDF2 auth, CSRF protection, and atomic transactions in one cohesive stack.
   - *What happens on simultaneous last-seat requests?* `register_volunteer_for_shift` acquires an atomic row write lock on `Shift` inside `transaction.atomic()`. Only the first request claims the seat; the second sees `active_count >= capacity` and is rejected (`409 Conflict`) and audited.
   - *What if a coordinator reduces capacity mid-session?* The shift switches to `OVER_CAPACITY`, blocks new signups, posts a remediation alert, and preserves all audit logs.
