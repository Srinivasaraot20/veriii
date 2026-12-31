import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr


def send_portal_email(subject, body, to_emails, html_body=None, ignore_toggle=False):
    """
    Send an email using the database-stored EmailConfiguration singleton.

    Returns a tuple: (success: bool, message: str).
    Never raises SMTP/network exceptions so views will not 500.
    """
    try:
        from dashboard.models import EmailConfiguration

        config = EmailConfiguration.get_solo()
        if not ignore_toggle and not config.is_enabled:
            return False, 'Email service is turned off in Admin Settings.'

        if not config.smtp_host or not config.smtp_port:
            return False, 'SMTP host or port is not configured.'

        if isinstance(to_emails, str):
            recipients = [e.strip() for e in to_emails.split(',') if e.strip()]
        else:
            recipients = [str(e).strip() for e in (to_emails or []) if str(e).strip()]

        if not recipients:
            return False, 'No recipient email address provided.'

        msg = EmailMessage()
        msg['Subject'] = subject
        if config.from_name:
            msg['From'] = formataddr((config.from_name, config.from_email))
        else:
            msg['From'] = config.from_email
        msg['To'] = ', '.join(recipients)
        if config.reply_to_email:
            msg['Reply-To'] = config.reply_to_email

        msg.set_content(body or '')
        if html_body:
            msg.add_alternative(html_body, subtype='html')

        if int(config.smtp_port) == 465 or config.use_ssl:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(config.smtp_host, int(config.smtp_port), context=context, timeout=15) as server:
                if config.username:
                    server.login(config.username, config.password or '')
                server.send_message(msg)
        else:
            with smtplib.SMTP(config.smtp_host, int(config.smtp_port), timeout=15) as server:
                if config.use_tls or int(config.smtp_port) == 587:
                    server.starttls(context=ssl.create_default_context())
                if config.username:
                    server.login(config.username, config.password or '')
                server.send_message(msg)

        return True, 'Email sent successfully.'
    except Exception as exc:
        return False, str(exc)
