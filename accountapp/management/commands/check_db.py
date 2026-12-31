"""Safe MySQL database connectivity diagnostic command (never prints passwords or tokens).

Usage:
    python manage.py check_db
"""

from __future__ import annotations

import os
import sys

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import OperationalError, connection


class Command(BaseCommand):
    help = "Validate MySQL database settings and connectivity without exposing credentials."

    def handle(self, *args, **options):
        db = settings.DATABASES["default"]
        engine = db.get("ENGINE", "")
        host = str(db.get("HOST", "") or "")
        port = str(db.get("PORT", "") or "")
        name = str(db.get("NAME", "") or "")
        user = str(db.get("USER", "") or "")
        opts = db.get("OPTIONS") or {}
        ssl_on = "ssl" in opts
        is_render = bool(getattr(settings, "IS_RENDER", False))

        self.stdout.write(f"Database Engine : {engine}")
        self.stdout.write(f"Database Host   : {host or '<EMPTY>'}")
        self.stdout.write(f"Database Port   : {port or '<EMPTY>'}")
        self.stdout.write(f"Database Name   : {name or '<EMPTY>'}")
        self.stdout.write(f"Database User   : {user or '<EMPTY>'}")
        self.stdout.write(f"Password Set    : {'Yes' if db.get('PASSWORD') else 'No'}")
        self.stdout.write(f"SSL Enabled     : {'Yes' if ssl_on else 'No'}")
        self.stdout.write(f"On Render       : {'Yes' if is_render else 'No'}")

        if is_render and host in ("localhost", "127.0.0.1", ""):
            self.stderr.write(
                self.style.ERROR(
                    "ERROR: DB_HOST is unset or points to localhost/127.0.0.1 on Render. "
                    "Render has no local MySQL server — configure DB_HOST, DB_PORT, DB_NAME, "
                    "DB_USER, DB_PASSWORD (and DB_SSL=True if required), or set DATABASE_URL "
                    "to a hosted MySQL provider (Aiven, TiDB Cloud, or Railway MySQL)."
                )
            )
            sys.exit(1)

        try:
            connection.ensure_connection()
            with connection.cursor() as cur:
                cur.execute("SELECT VERSION(), DATABASE()")
                version, active_db = cur.fetchone()
                cur.execute("SHOW TABLES")
                table_count = len(cur.fetchall())
            self.stdout.write(
                self.style.SUCCESS(
                    f"OK: Connected to MySQL/MariaDB {version} (database={active_db}, tables={table_count})."
                )
            )
        except OperationalError as exc:
            err_text = str(exc)
            hint = "Check DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, firewall allowlist, and DB_SSL."
            if "mysqld.sock" in err_text:
                hint = (
                    "MySQL client tried a local Unix socket because DB_HOST is 'localhost' or empty. "
                    "Set DB_HOST to your remote hosted MySQL hostname (not localhost)."
                )
            elif "1045" in err_text:
                hint = "Authentication failed (error 1045). Verify DB_USER and DB_PASSWORD."
            elif "1049" in err_text:
                hint = "Unknown database (error 1049). Verify DB_NAME exists on the MySQL server."
            elif "2005" in err_text or "Name or service not known" in err_text:
                hint = "Could not resolve DB_HOST DNS name. Double-check the hostname copied from your provider."
            elif "2003" in err_text or "timed out" in err_text.lower():
                hint = "TCP connection failed/timed out. Check DB_PORT, firewall/IP allowlist, and server status."
            elif "SSL" in err_text.upper() or "TLS" in err_text.upper():
                hint = "SSL/TLS error. Set DB_SSL=True (and DB_SSL_CA if your provider requires a CA certificate)."
            self.stderr.write(self.style.ERROR(f"DB CONNECTION FAILED: {exc.__class__.__name__} — {err_text}"))
            self.stderr.write(self.style.WARNING(f"HINT: {hint}"))
            sys.exit(1)
