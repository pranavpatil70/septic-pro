"""
Email Engine with Anti-Spam Protection
Features: SMTP rotation, rate limiting, DKIM headers, throttling,
          unique Message-IDs, List-Unsubscribe, tracking pixel, unsubscribe footer
"""
import smtplib
import ssl
import time
import random
import uuid
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
from email.utils import formatdate, make_msgid
from typing import List, Dict, Optional
from datetime import datetime, timedelta

from config import Config, ANTI_SPAM_CONFIG
from database import SupabaseDB


class EmailEngine:
    def __init__(self, db: SupabaseDB):
        self.db = db
        self.smtp_accounts = Config.get_smtp_accounts()
        self._rr_index = 0
        self._account_counters = {
            i: {
                'sent_today': 0,
                'sent_this_hour': 0,
                'hour_start': datetime.now(),
                'day_start': datetime.now(),
            }
            for i in range(len(self.smtp_accounts))
        }

    def _get_available_smtp(self):
        """Round-robin through accounts, skipping those at their daily/hourly limit.
        Returns (SMTPConfig, account_index) or (None, -1) if all accounts exhausted."""
        n = len(self.smtp_accounts)
        if n == 0:
            return None, -1

        for offset in range(n):
            idx = (self._rr_index + offset) % n
            c = self._account_counters[idx]
            now = datetime.now()

            # Reset hourly counter
            if now - c['hour_start'] >= timedelta(hours=1):
                c['sent_this_hour'] = 0
                c['hour_start'] = now
            # Reset daily counter
            if now - c['day_start'] >= timedelta(days=1):
                c['sent_today'] = 0
                c['day_start'] = now

            if (c['sent_today'] < Config.PER_ACCOUNT_DAILY_LIMIT and
                    c['sent_this_hour'] < Config.HOURLY_EMAIL_LIMIT):
                self._rr_index = (idx + 1) % n
                return self.smtp_accounts[idx], idx

        return None, -1

    def _record_sent(self, idx: int):
        self._account_counters[idx]['sent_today'] += 1
        self._account_counters[idx]['sent_this_hour'] += 1

    def _get_random_delay(self) -> float:
        base = Config.DELAY_BETWEEN_EMAILS
        variation = random.randint(-30, 120)
        return max(60, base + variation)

    def _build_message(self, to_email: str, subject: str, body_html: str,
                       body_text: str, from_email: str, from_name: str,
                       campaign_id: str) -> MIMEMultipart:
        """Build MIME message with full anti-spam header set."""
        msg = MIMEMultipart('alternative')

        domain = from_email.split('@')[1] if '@' in from_email else 'localhost'
        msg['Message-ID'] = make_msgid(domain=domain)
        msg['From'] = f"{from_name} <{from_email}>"
        msg['To'] = to_email
        msg['Subject'] = Header(subject, 'utf-8')
        msg['Date'] = formatdate(localtime=True)
        msg['MIME-Version'] = '1.0'

        # Anti-spam headers
        msg['Precedence'] = 'bulk'
        msg['X-Priority'] = '3'
        msg['X-Mailer'] = 'SepticFlow Pro Mailer'
        msg['X-Campaign-ID'] = campaign_id

        # List-Unsubscribe (one-click, required by Gmail/Yahoo for bulk senders)
        unsubscribe_mailto = f"mailto:unsubscribe@{domain}?subject=unsubscribe"
        msg['List-Unsubscribe'] = f"<{unsubscribe_mailto}>"
        msg['List-Unsubscribe-Post'] = 'List-Unsubscribe=One-Click'

        # Plain text first (spam filters prefer this order)
        msg.attach(MIMEText(body_text, 'plain', 'utf-8'))
        msg.attach(MIMEText(body_html, 'html', 'utf-8'))

        return msg

    def _inject_tracking(self, body_html: str, email_id: str) -> str:
        """Inject tracking pixel and unsubscribe footer into HTML body."""
        tracking_domain = Config.TRACKING_DOMAIN

        # Tracking pixel
        pixel_url = f"{tracking_domain}/track/open/{email_id}"
        pixel = f'<img src="{pixel_url}" width="1" height="1" style="display:none;border:0" alt="" />'

        # Unsubscribe footer
        unsub_url = f"{tracking_domain}/unsubscribe/{email_id}"
        footer = f"""
<div style="margin-top:40px;padding-top:20px;border-top:1px solid #e2e8f0;
     font-size:11px;color:#a0aec0;text-align:center;font-family:Arial,sans-serif;">
  <p style="margin:0">You're receiving this because we thought SepticFlow Pro might help your business.<br>
  <a href="{unsub_url}" style="color:#a0aec0;text-decoration:underline;">Unsubscribe</a> from future emails.</p>
</div>
"""

        # Inject before </body> if present, otherwise append
        if '</body>' in body_html.lower():
            idx = body_html.lower().rfind('</body>')
            return body_html[:idx] + pixel + footer + body_html[idx:]
        return body_html + pixel + footer

    def send_single(self, contact: Dict, campaign_id: str, subject: str,
                    body_html: str, body_text: str, tracking_pixel_url: str = "") -> Dict:
        """Send a single email with full anti-spam protection and tracking."""

        smtp_config, account_idx = self._get_available_smtp()
        if smtp_config is None:
            return {
                'success': False,
                'error': 'All accounts have reached their daily/hourly limit',
                'rate_limited': True,
            }

        email_id = str(uuid.uuid4())
        domain = smtp_config.from_email.split('@')[1] if '@' in smtp_config.from_email else 'localhost'
        msg_id = make_msgid(domain=domain)

        # Inject tracking pixel + unsubscribe footer
        body_html_tracked = self._inject_tracking(body_html, email_id)

        try:
            msg = self._build_message(
                to_email=contact['email'],
                subject=subject,
                body_html=body_html_tracked,
                body_text=body_text,
                from_email=smtp_config.from_email,
                from_name=smtp_config.from_name,
                campaign_id=campaign_id,
            )
            msg.replace_header('Message-ID', msg_id)

            context = ssl.create_default_context()
            with smtplib.SMTP(smtp_config.host, smtp_config.port) as server:
                server.starttls(context=context)
                server.login(smtp_config.user, smtp_config.password)
                server.send_message(msg)

            self._record_sent(account_idx)

            self.db.log_email_sent(
                campaign_id=campaign_id,
                contact_id=contact.get('id', ''),
                email=contact['email'],
                subject=subject,
                message_id=msg_id,
                smtp_account=smtp_config.from_email,
                email_id=email_id,
            )

            if contact.get('id'):
                self.db.increment_email_sent(contact['id'])

            # Update campaign sent count
            self.db.increment_campaign_counter(campaign_id, 'sent_count')

            return {
                'success': True,
                'email_id': email_id,
                'message_id': msg_id,
                'smtp_used': smtp_config.from_email,
            }

        except smtplib.SMTPRecipientsRefused as e:
            self.db.log_bounce(contact['email'], 'hard', str(e), campaign_id=campaign_id)
            return {'success': False, 'error': f'Hard bounce: {str(e)}', 'bounced': True}
        except smtplib.SMTPSenderRefused as e:
            return {'success': False, 'error': f'Sender refused: {str(e)}'}
        except smtplib.SMTPAuthenticationError:
            return {'success': False, 'error': f'Auth failed for {smtp_config.from_email} — check App Password'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def send_bulk(self, contacts: List[Dict], campaign_id: str, subject: str,
                  body_html: str, body_text: str, progress_callback=None) -> Dict:
        """Send bulk emails with throttling and progress tracking."""
        results = {'sent': 0, 'failed': 0, 'bounced': 0, 'errors': []}
        total = len(contacts)

        for i, contact in enumerate(contacts):
            if progress_callback:
                progress_callback(i, total, f"Sending to {contact.get('company_name', contact['email'])}...")

            result = self.send_single(contact, campaign_id, subject, body_html, body_text)

            if result['success']:
                results['sent'] += 1
            elif result.get('rate_limited'):
                if progress_callback:
                    progress_callback(i, total, "All accounts at limit. Waiting 60 minutes...")
                time.sleep(3600)
                for c in self._account_counters.values():
                    c['sent_this_hour'] = 0
                    c['hour_start'] = datetime.now()
                result = self.send_single(contact, campaign_id, subject, body_html, body_text)
                if result['success']:
                    results['sent'] += 1
                else:
                    results['failed'] += 1
                    results['errors'].append({'email': contact['email'], 'error': result['error']})
            else:
                results['failed'] += 1
                if result.get('bounced'):
                    results['bounced'] += 1
                results['errors'].append({'email': contact['email'], 'error': result['error']})

            if i < total - 1:
                delay = self._get_random_delay()
                if progress_callback:
                    progress_callback(i, total, f"Waiting {delay}s before next send...")
                time.sleep(delay)

        return results

    def get_sending_stats(self) -> Dict:
        """Get sending statistics — per account and combined totals."""
        # Refresh counters for any accounts added after init
        if len(self.smtp_accounts) != len(self._account_counters):
            for i in range(len(self._account_counters), len(self.smtp_accounts)):
                self._account_counters[i] = {
                    'sent_today': 0, 'sent_this_hour': 0,
                    'hour_start': datetime.now(), 'day_start': datetime.now(),
                }

        per_account = [
            {
                'email': self.smtp_accounts[i].from_email,
                'sent_today': self._account_counters[i]['sent_today'],
                'sent_this_hour': self._account_counters[i]['sent_this_hour'],
                'daily_limit': Config.PER_ACCOUNT_DAILY_LIMIT,
                'hourly_limit': Config.HOURLY_EMAIL_LIMIT,
            }
            for i in range(len(self.smtp_accounts))
        ]

        total_sent_today = sum(a['sent_today'] for a in per_account)
        total_sent_hour = sum(a['sent_this_hour'] for a in per_account)
        total_daily = Config.PER_ACCOUNT_DAILY_LIMIT * max(len(self.smtp_accounts), 1)
        total_hourly = Config.HOURLY_EMAIL_LIMIT * max(len(self.smtp_accounts), 1)

        return {
            # Top-level totals (used by dashboard)
            'sent_today': total_sent_today,
            'daily_limit': total_daily,
            'sent_this_hour': total_sent_hour,
            'hourly_limit': total_hourly,
            'remaining_today': max(0, total_daily - total_sent_today),
            'remaining_hour': max(0, total_hourly - total_sent_hour),
            # Per-account breakdown
            'accounts': per_account,
        }
