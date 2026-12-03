import unittest
from unittest.mock import patch

from learning import account_mail


class SesMailTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            'CLIPCADEMY_EMAIL_MODE': 'ses',
            'CLIPCADEMY_PUBLIC_URL': 'https://app.example.edu',
            'CLIPCADEMY_SES_REGION': 'us-east-1',
            'CLIPCADEMY_SES_FROM': 'accounts@example.edu',
            'CLIPCADEMY_SES_SMTP_USER': 'smtp-user',
            'CLIPCADEMY_SES_SMTP_PASSWORD': 'smtp-password',
        }

    @patch('learning.account_mail.smtplib.SMTP')
    def test_uses_starttls_and_sends_verification_link(self, smtp):
        delivery = account_mail.from_environment(self.env)
        delivery('student@virginia.edu', 'verify', 'test-token', '2030-01-01T00:00:00Z')
        smtp.assert_called_once_with('email-smtp.us-east-1.amazonaws.com', 587, timeout=10)
        client = smtp.return_value.__enter__.return_value
        self.assertEqual([call[0] for call in client.method_calls], ['starttls', 'login', 'send_message'])
        message = client.send_message.call_args.args[0]
        self.assertEqual(message['From'], 'accounts@example.edu')
        self.assertIn('https://app.example.edu/app.html#/verify?token=test-token', message.get_content())

    def test_ses_requires_complete_configuration_and_secure_app_url(self):
        with self.assertRaises(ValueError):
            account_mail.from_environment({**self.env, 'CLIPCADEMY_SES_SMTP_PASSWORD': ''})
        with self.assertRaises(ValueError):
            account_mail.from_environment({**self.env, 'CLIPCADEMY_PUBLIC_URL': 'http://app.example.edu'})
        self.assertIsNone(account_mail.from_environment({}))


class MailjetMailTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            'CLIPCADEMY_EMAIL_MODE': 'mailjet',
            'CLIPCADEMY_PUBLIC_URL': 'https://app.example.edu',
            'CLIPCADEMY_MAILJET_FROM': 'accounts@example.edu',
            'CLIPCADEMY_MAILJET_API_KEY': 'api-key',
            'CLIPCADEMY_MAILJET_SECRET_KEY': 'secret-key',
        }

    @patch('learning.account_mail.smtplib.SMTP')
    def test_sends_all_account_email_types_over_starttls(self, smtp):
        delivery = account_mail.from_environment(self.env)
        client = smtp.return_value.__enter__.return_value
        for purpose, token, expected in (
            ('verify', 'a+b', 'https://app.example.edu/app.html#/verify?token=a%2Bb'),
            ('reset', 'a+b', 'https://app.example.edu/app.html#/reset?token=a%2Bb'),
            ('signin', '123456', 'Your sign-in code is 123456.'),
        ):
            with self.subTest(purpose=purpose):
                smtp.reset_mock()
                delivery('student@example.edu', purpose, token, '2030-01-01T00:00:00Z')
                smtp.assert_called_once_with('in-v3.mailjet.com', 587, timeout=10)
                self.assertEqual(
                    [call[0] for call in client.method_calls], ['starttls', 'login', 'send_message']
                )
                client.login.assert_called_once_with('api-key', 'secret-key')
                message = client.send_message.call_args.args[0]
                self.assertEqual(message['From'], 'accounts@example.edu')
                self.assertEqual(message['To'], 'student@example.edu')
                self.assertEqual(message['X-Mailjet-TrackClick'], '0')
                self.assertEqual(message['X-Mailjet-TrackOpen'], '0')
                self.assertIn(expected, message.get_content())

    def test_rejects_incomplete_or_invalid_configuration(self):
        for key, value in (
            ('CLIPCADEMY_MAILJET_API_KEY', ''),
            ('CLIPCADEMY_MAILJET_SECRET_KEY', ''),
            ('CLIPCADEMY_MAILJET_FROM', 'invalid'),
            ('CLIPCADEMY_PUBLIC_URL', 'http://app.example.edu'),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                account_mail.from_environment({**self.env, key: value})
