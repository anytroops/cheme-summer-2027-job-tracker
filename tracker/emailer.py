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
SEND_HOUR_ET = 6
WELCOME_OTHER_LIMIT = 15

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


_FONT = "font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;"


def _card(job: Job) -> str:
    """One role as a self-contained table with inline styles, so every mail app keeps the spacing."""
    esc = html.escape
    label, color, background = _TIER_BADGE.get(job.tier, _TIER_BADGE[0])
    badge = (
        f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;'
        f'color:{color};background-color:{background};">{label}</span>&nbsp;&nbsp;'
        if label
        else ""
    )
    location = esc(short_location(job.location) or "Location not listed")
    role_type = esc(ROLE_LABELS.get(job.role, ""))
    url = esc(job.apply_url, quote=True)
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="border-collapse:separate;background-color:#ffffff;border:1px solid #d9dee7;border-radius:12px;">'
        f'<tr><td style="padding:18px 20px;{_FONT}">'
        f'<p style="margin:0 0 4px 0;font-size:18px;line-height:24px;font-weight:700;color:#111827;">{esc(job.company)}</p>'
        f'<p style="margin:0 0 10px 0;font-size:15px;line-height:22px;color:#374151;">{esc(job.title)}</p>'
        f'<p style="margin:0 0 12px 0;font-size:14px;line-height:20px;color:#6b7280;">📍&nbsp;{location}</p>'
        f'<p style="margin:0 0 16px 0;font-size:12px;line-height:20px;color:#6b7280;">{badge}{role_type}</p>'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        '<td style="background-color:#6d28d9;border-radius:8px;">'
        f'<a href="{url}" style="display:inline-block;padding:11px 22px;{_FONT}font-size:15px;font-weight:700;'
        'color:#ffffff;text-decoration:none;">Apply here &rarr;</a></td></tr></table>'
        '</td></tr></table>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        '<tr><td style="height:16px;line-height:16px;font-size:1px;">&nbsp;</td></tr></table>'
    )


def _section_header(title: str, count: int) -> str:
    return (
        f'<p style="margin:28px 0 14px 0;padding:0 0 8px 0;border-bottom:2px solid #6d28d9;{_FONT}'
        f'font-size:21px;line-height:28px;font-weight:800;color:#111827;">{title}'
        f'<span style="font-size:15px;font-weight:600;color:#6b7280;">&nbsp;&nbsp;{count} role{"s" if count != 1 else ""}</span></p>'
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
            f'<p style="margin:0 0 16px 4px;{_FONT}font-size:14px;line-height:20px;color:#6b7280;">'
            f"…plus {extra} more elsewhere in the U.S. (top programs shown first).</p>"
            if extra
            else ""
        )
        sections.append(
            f"<tr><td>{_section_header(title, len(group))}{cards}{more}</td></tr>"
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
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body style="margin:0;padding:0;background-color:#f3f4f6;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f3f4f6;">
<tr><td align="center" style="padding:20px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
  <tr><td style="background:linear-gradient(135deg,#7c3aed,#db2777);background-color:#7c3aed;border-radius:18px;padding:26px 24px;color:#ffffff;">
    <p style="margin:0;font-size:26px;line-height:32px;font-weight:800;color:#ffffff;">{hello} 👋</p>
    <p style="margin:10px 0 0 0;font-size:16px;line-height:24px;color:#ffffff;">{html.escape(intro)}</p>
  </td></tr>
  {''.join(sections)}
  <tr><td style="padding:12px 4px 0 4px;font-size:13px;color:#6b7280;line-height:20px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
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


def email_keys(job: Job) -> set[str]:
    """Identifiers that mark a role as already emailed: its link, and its company plus title."""
    from .applied import loose_key
    from .normalize import canonical_url, normalize_name

    keys = {f"title:{normalize_name(job.company)}|{normalize_name(job.title)}"}
    keys.add(loose_key(job))
    if job.apply_url:
        keys.add("url:" + canonical_url(job.apply_url).lower())
    return keys


def pending_jobs(jobs: list[Job], last_sent: str, sent_keys: set[str] | None = None) -> list[Job]:
    from .applied import loose_key
    from .pipeline import AGGREGATOR_SOURCES

    # The same role often arrives from two sources; keep one, preferring the employer's own site.
    unique: dict[str, Job] = {}
    direct = {"Workday", "Greenhouse", "Lever", "Ashby", "Oracle"}
    for job in sorted(jobs, key=lambda item: (item.source not in direct, item.source_id in AGGREGATOR_SOURCES)):
        if job.status == "active":
            unique.setdefault(loose_key(job), job)
    active = list(unique.values())
    if sent_keys:
        return [job for job in active if not (email_keys(job) & sent_keys)]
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
