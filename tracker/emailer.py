"""Friendly daily email digest of new internships, sent through Gmail SMTP."""
from __future__ import annotations

import html
import os
import smtplib
import ssl
from datetime import UTC, datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from .models import Job
from .normalize import ROLE_LABELS, short_location

EASTERN = ZoneInfo("America/New_York")
SEND_HOUR_ET = 8
WELCOME_OTHER_LIMIT = 25

_TIER_BADGE = {
    1: ("Top program", "#1d4ed8", "#dbeafe"),
    2: ("Strong program", "#047857", "#d1fae5"),
    3: ("Easier to get", "#b45309", "#fef3c7"),
    0: ("", "#475569", "#f1f5f9"),
}


def _sort(jobs: list[Job]) -> list[Job]:
    return sorted(jobs, key=lambda job: (job.tier or 9, job.company.lower(), job.title.lower()))


def _groups(jobs: list[Job]) -> list[tuple[str, list[Job]]]:
    nyc = [job for job in jobs if job.area in {"nyc", "both"}]
    chicago = [job for job in jobs if job.area == "chicago"]
    other = [job for job in jobs if not job.area]
    return [
        ("🗽 Near New York City", _sort(nyc)),
        ("🌆 Near Chicago", _sort(chicago)),
        ("🇺🇸 Everywhere else", _sort(other)),
    ]


_BADGE_CLASS = {1: "t1", 2: "t2", 3: "t3"}

_STYLE = """
.c{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:18px 20px;margin:0 0 14px 0}
.co{font-size:18px;font-weight:700;color:#0f172a}
.ti{font-size:15px;color:#334155;margin-top:4px;line-height:1.4}
.lo{font-size:14px;color:#64748b;margin-top:8px}
.mt{margin-top:10px;font-size:12px;color:#64748b}
.b{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;margin-right:6px}
.t1{color:#1d4ed8;background:#dbeafe}.t2{color:#047857;background:#d1fae5}.t3{color:#b45309;background:#fef3c7}
.ap{display:inline-block;margin-top:14px;background:#7c3aed;color:#ffffff !important;text-decoration:none;font-weight:700;font-size:15px;padding:10px 22px;border-radius:10px}
.h{padding:22px 0 12px 4px;font-size:20px;font-weight:800;color:#0f172a}
.n{font-size:14px;font-weight:600;color:#64748b}
"""


def _card(job: Job) -> str:
    esc = html.escape
    label = _TIER_BADGE.get(job.tier, _TIER_BADGE[0])[0]
    badge = f'<span class="b {_BADGE_CLASS[job.tier]}">{label}</span>' if label else ""
    location = esc(short_location(job.location) or "Location not listed")
    return (
        f'<div class="c"><div class="co">{esc(job.company)}</div><div class="ti">{esc(job.title)}</div>'
        f'<div class="lo">📍 {location}</div><div class="mt">{badge}{esc(ROLE_LABELS.get(job.role, ""))}</div>'
        f'<a class="ap" href="{esc(job.apply_url, quote=True)}">Apply here →</a></div>'
    )


def build_email(jobs: list[Job], *, greeting_name: str = "", welcome: bool = False) -> tuple[str, str, str]:
    """Return (subject, html_body, text_body)."""
    groups = _groups(jobs)
    near = sum(len(group) for title, group in groups if not title.startswith("🇺🇸"))
    count = len(jobs)
    plural = "s" if count != 1 else ""
    if welcome:
        subject = f"🎉 Your internship list is ready: {count} open role{plural}"
        intro = (
            "This is your first internship roundup! Below are chemical engineering related summer 2027 "
            "internships that are open right now. From now on you'll only get an email when new ones appear."
        )
    else:
        subject = f"✨ {count} new internship{plural} for you" + (f" ({near} near NYC/Chicago)" if near else "")
        intro = "New summer 2027 internships showed up since your last email. The ones near NYC and Chicago are first."
    hello = f"Hi {html.escape(greeting_name)}!" if greeting_name else "Hi there!"

    sections = []
    text_lines = [hello, "", intro, ""]
    for title, group in groups:
        if not group:
            continue
        shown = group
        extra = 0
        if welcome and title.startswith("🇺🇸") and len(group) > WELCOME_OTHER_LIMIT:
            shown, extra = group[:WELCOME_OTHER_LIMIT], len(group) - WELCOME_OTHER_LIMIT
        cards = "".join(_card(job) for job in shown)
        more = (
            f'<div class="lo" style="padding:0 0 14px 4px;">…plus {extra} more elsewhere in the U.S. '
            "(top programs shown first).</div>"
            if extra
            else ""
        )
        sections.append(
            f'<tr><td><div class="h">{title} <span class="n">({len(group)})</span></div>{cards}{more}</td></tr>'
        )
        text_lines.append(f"{title} ({len(group)})")
        for job in shown:
            text_lines.append(f"- {job.company}: {job.title} ({job.location}) {job.apply_url}")
        if extra:
            text_lines.append(f"...plus {extra} more")
        text_lines.append("")

    legend = (
        '<span style="color:#1d4ed8;font-weight:600;">Top program</span> = very competitive, big-name programs. '
        '<span style="color:#047857;font-weight:600;">Strong program</span> = large, well-known companies. '
        '<span style="color:#b45309;font-weight:600;">Easier to get</span> = solid companies where offers are more attainable.'
    )
    body = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>{_STYLE}</style></head><body style="margin:0;padding:0;background:#f5f3ff;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f5f3ff;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
  <tr><td style="background:linear-gradient(135deg,#7c3aed,#db2777);background-color:#7c3aed;border-radius:18px;padding:26px 24px;color:#ffffff;">
    <div style="font-size:26px;font-weight:800;">{hello} 👋</div>
    <div style="font-size:16px;margin-top:8px;line-height:1.5;">{html.escape(intro)}</div>
  </td></tr>
  {''.join(sections)}
  <tr><td style="padding:8px 4px 0 4px;font-size:13px;color:#64748b;line-height:1.6;">
    {legend}<br><br>Tip: apply soon. Popular internships can close within a few weeks.
  </td></tr>
</table>
</td></tr></table>
</body></html>"""
    return subject, body, "\n".join(text_lines)


def due_today(last_sent: str, now: datetime | None = None) -> bool:
    """True once per day, at or after SEND_HOUR_ET Eastern."""
    current = (now or datetime.now(UTC)).astimezone(EASTERN)
    if current.hour < SEND_HOUR_ET:
        return False
    if not last_sent:
        return True
    try:
        previous = datetime.fromisoformat(last_sent).astimezone(EASTERN)
    except ValueError:
        return True
    return previous.date() < current.date()


def pending_jobs(jobs: list[Job], last_sent: str) -> list[Job]:
    active = [job for job in jobs if job.status == "active"]
    if not last_sent:
        return active
    return [job for job in active if job.first_seen and job.first_seen > last_sent]


def send_email(subject: str, html_body: str, text_body: str) -> None:
    username = os.environ["EMAIL_USERNAME"].strip()
    password = os.environ["EMAIL_APP_PASSWORD"].replace(" ", "").strip()
    recipients = [item.strip() for item in os.environ["EMAIL_TO"].split(",") if item.strip()]
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"Internship Finder <{username}>"
    message["To"] = ", ".join(recipients)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=60) as smtp:
        smtp.login(username, password)
        smtp.send_message(message)


def email_configured() -> bool:
    return all(os.environ.get(name, "").strip() for name in ("EMAIL_USERNAME", "EMAIL_APP_PASSWORD", "EMAIL_TO"))
