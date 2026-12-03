"""Transactional email delivery through Mailjet or Amazon SES SMTP."""

import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote, urlsplit


def from_environment(env=None):
    env = os.environ if env is None else env
    mode = env.get('CLIPCADEMY_EMAIL_MODE', 'local')
    if mode == 'local':
        return None
    if mode not in ('mailjet', 'ses'):
        raise ValueError('CLIPCADEMY_EMAIL_MODE must be local, mailjet, or ses')

    def required(key):
        if not env.get(key):
            raise ValueError(f'{key} is required when CLIPCADEMY_EMAIL_MODE is {mode}')
        return env[key]

    if mode == 'mailjet':
        endpoint = 'in-v3.mailjet.com'
        sender_key = 'CLIPCADEMY_MAILJET_FROM'
        username = required('CLIPCADEMY_MAILJET_API_KEY')
        password = required('CLIPCADEMY_MAILJET_SECRET_KEY')
    else:
        region = required('CLIPCADEMY_SES_REGION')
        if not re.fullmatch(r'[a-z]{2}(-[a-z]+)+-\d+', region):
            raise ValueError('CLIPCADEMY_SES_REGION must be an AWS region')
        suffix = 'amazonaws.com.cn' if region.startswith('cn-') else 'amazonaws.com'
        endpoint = f'email-smtp.{region}.{suffix}'
        sender_key = 'CLIPCADEMY_SES_FROM'
        username = required('CLIPCADEMY_SES_SMTP_USER')
        password = required('CLIPCADEMY_SES_SMTP_PASSWORD')

    sender = required(sender_key)
    origin = urlsplit(required('CLIPCADEMY_PUBLIC_URL'))
    if origin.scheme != 'https' or not origin.hostname or origin.username or origin.query or origin.fragment \
            or origin.path not in ('', '/'):
        raise ValueError('CLIPCADEMY_PUBLIC_URL must be an HTTPS origin')
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', sender):
        raise ValueError(f'{sender_key} must be a sender email address')

    def deliver(email, purpose, token, expires_at):
        if purpose == 'signin':
            subject, body = 'Your ClipCademy sign-in code', f'Your sign-in code is {token}.'
        else:
            # The React app's routes (web/src/app/App.jsx): /app.html#/verify and /app.html#/reset.
            path = {'verify': 'verify', 'reset': 'reset'}[purpose]
            subject = {'verify': 'Verify your ClipCademy email', 'reset': 'Reset your ClipCademy password'}[purpose]
            link = f'https://{origin.netloc}/app.html#/{path}?token={quote(token, safe="")}'
            body = f'Open this link to continue:\n{link}'
        message = EmailMessage()
        message['From'], message['To'], message['Subject'] = sender, email, subject
        if mode == 'mailjet':
            message['X-Mailjet-TrackClick'] = '0'
            message['X-Mailjet-TrackOpen'] = '0'
        message.set_content(f'{body}\n\nExpires at {expires_at}. If you did not request this, ignore this email.\n')
        with smtplib.SMTP(endpoint, 587, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(username, password)
            smtp.send_message(message)

    return deliver
