"""Management command to seed synthetic symposium data for VolunteerConnect - Live Shift Planner."""

from datetime import time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User, Volunteer
from events.models import Announcement, AuditLog, Event, Zone
from shifts.models import Attendance, IdempotencyRecord, Shift, Signup


class Command(BaseCommand):
    help = "Seed Arun, coordinators, student volunteers, TechNova 2026 Symposium, zones, shifts, and logs."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Clear existing domain records and re-seed fresh symposium data.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            IdempotencyRecord.objects.all().delete()
            Attendance.objects.all().delete()
            Signup.objects.all().delete()
            Shift.objects.all().delete()
            Announcement.objects.all().delete()
            AuditLog.objects.all().delete()
            Zone.objects.all().delete()
            Event.objects.all().delete()
            Volunteer.objects.all().delete()
            User.objects.all().delete()

        if User.objects.filter(username="arun").exists() and not options["reset"]:
            self.stdout.write(self.style.WARNING("Symposium seed data already exists. Use --reset to rebuild."))
            return

        # 1. Leadership & Coordinators (Arun at top position + Ravi, Srikanth, Raj, Krish)
        arun = User.objects.create_user(
            username="arun",
            password="campus2026",
            first_name="Arun",
            role=User.Role.ADMIN,
            display_title="Super Admin · Project Lead",
            avatar_color="#8B5CF6",
            is_staff=True,
            is_superuser=True,
        )
        ravi = User.objects.create_user(
            username="ravi",
            password="campus2026",
            first_name="Ravi",
            role=User.Role.ORGANIZER,
            display_title="Event Organizer · TechNova Lead",
            avatar_color="#38BDF8",
        )
        srikanth = User.objects.create_user(
            username="srikanth",
            password="campus2026",
            first_name="Srikanth",
            role=User.Role.ORGANIZER,
            display_title="Event Organizer · Logistics",
            avatar_color="#38BDF8",
        )
        raj = User.objects.create_user(
            username="raj",
            password="campus2026",
            first_name="Raj",
            role=User.Role.ZONE_LEAD,
            display_title="Zone Lead · Registration & Food",
            avatar_color="#F59E0B",
        )
        krish = User.objects.create_user(
            username="krish",
            password="campus2026",
            first_name="Krish",
            role=User.Role.ZONE_LEAD,
            display_title="Zone Lead · Stage & Tech Support",
            avatar_color="#F59E0B",
        )

        # 2. Normal Student Volunteers (Rekha, Raju, Priya, Kavin, Divya, Sanjay + normal campus names)
        student_specs = [
            ("rekha", "Rekha", "VOL-001", "23CSE014", "CSE", 3, "Desk & Check-In", "Available Morning Session"),
            ("raju", "Raju", "VOL-002", "23IT022", "IT", 3, "AV & Stage Cueing", "Available Full Day"),
            ("priya", "Priya", "VOL-003", "23ECE009", "ECE", 2, "Guest Hospitality", "Available Morning & Afternoon"),
            ("kavin", "Kavin", "VOL-004", "23AIDS07", "AI & DS", 3, "Lab & Network Ops", "Available Full Day"),
            ("divya", "Divya", "VOL-005", "23CSE041", "CSE", 2, "Registration Desk", "Available Morning & Valedictory"),
            ("sanjay", "Sanjay", "VOL-006", "23EEE019", "EEE", 4, "Floor Coordination", "Available Morning Session"),
            ("karthik", "Karthik", "VOL-007", "23CSE052", "CSE", 3, "Coding Lab Support", "Available Full Day"),
            ("ananya", "Ananya", "VOL-008", "23IT031", "IT", 2, "System & LAN Setup", "Available Full Day"),
            ("vignesh", "Vignesh", "VOL-009", "23ECE044", "ECE", 3, "Hardware & Projector Ops", "Available Morning Session"),
            ("meena", "Meena", "VOL-010", "23AIDS18", "AI & DS", 2, "Food & Hospitality", "Available Afternoon Session"),
            ("surya", "Surya", "VOL-011", "23MECH12", "MECH", 4, "Catering Flow Control", "Available Afternoon Session"),
            ("nandhini", "Nandhini", "VOL-012", "23CSE067", "CSE", 3, "Certificate & Kit Desk", "Available Afternoon Session"),
            ("praveen", "Praveen", "VOL-013", "23IT049", "IT", 3, "Prize & Stage Support", "Available Afternoon Session"),
            ("deepika", "Deepika", "VOL-014", "23ECE028", "ECE", 2, "Expo Stall Guidance", "Available Day 2 & 3"),
            ("harish", "Harish", "VOL-015", "23EEE033", "EEE", 3, "Gate Entry & Crowd Ops", "Available Day 2 & 3"),
            ("sneha", "Sneha", "VOL-016", "23CSE075", "CSE", 2, "Participant Helpdesk", "Available Day 2 & 3"),
        ]
        volunteers = {}
        for uname, fname, vcode, roll, dept, yr, skill, avail in student_specs:
            u = User.objects.create_user(
                username=uname,
                password="campus2026",
                first_name=fname,
                role=User.Role.VOLUNTEER,
                display_title=f"Student Volunteer · {dept}",
                avatar_color="#10E09A",
            )
            volunteers[uname] = Volunteer.objects.create(
                user=u,
                volunteer_code=vcode,
                roll_number=roll,
                department=dept,
                year_of_study=yr,
                skill_tag=skill,
                availability_note=avail,
            )

        # 3. College Symposium Events
        today = timezone.localdate()
        technova = Event.objects.create(
            code="EVT-2026-01",
            title="TechNova 2026 — National Technical Symposium",
            category=Event.Category.SYMPOSIUM,
            venue="Main Auditorium & CS Block",
            event_date=today,
            start_time=time(8, 0),
            end_time=time(18, 0),
            status=Event.Status.LIVE,
            description="Annual inter-college technical symposium featuring paper presentations, coding arena, and hack-sprint.",
            created_by=arun,
        )
        kalaivizha = Event.objects.create(
            code="EVT-2026-02",
            title="KalaiVizha 2026 — Cultural & Innovation Fest",
            category=Event.Category.CULTURAL,
            venue="Open Air Theatre",
            event_date=today + timedelta(days=2),
            start_time=time(9, 0),
            end_time=time(19, 0),
            status=Event.Status.UPCOMING,
            description="Campus cultural showcase, project expo, and evening stage performances.",
            created_by=ravi,
        )

        # 4. Zones
        z_reg = Zone.objects.create(
            code="ZN-REG",
            event=technova,
            name="Registration Counter",
            location_hint="Main Auditorium Foyer",
            accent_color="#10E09A",
            lead=raj,
        )
        z_stg = Zone.objects.create(
            code="ZN-STG",
            event=technova,
            name="Stage Management",
            location_hint="Auditorium Main Stage",
            accent_color="#8B5CF6",
            lead=krish,
        )
        z_food = Zone.objects.create(
            code="ZN-FOOD",
            event=technova,
            name="Food Management",
            location_hint="North Courtyard",
            accent_color="#F59E0B",
            lead=raj,
        )
        z_tech = Zone.objects.create(
            code="ZN-TECH",
            event=technova,
            name="Technical Support",
            location_hint="CS Block Lab 1 & 2",
            accent_color="#38BDF8",
            lead=krish,
        )
        z_coord = Zone.objects.create(
            code="ZN-COORD",
            event=technova,
            name="Event Coordination",
            location_hint="Central Control Desk",
            accent_color="#FF6B4A",
            lead=ravi,
        )
        z_kalai = Zone.objects.create(
            code="ZN-KALAI",
            event=kalaivizha,
            name="Welcome & Expo Desk",
            location_hint="OAT Gate 1",
            accent_color="#10E09A",
            lead=raj,
        )

        # 5. Shifts
        sh_reg = Shift.objects.create(
            code="SHF-101",
            event=technova,
            zone=z_reg,
            title="Morning Delegate Check-In",
            shift_date=today,
            start_time=time(8, 30),
            end_time=time(11, 30),
            capacity=4,
            status=Shift.Status.OPEN,
            notes="Badge distribution & QR desk",
            created_by=ravi,
        )
        sh_stg = Shift.objects.create(
            code="SHF-102",
            event=technova,
            zone=z_stg,
            title="Inaugural & Keynote Stage Ops",
            shift_date=today,
            start_time=time(9, 0),
            end_time=time(12, 0),
            capacity=3,
            status=Shift.Status.FULL,
            notes="Mic handover & speaker cues",
            created_by=ravi,
        )
        sh_tech = Shift.objects.create(
            code="SHF-103",
            event=technova,
            zone=z_tech,
            title="Coding Contest Lab Support",
            shift_date=today,
            start_time=time(9, 30),
            end_time=time(12, 30),
            capacity=3,
            status=Shift.Status.FULL,
            notes="Workstation & LAN checks",
            created_by=srikanth,
        )
        sh_food = Shift.objects.create(
            code="SHF-104",
            event=technova,
            zone=z_food,
            title="Lunch Coupon & Hospitality Desk",
            shift_date=today,
            start_time=time(12, 0),
            end_time=time(14, 30),
            capacity=3,
            status=Shift.Status.FULL,
            notes="Refreshment counter flow",
            created_by=srikanth,
        )
        sh_coord = Shift.objects.create(
            code="SHF-105",
            event=technova,
            zone=z_coord,
            title="Valedictory & Certificate Desk",
            shift_date=today,
            start_time=time(14, 30),
            end_time=time(17, 30),
            capacity=4,
            status=Shift.Status.OPEN,
            notes="Prize kits & participant certificates",
            created_by=ravi,
        )
        sh_kalai = Shift.objects.create(
            code="SHF-201",
            event=kalaivizha,
            zone=z_kalai,
            title="Expo Stall Volunteer Briefing",
            shift_date=today + timedelta(days=2),
            start_time=time(9, 0),
            end_time=time(12, 0),
            capacity=5,
            status=Shift.Status.FULL,
            notes="Gate entry & stall allocation",
            created_by=ravi,
        )

        # 6. Signups & Attendance across all shifts with normal volunteer names
        now = timezone.now()

        def add_signup(code, shift, vol_key, status, reviewer=None, role_note="", att_status=None, att_note=""):
            sg = Signup.objects.create(
                code=code,
                shift=shift,
                volunteer=volunteers[vol_key],
                status=status,
                role_note=role_note,
                reviewed_by=reviewer,
                reviewed_at=now if reviewer else None,
            )
            if status == Signup.Status.APPROVED:
                Attendance.objects.update_or_create(
                    signup=sg,
                    defaults={
                        "status": att_status or Attendance.Status.NOT_CHECKED_IN,
                        "checked_in_at": now if att_status in (Attendance.Status.CHECKED_IN, Attendance.Status.COMPLETED) else None,
                        "marked_by": reviewer if att_status else None,
                        "notes": att_note,
                    },
                )
            return sg

        # SHF-101 Registration Counter (4/4 FULL)
        add_signup("SGN-1001", sh_reg, "rekha", Signup.Status.APPROVED, raj, "Desk Lead & Kit Counter", Attendance.Status.CHECKED_IN, "Checked in at Main Foyer")
        add_signup("SGN-1002", sh_reg, "divya", Signup.Status.APPROVED, raj, "QR Badge Scanner", Attendance.Status.CHECKED_IN, "Checked in on time")
        add_signup("SGN-1003", sh_reg, "priya", Signup.Status.PENDING, None, "Guest Welcome Desk")
        add_signup("SGN-1015", sh_reg, "deepika", Signup.Status.APPROVED, raj, "Participant Kit Issue", Attendance.Status.CHECKED_IN, "Checked in at Desk B")

        # SHF-102 Stage Management (3/3 FULL)
        add_signup("SGN-1004", sh_stg, "raju", Signup.Status.APPROVED, krish, "Stage Audio & Mic Cueing", Attendance.Status.CHECKED_IN, "Stage audio tested")
        add_signup("SGN-1005", sh_stg, "sanjay", Signup.Status.APPROVED, krish, "Speaker Escort & Timer", Attendance.Status.NOT_CHECKED_IN, "Scheduled 09:00 report")
        add_signup("SGN-1006", sh_stg, "kavin", Signup.Status.PENDING, None, "Slide Deck Control")

        # SHF-103 Technical Support (3/3 FULL)
        add_signup("SGN-1007", sh_tech, "karthik", Signup.Status.APPROVED, krish, "Lab 1 Judge Terminal", Attendance.Status.CHECKED_IN, "Lab 1 LAN verified")
        add_signup("SGN-1008", sh_tech, "ananya", Signup.Status.APPROVED, krish, "Lab 2 Network & Wi-Fi", Attendance.Status.CHECKED_IN, "Lab 2 switches online")
        add_signup("SGN-1009", sh_tech, "vignesh", Signup.Status.APPROVED, krish, "Projector & Power Backup", Attendance.Status.NOT_CHECKED_IN, "Assigned Lab 1-2")

        # SHF-104 Food & Hospitality (3/3 FULL)
        add_signup("SGN-1010", sh_food, "priya", Signup.Status.APPROVED, raj, "VIP Refreshment Desk", Attendance.Status.NOT_CHECKED_IN, "Afternoon duty")
        add_signup("SGN-1011", sh_food, "meena", Signup.Status.APPROVED, raj, "Coupon Verification", Attendance.Status.NOT_CHECKED_IN, "North Courtyard desk")
        add_signup("SGN-1012", sh_food, "surya", Signup.Status.APPROVED, raj, "Dining Queue Coordinator", Attendance.Status.NOT_CHECKED_IN, "North Courtyard gate")

        # SHF-105 Event Coordination (4/4 FULL)
        add_signup("SGN-1013", sh_coord, "nandhini", Signup.Status.APPROVED, ravi, "Certificate Printing & Sort", Attendance.Status.NOT_CHECKED_IN, "Control Desk")
        add_signup("SGN-1014", sh_coord, "praveen", Signup.Status.APPROVED, ravi, "Memento & Prize Staging", Attendance.Status.NOT_CHECKED_IN, "Auditorium Backstage")
        add_signup("SGN-1016", sh_coord, "harish", Signup.Status.APPROVED, ravi, "Guest Escort & Stage Entry", Attendance.Status.NOT_CHECKED_IN, "Main Auditorium Wing")
        add_signup("SGN-1017", sh_coord, "sneha", Signup.Status.APPROVED, ravi, "Feedback & Wrap-Up Desk", Attendance.Status.NOT_CHECKED_IN, "Foyer Control Point")

        # SHF-201 KalaiVizha Expo Desk (5/5 FULL on Day +2)
        add_signup("SGN-2001", sh_kalai, "deepika", Signup.Status.APPROVED, raj, "Stall Registration Lead", Attendance.Status.NOT_CHECKED_IN, "OAT Gate 1")
        add_signup("SGN-2002", sh_kalai, "harish", Signup.Status.APPROVED, raj, "Gate Security & Pass Check", Attendance.Status.NOT_CHECKED_IN, "OAT Gate 1")
        add_signup("SGN-2003", sh_kalai, "sneha", Signup.Status.APPROVED, raj, "Visitor Information Desk", Attendance.Status.NOT_CHECKED_IN, "OAT Plaza")
        add_signup("SGN-2004", sh_kalai, "karthik", Signup.Status.APPROVED, raj, "Project Expo Power Setup", Attendance.Status.NOT_CHECKED_IN, "Stall Row A")
        add_signup("SGN-2005", sh_kalai, "ananya", Signup.Status.APPROVED, raj, "Judging Sheet Coordinator", Attendance.Status.NOT_CHECKED_IN, "Stall Row B")

        for sh in Shift.objects.all():
            sh.refresh_operational_status(save=True)

        # 7. Announcements
        Announcement.objects.create(
            code="ANN-101",
            event=technova,
            zone=z_reg,
            title="TechNova 2026 Gate 1 Desk Open",
            message="Registration volunteers report to Main Auditorium Foyer 15 minutes before shift start for ID lanyards.",
            priority=Announcement.Priority.INFO,
            posted_by=arun,
        )
        Announcement.objects.create(
            code="ANN-102",
            event=technova,
            zone=z_stg,
            title="Keynote Speaker Cue Check at 08:50",
            message="Krish will conduct audio & slide clicker verification with Stage Management volunteers at 08:50 IST.",
            priority=Announcement.Priority.SCHEDULE_CHANGE,
            posted_by=ravi,
        )
        Announcement.objects.create(
            code="ANN-103",
            event=technova,
            zone=z_tech,
            title="CS Block Lab 1 & 2 Roster Filled",
            message="Karthik, Ananya, and Vignesh are confirmed for Coding Contest Lab Support.",
            priority=Announcement.Priority.INFO,
            posted_by=srikanth,
        )

        # 8. Seed Audit Logs
        AuditLog.objects.create(
            action="EVENT_CREATED",
            actor=arun,
            actor_name=arun.full_display_name,
            actor_role=arun.role,
            target_type="Event",
            target_id=technova.code,
            new_state={"title": technova.title, "status": technova.status},
            result=AuditLog.Result.ACCEPTED,
            reason="Initialized TechNova 2026 Symposium operations",
        )
        AuditLog.objects.create(
            action="SIGNUP_APPROVED",
            actor=raj,
            actor_name=raj.full_display_name,
            actor_role=raj.role,
            target_type="Signup",
            target_id="SGN-1001",
            old_state={"status": "PENDING"},
            new_state={"status": "APPROVED", "volunteer": "VOL-001", "shift": "SHF-101"},
            result=AuditLog.Result.ACCEPTED,
            reason="Approved Rekha for Morning Delegate Check-In",
        )
        AuditLog.objects.create(
            action="CHECKIN_MARKED",
            actor=krish,
            actor_name=krish.full_display_name,
            actor_role=krish.role,
            target_type="Attendance",
            target_id="SGN-1004",
            old_state={"status": "NOT_CHECKED_IN"},
            new_state={"status": "CHECKED_IN", "volunteer": "VOL-002", "shift": "SHF-102"},
            result=AuditLog.Result.ACCEPTED,
            reason="Raju checked in at Auditorium Main Stage",
        )
        AuditLog.objects.create(
            action="VOLUNTEER_ASSIGNED",
            actor=krish,
            actor_name=krish.full_display_name,
            actor_role=krish.role,
            target_type="Signup",
            target_id="SGN-1007",
            new_state={"status": "APPROVED", "volunteer": "VOL-007", "shift": "SHF-103"},
            result=AuditLog.Result.ACCEPTED,
            reason="Assigned Karthik to Coding Contest Lab Support",
        )

        self.stdout.write(self.style.SUCCESS("Successfully seeded all normal volunteer slots for VolunteerConnect!"))
