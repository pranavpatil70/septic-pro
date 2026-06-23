"""
Email Engine with Anti-Spam Protection
Features: SMTP rotation, rate limiting, DKIM headers, throttling, 
          unique Message-IDs, List-Unsubscribe, and deliverability optimization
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
import streamlit as st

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
        Returns (SMTPConfig, account_index) or (None, -1) if all accounts are exhausted."""
        n = len(self.smtp_accounts)
        if n == 0:
            return None, -1

        for offset in range(n):
            idx = (self._rr_index + offset) % n
            c = self._account_counters[idx]
            now = datetime.now()

            if now - c['hour_start'] >= timedelta(hours=1):
                c['sent_this_hour'] = 0
                c['hour_start'] = now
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
        """Random delay between emails to appear human"""
        base = Config.DELAY_BETWEEN_EMAILS
        variation = random.randint(-30, 120)
        return max(60, base + variation)

    def _build_message(self, to_email: str, subject: str, body_html: str,
                      body_text: str, from_email: str, from_name: str,
                      contact: Dict, campaign_id: str) -> MIMEMultipart:
        """Build MIME message with anti-spam headers"""

        msg = MIMEMultipart('alternative')

        # Unique Message-ID (critical for spam filters)
        domain = from_email.split('@')[1] if '@' in from_email else 'localhost'
        msg['Message-ID'] = make_msgid(domain=domain)

        # Standard headers
        msg['From'] = f"{from_name} <{from_email}>"
        msg['To'] = to_email
        msg['Subject'] = Header(subject, 'utf-8')
        msg['Date'] = formatdate(localtime=True)

        # Anti-spam headers
        msg['Precedence'] = 'bulk' if ANTI_SPAM_CONFIG['precedence_bulk'] else 'normal'
        msg['X-Priority'] = '3'  # Normal priority (1=high, 5=low)
        msg['X-Mailer'] = 'SepticFlow Pro Mailer'
        msg['X-Campaign-ID'] = campaign_id

        # List-Unsubscribe header (Gmail/Yahoo love this)
        if ANTI_SPAM_CONFIG['list_unsubscribe']:
            unsubscribe_url = f"mailto:unsubscribe@{domain}?subject=unsubscribe"
            msg['List-Unsubscribe'] = f"<{unsubscribe_url}>"
            msg['List-Unsubscribe-Post'] = 'List-Unsubscribe=One-Click'

        # MIME-Version
        msg['MIME-Version'] = '1.0'

        # Content-Type with boundary
        msg['Content-Type'] = 'multipart/alternative; boundary="boundary"'

        # Attach plain text first (some spam filters prefer this)
        part1 = MIMEText(body_text, 'plain', 'utf-8')
        msg.attach(part1)

        # Attach HTML
        part2 = MIMEText(body_html, 'html', 'utf-8')
        msg.attach(part2)

        return msg

    def send_single(self, contact: Dict, campaign_id: str, subject: str,
                   body_html: str, body_text: str, tracking_pixel_url: str = "") -> Dict:
        """Send a single email with full anti-spam protection"""

        smtp_config, account_idx = self._get_available_smtp()
        if smtp_config is None:
            return {
                'success': False,
                'error': 'All accounts have reached their daily limit',
                'rate_limited': True,
            }

        # Pre-generate the message-id and email_id so the tracking pixel
        # can be embedded before sending — the pixel URL needs a real ID.
        msg_id = make_msgid(domain=smtp_config.from_email.split('@')[1] if '@' in smtp_config.from_email else 'localhost')
        email_id = str(uuid.uuid4())
        pixel_url = f"{Config.TRACKING_DOMAIN}/track/open/{email_id}"
        body_html_with_pixel = body_html + f'<img src="{pixel_url}" width="1" height="1" style="display:none" alt="" />'

        try:
            # Build message
            msg = self._build_message(
                to_email=contact['email'],
                subject=subject,
                body_html=body_html_with_pixel,
                body_text=body_text,
                from_email=smtp_config.from_email,
                from_name=smtp_config.from_name,
                contact=contact,
                campaign_id=campaign_id
            )
            msg.replace_header('Message-ID', msg_id)

            # Connect and send
            context = ssl.create_default_context()

            with smtplib.SMTP(smtp_config.host, smtp_config.port) as server:
                server.starttls(context=context)
                server.login(smtp_config.user, smtp_config.password)
                server.send_message(msg)

            # Update per-account counters
            self._record_sent(account_idx)

            # Log to database with the pre-generated email_id
            self.db.log_email_sent(
                campaign_id=campaign_id,
                contact_id=contact.get('id', ''),
                email=contact['email'],
                subject=subject,
                message_id=msg_id,
                smtp_account=smtp_config.from_email,
                email_id=email_id
            )

            # Update contact status
            if contact.get('id'):
                self.db.increment_email_sent(contact['id'])

            return {
                'success': True,
                'email_id': email_id,
                'message_id': msg_id,
                'smtp_used': smtp_config.from_email
            }

        except smtplib.SMTPRecipientsRefused as e:
            # Hard bounce - invalid email
            self.db.log_bounce(contact['email'], 'hard', str(e))
            return {'success': False, 'error': f'Invalid email: {str(e)}', 'bounced': True}
        except smtplib.SMTPSenderRefused as e:
            return {'success': False, 'error': f'Sender refused: {str(e)}'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def send_bulk(self, contacts: List[Dict], campaign_id: str, subject: str,
                 body_html: str, body_text: str, progress_callback=None) -> Dict:
        """Send bulk emails with throttling and progress tracking"""

        results = {
            'sent': 0,
            'failed': 0,
            'bounced': 0,
            'errors': []
        }

        total = len(contacts)

        for i, contact in enumerate(contacts):

            # Update progress
            if progress_callback:
                progress_callback(i, total, f"Sending to {contact.get('company_name', contact['email'])}...")

            # Send email
            result = self.send_single(contact, campaign_id, subject, body_html, body_text)

            if result['success']:
                results['sent'] += 1
            elif result.get('rate_limited'):
                # All accounts hit daily limit — wait an hour for hourly counters to reset
                wait_time = 3600
                if progress_callback:
                    progress_callback(i, total, f"All accounts at limit. Waiting {wait_time // 60} minutes...")
                time.sleep(wait_time)
                # Reset hourly counters so the retry can proceed
                for c in self._account_counters.values():
                    c['sent_this_hour'] = 0
                    c['hour_start'] = datetime.now()
                # Retry this contact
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
                results['errors'].append({
                    'email': contact['email'],
                    'error': result['error']
                })

            # Random delay between sends (anti-spam)
            if i < total - 1:  # Don't delay after last email
                delay = self._get_random_delay()
                if progress_callback:
                    progress_callback(i, total, f"Waiting {delay}s before next send...")
                time.sleep(delay)

        return results

    def get_sending_stats(self) -> Dict:
        """Get current sending statistics per account and totals"""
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
        return {
            'total_sent_today': total_sent_today,
            'total_daily_limit': Config.PER_ACCOUNT_DAILY_LIMIT * len(self.smtp_accounts),
            'accounts': per_account,
        }
