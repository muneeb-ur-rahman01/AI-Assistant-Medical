"""Operator commands.

  python -m medivoice.cli create-user --role platform_admin --email admin@example.org --name "Ops Admin"
  python -m medivoice.cli seed-demo         # development only: demo clinic + one account per role
"""
from __future__ import annotations

import argparse
import getpass
import sys

from .auth import roles as R
from .auth.accounts import AccountError, create_user
from .config import get_settings
from .db import SessionLocal, init_db
from .models import Clinic, User, utcnow

DEMO_PASSWORD = "Demo-Pass-2026"


def _create_user(args) -> int:
    password = args.password or getpass.getpass("Password: ")
    with SessionLocal() as db:
        try:
            u = create_user(db, email=args.email, password=password, full_name=args.name, role=args.role,
                            clinic_id=args.clinic_id, must_change_password=not args.no_force_change)
        except AccountError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        db.commit()
        print(f"created {u.role} {u.email} ({u.id})")
    return 0


def _seed_demo(args) -> int:
    if get_settings().is_production:
        print("refusing to seed demo accounts in production", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        if db.query(User).filter_by(email="admin@medivoice.local").first():
            print("demo data already present")
            return 0
        clinics = []
        for name, city in (("City Care Clinic", "Lahore"), ("Green Valley Health Centre", "Islamabad")):
            c = Clinic(name=name, city=city, address="Demo address", phone="+92-000-0000000",
                       description=f"Demo clinic in {city} for development and testing.", status="approved",
                       reviewed_at=utcnow(), settings={"retention_days": 30})
            db.add(c)
            db.flush()
            clinics.append(c)
        pending = Clinic(name="Sunrise Family Practice", city="Karachi", status="pending",
                         description="Demo clinic awaiting approval.", settings={"retention_days": 30})
        db.add(pending)
        db.flush()
        accounts = [
            ("admin@medivoice.local", "Platform Admin", R.PLATFORM_ADMIN, None),
            ("safety@medivoice.local", "Safety Reviewer", R.SAFETY_REVIEWER, None),
            ("auditor@medivoice.local", "Audit Officer", R.AUDITOR, None),
            ("clinicadmin@citycare.local", "Ayesha Khan", R.CLINIC_ADMIN, clinics[0].id),
            ("doctor@citycare.local", "Dr. Bilal Ahmed", R.CLINICIAN, clinics[0].id),
            ("doctor@greenvalley.local", "Dr. Sara Malik", R.CLINICIAN, clinics[1].id),
            ("clinicadmin@sunrise.local", "Omar Siddiqui", R.CLINIC_ADMIN, pending.id),
            ("patient@medivoice.local", "Ali Raza", R.PATIENT, None),
        ]
        for email, name, role, clinic_id in accounts:
            create_user(db, email=email, password=DEMO_PASSWORD, full_name=name, role=role, clinic_id=clinic_id)
        db.commit()
    print(f"Demo accounts created (password for all: {DEMO_PASSWORD}):")
    for email, name, role, _ in accounts:
        print(f"  {role:16} {email}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="medivoice.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    cu = sub.add_parser("create-user")
    cu.add_argument("--role", required=True, choices=sorted(R.ALL_ROLES))
    cu.add_argument("--email", required=True)
    cu.add_argument("--name", required=True)
    cu.add_argument("--clinic-id")
    cu.add_argument("--password", help="omit to be prompted (recommended)")
    cu.add_argument("--no-force-change", action="store_true", help="do not require a password change at login")
    sub.add_parser("seed-demo")
    args = ap.parse_args()
    init_db()
    return _create_user(args) if args.cmd == "create-user" else _seed_demo(args)


if __name__ == "__main__":
    sys.exit(main())
