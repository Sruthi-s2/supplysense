"""Sending email (payment reminders). Locally every message goes to Mailpit; in the cloud, to the mail service."""

import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from app.config import settings


def send_email(*, to: str, subject: str, body: str, sender_name: str) -> bool:
    """Send one plain-text email. Returns False if email is not set up or the server cannot be reached."""
    if not settings.smtp_host:
        return False
    message = EmailMessage()
    message["From"] = formataddr((f"{sender_name} via SupplySense", settings.mail_from))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as server:
            server.send_message(message)
    except OSError:
        return False
    return True
