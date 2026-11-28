from celery import shared_task
from django.core.mail import send_mail
from django.template.loader import render_to_string


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_password_reset_email_task(self, subject_template, body_template, context, from_email, to_email):
    subject = "".join(render_to_string(subject_template, context).splitlines())
    body = render_to_string(body_template, context)
    try:
        send_mail(subject, body, from_email, [to_email])
    except OSError as exc:
        raise self.retry(exc=exc) from exc
