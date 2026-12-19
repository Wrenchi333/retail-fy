"""Sending email over SMTP (any provider: Brevo's free plan, Gmail with an app password, ...).

With SMTP_HOST empty nothing is sent: in development the message is logged so the link can be copied from the
API's console; in production only the fact that it wasn't sent is logged, so sign-in links never land in logs.
"""

import logging
import smtplib
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger(__name__)


def send_mail(to: str, subject: str, body: str) -> None:
    s = get_settings()
    if not s.smtp_host:
        if s.environment == "prod":
            log.warning("Email to %s not sent: SMTP_HOST is not set", to)
        else:
            log.warning("Email not set up (SMTP_HOST empty). Would send to %s: %s\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"] = s.mail_from or s.smtp_user or ""
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password.get_secret_value() if s.smtp_password else "")
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError):
        log.exception("Could not send email to %s", to)  # runs after the response; the user can ask again
