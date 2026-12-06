"""Comprehensive functional, authorization, and concurrency tests for VolunteerConnect."""

import threading
import uuid
from datetime import date, time

from django.core.management import call_command
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from accounts.models import User, Volunteer
from events.models import Announcement, AuditLog, Event, Zone
from shifts.models import Attendance, Shift, Signup
from shifts.services import register_volunteer_for_shift


class VolunteerConnectWorkflowTests(TestCase):
    """Covers FR-01..FR-08: workflows, roles, conflicts, capacity reduction, search & live API."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_symposium", "--reset")
        technova = Event.objects.get(code="EVT-2026-01")
        z_coord = Zone.objects.get(code="ZN-COORD")
        arun = User.objects.get(username="arun")
        cls.open_test_shift = Shift.objects.create(
            code="SHF-OPEN-99",
            event=technova,
            zone=z_coord,
            title="Evening Wrap-Up Desk",
            shift_date=technova.event_date,
            start_time=time(18, 0),
            end_time=time(20, 0),
            capacity=3,
            created_by=arun,
        )

    def setUp(self):
        self.arun = User.objects.get(username="arun")
        self.ravi = User.objects.get(username="ravi")
        self.raj = User.objects.get(username="raj")
        self.krish = User.objects.get(username="krish")
        self.rekha_user = User.objects.get(username="rekha")
        self.raju_user = User.objects.get(username="raju")
        self.priya_user = User.objects.get(username="priya")
        self.kavin_user = User.objects.get(username="kavin")
        self.divya_user = User.objects.get(username="divya")

        self.sh_reg = Shift.objects.get(code="SHF-101")  # 4/4 FULL
        self.sh_stg = Shift.objects.get(code="SHF-102")  # 3/3 FULL
        self.sh_tech = Shift.objects.get(code="SHF-103")  # 09:30-12:30 (overlaps SHF-101 & SHF-102)
        self.sh_coord = Shift.objects.get(code="SHF-OPEN-99")  # 18:00-20:00 (open for signup tests)

    def test_01_seed_roster_and_arun_top_admin(self):
        self.assertEqual(self.arun.role, User.Role.ADMIN)
        self.assertTrue(self.arun.is_admin_role)
        self.assertEqual(Volunteer.objects.count(), 16)
        self.assertTrue(Event.objects.filter(code="EVT-2026-01").exists())
        for sh in Shift.objects.exclude(code="SHF-OPEN-99"):
            self.assertEqual(sh.active_count, sh.capacity, f"{sh.code} should have all volunteer slots filled")
            self.assertEqual(sh.status, Shift.Status.FULL)

    def test_02_student_registers_for_open_shift_successfully(self):
        # Kavin is in SHF-102 (09:00-12:00), free for SHF-105 (14:30-17:30)
        client = Client()
        client.force_login(self.kavin_user)
        resp = client.post(
            reverse("shifts:signup", args=[self.sh_coord.id]),
            {"idempotency_key": uuid.uuid4().hex},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 201)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        self.assertTrue(
            Signup.objects.filter(
                shift=self.sh_coord,
                volunteer=self.kavin_user.volunteer_profile,
                status=Signup.Status.PENDING,
            ).exists()
        )
        self.assertTrue(AuditLog.objects.filter(action="SIGNUP_CREATED", actor=self.kavin_user).exists())

    def test_03_duplicate_registration_rejected(self):
        # Rekha is already approved for SHF-101
        client = Client()
        client.force_login(self.rekha_user)
        resp = client.post(
            reverse("shifts:signup", args=[self.sh_reg.id]),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()["code"], "DUPLICATE_SIGNUP")
        self.assertTrue(
            AuditLog.objects.filter(
                action="SIGNUP_REJECTED",
                actor=self.rekha_user,
                result=AuditLog.Result.REJECTED,
            ).exists()
        )

    def test_04_overlapping_shift_rejected(self):
        # Rekha holds SHF-101 (08:30-11:30); SHF-103 (09:30-12:30) overlaps
        client = Client()
        client.force_login(self.rekha_user)
        resp = client.post(
            reverse("shifts:signup", args=[self.sh_tech.id]),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()["code"], "SHIFT_OVERLAP")
        self.assertTrue(AuditLog.objects.filter(action="OVERLAP_BLOCKED", result=AuditLog.Result.REJECTED).exists())

    def test_05_full_shift_rejects_new_signup(self):
        # SHF-102 is FULL (3/3). Create a free volunteer on an isolated shift window
        free_user = User.objects.create_user(username="arjun", password="campus2026", first_name="Arjun", role=User.Role.VOLUNTEER)
        Volunteer.objects.create(user=free_user, volunteer_code="VOL-099", roll_number="23CSE099", department="CSE", year_of_study=3)
        client = Client()
        client.force_login(free_user)
        resp = client.post(
            reverse("shifts:signup", args=[self.sh_stg.id]),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()["code"], "SHIFT_FULL")

    def test_06_volunteer_cannot_approve_signup_403(self):
        pending = Signup.objects.filter(status=Signup.Status.PENDING).first()
        client = Client()
        client.force_login(self.rekha_user)
        resp = client.post(
            reverse("shifts:review_signup", args=[pending.id]),
            {"decision": "APPROVE"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 403)
        pending.refresh_from_db()
        self.assertEqual(pending.status, Signup.Status.PENDING)
        self.assertTrue(AuditLog.objects.filter(action="AUTH_DENIED", actor=self.rekha_user).exists())

    def test_07_zone_lead_cannot_manage_other_zone_403(self):
        # Raj leads Registration & Food; Krish leads Stage & Tech.
        # Raj attempting to update capacity of Stage shift SHF-102 must return 403.
        client = Client()
        client.force_login(self.raj)
        resp = client.post(
            reverse("shifts:update_capacity", args=[self.sh_stg.id]),
            {"capacity": 10},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 403)
        self.sh_stg.refresh_from_db()
        self.assertEqual(self.sh_stg.capacity, 3)

    def test_08_direct_url_bypass_blocked_for_volunteer(self):
        client = Client()
        client.force_login(self.raju_user)
        self.assertEqual(client.get(reverse("shifts:approvals")).status_code, 403)
        self.assertEqual(
            client.post(reverse("shifts:create_shift"), {"title": "Rogue Shift"}).status_code,
            403,
        )
        self.assertEqual(
            client.post(reverse("events:event_list"), {"form_action": "create_event", "title": "Hack"}).status_code,
            403,
        )

    def test_09_withdrawal_frees_seat_and_updates_shift_status(self):
        # SHF-102 is FULL (3/3) with Kavin pending. Kavin withdraws -> open seats becomes 1 & status OPEN
        kavin_signup = Signup.objects.get(shift=self.sh_stg, volunteer=self.kavin_user.volunteer_profile)
        client = Client()
        client.force_login(self.kavin_user)
        resp = client.post(
            reverse("shifts:withdraw_signup", args=[kavin_signup.id]),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.sh_stg.refresh_from_db()
        self.assertEqual(self.sh_stg.open_seats, 1)
        self.assertEqual(self.sh_stg.status, Shift.Status.OPEN)
        self.assertTrue(AuditLog.objects.filter(action="SIGNUP_WITHDRAWN", target_id=kavin_signup.code).exists())

    def test_10_non_owner_volunteer_cannot_withdraw_other_signup(self):
        priya_signup = Signup.objects.get(shift=self.sh_reg, volunteer=self.priya_user.volunteer_profile)
        client = Client()
        client.force_login(self.raju_user)
        resp = client.post(
            reverse("shifts:withdraw_signup", args=[priya_signup.id]),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 403)
        priya_signup.refresh_from_db()
        self.assertEqual(priya_signup.status, Signup.Status.PENDING)

    def test_11_capacity_reduction_mid_session_preserves_audit_and_blocks_new_signups(self):
        # CP-5 Hidden Challenge: SHF-101 has 3 active signups, capacity 4.
        # Ravi reduces capacity to 2 -> OVER_CAPACITY, existing signups & logs preserved, new signup blocked.
        initial_audit_count = AuditLog.objects.count()
        client = Client()
        client.force_login(self.ravi)
        resp = client.post(
            reverse("shifts:update_capacity", args=[self.sh_reg.id]),
            {"capacity": 2, "reason": "Mentor capacity reduction drill"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertEqual(data["status"], Shift.Status.OVER_CAPACITY)
        self.assertEqual(data["over_by"], 2)
        self.assertGreater(AuditLog.objects.count(), initial_audit_count)
        self.assertTrue(Announcement.objects.filter(title__icontains="SHF-101").exists())

        # New signup by a free volunteer must be blocked
        free_user = User.objects.create_user(username="tara", password="campus2026", first_name="Tara", role=User.Role.VOLUNTEER)
        Volunteer.objects.create(user=free_user, volunteer_code="VOL-098", roll_number="23IT098", department="IT", year_of_study=2)
        client.force_login(free_user)
        blocked = client.post(
            reverse("shifts:signup", args=[self.sh_reg.id]),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["code"], "SHIFT_FULL")

    def test_12_idempotency_key_prevents_duplicate_mutation(self):
        idem_key = f"idem-{uuid.uuid4().hex}"
        client = Client()
        client.force_login(self.divya_user)
        r1 = client.post(
            reverse("shifts:signup", args=[self.sh_coord.id]),
            {"idempotency_key": idem_key},
            HTTP_ACCEPT="application/json",
        )
        r2 = client.post(
            reverse("shifts:signup", args=[self.sh_coord.id]),
            {"idempotency_key": idem_key},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertTrue(r2.json()["data"].get("idempotent_replay"))
        self.assertEqual(
            Signup.objects.filter(shift=self.sh_coord, volunteer=self.divya_user.volunteer_profile).count(),
            1,
        )

    def test_13_approval_and_attendance_updates_live_snapshot(self):
        pending_priya = Signup.objects.get(shift=self.sh_reg, volunteer=self.priya_user.volunteer_profile)
        client = Client()
        client.force_login(self.raj)  # Zone lead for ZN-REG

        approve_resp = client.post(
            reverse("shifts:review_signup", args=[pending_priya.id]),
            {"decision": "APPROVE"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(approve_resp.status_code, 200)

        checkin_resp = client.post(
            reverse("shifts:mark_attendance", args=[pending_priya.id]),
            {"attendance_status": Attendance.Status.CHECKED_IN},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(checkin_resp.status_code, 200)

        snap = client.get(reverse("shifts:api_live_snapshot"))
        self.assertEqual(snap.status_code, 200)
        totals = snap.json()["totals"]
        self.assertGreaterEqual(totals["checked_in"], 4)
        self.assertIn("server_time", snap.json())

    def test_14_server_side_search_and_filters(self):
        client = Client()
        client.force_login(self.arun)
        r_planner = client.get(reverse("shifts:planner"), {"q": "Keynote"})
        self.assertEqual(r_planner.status_code, 200)
        self.assertContains(r_planner, "SHF-102")
        self.assertNotContains(r_planner, "SHF-104")

        r_roster = client.get(reverse("accounts:roster"), {"department": "CSE"})
        self.assertEqual(r_roster.status_code, 200)
        self.assertContains(r_roster, "Rekha")

    def test_15_rejected_overlap_is_audited_and_visible(self):
        # Attempt coordinator assignment of Rekha to overlapping SHF-103 via Arun
        client = Client()
        client.force_login(self.arun)
        resp = client.post(
            reverse("shifts:signup", args=[self.sh_tech.id]),
            {"volunteer_id": self.rekha_user.volunteer_profile.id, "auto_approve": "1"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()["code"], "SHIFT_OVERLAP")
        r_audit = client.get(reverse("events:audit_log"), {"result": "REJECTED"})
        self.assertEqual(r_audit.status_code, 200)
        self.assertContains(r_audit, "OVERLAP_BLOCKED")

    def test_17_all_command_center_pages_render_200(self):
        client = Client()
        self.assertEqual(client.get(reverse("accounts:login")).status_code, 200)
        self.assertEqual(client.get(reverse("shifts:api_health")).status_code, 200)
        client.force_login(self.arun)
        for route_name in (
            "events:dashboard",
            "shifts:counter",
            "shifts:planner",
            "events:event_list",
            "shifts:approvals",
            "accounts:roster",
            "events:announcements",
            "events:audit_log",
            "shifts:api_live_snapshot",
        ):
            resp = client.get(reverse(route_name))
            self.assertEqual(resp.status_code, 200, f"{route_name} returned {resp.status_code}")


class ConcurrencyLastSeatTests(TransactionTestCase):
    """Test 16: Real multi-threaded race on the last available seat."""

    def setUp(self):
        self.arun = User.objects.create_user(
            username="arun_conc",
            password="campus2026",
            first_name="Arun",
            role=User.Role.ADMIN,
        )
        self.v1_user = User.objects.create_user(username="vol_a", password="campus2026", first_name="VolA", role=User.Role.VOLUNTEER)
        self.v2_user = User.objects.create_user(username="vol_b", password="campus2026", first_name="VolB", role=User.Role.VOLUNTEER)
        self.v1 = Volunteer.objects.create(user=self.v1_user, volunteer_code="VOL-A1", roll_number="24CS101", department="CSE", year_of_study=2)
        self.v2 = Volunteer.objects.create(user=self.v2_user, volunteer_code="VOL-B2", roll_number="24CS102", department="IT", year_of_study=2)

        ev = Event.objects.create(
            code="EVT-RACE-01",
            title="Concurrency Symposium",
            venue="Lab 1",
            event_date=date(2026, 12, 10),
            start_time=time(9, 0),
            end_time=time(17, 0),
            status=Event.Status.LIVE,
            created_by=self.arun,
        )
        zn = Zone.objects.create(code="ZN-RACE", event=ev, name="Race Desk", lead=self.arun)
        self.last_seat_shift = Shift.objects.create(
            code="SHF-LAST1",
            event=ev,
            zone=zn,
            title="Single Seat Desk",
            shift_date=date(2026, 12, 10),
            start_time=time(10, 0),
            end_time=time(12, 0),
            capacity=1,
            created_by=self.arun,
        )

    def test_16_simultaneous_last_seat_allows_only_one_signup(self):
        barrier = threading.Barrier(2)
        results = []
        lock = threading.Lock()

        def attempt_signup(user):
            try:
                barrier.wait(timeout=5)
                res = register_volunteer_for_shift(actor=user, shift_id=self.last_seat_shift.id)
                with lock:
                    results.append(res)
            finally:
                connections.close_all()

        t1 = threading.Thread(target=attempt_signup, args=(self.v1_user,))
        t2 = threading.Thread(target=attempt_signup, args=(self.v2_user,))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        self.assertEqual(len(results), 2)
        successes = [r for r in results if r.ok]
        rejections = [r for r in results if not r.ok]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(rejections), 1)
        self.assertEqual(rejections[0].status_code, 409)
        self.last_seat_shift.refresh_from_db()
        self.assertEqual(self.last_seat_shift.active_count, 1)
        self.assertEqual(self.last_seat_shift.open_seats, 0)
        self.assertEqual(self.last_seat_shift.status, Shift.Status.FULL)
