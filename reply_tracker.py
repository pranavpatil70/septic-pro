"""
Reply Tracker using IMAP
Monitors ALL configured Gmail inboxes for replies to campaign emails.
"""
import imaplib
import email
from email.header import decode_header
from typing import List, Dict
from datetime import datetime, timedelta
import re

from config import Config
from database import SupabaseDB


class ReplyTracker:
    def __init__(self, db: SupabaseDB):
        self.db = db
        self.imap_host = Config.IMAP_HOST
        self.imap_port = Config.IMAP_PORT
        # Primary IMAP credentials (single account, backward compat)
        self.imap_user = Config.IMAP_USER
        self.imap_password = Config.IMAP_PASSWORD

    # ── Public API ────────────────────────────────────────────────────────────

    def check_replies(self, since_hours: int = 24) -> List[Dict]:
        """Check the primary IMAP account for replies (single-account check)."""
        if not self.imap_user or not self.imap_password:
            return []
        return self._check_inbox(self.imap_user, self.imap_password, since_hours)

    def check_all_inboxes(self, since_hours: int = 24) -> List[Dict]:
        """Check ALL configured Gmail accounts for replies.
        Uses each account's SMTP App Password for IMAP access (same credential)."""
        all_replies = []
        seen_users: set = set()

        # Always include the dedicated IMAP account if configured
        if self.imap_user and self.imap_password:
            seen_users.add(self.imap_user.lower())
            replies = self._check_inbox(self.imap_user, self.imap_password, since_hours)
            all_replies.extend(replies)

        # Check every SMTP sending account too
        for acct in Config.get_smtp_accounts():
            user = (acct.user or '').lower()
            if not user or user in seen_users:
                continue
            seen_users.add(user)
            replies = self._check_inbox(acct.user, acct.password, since_hours)
            all_replies.extend(replies)

        return all_replies

    # ── Internals ─────────────────────────────────────────────────────────────

    def _check_inbox(self, user: str, password: str, since_hours: int) -> List[Dict]:
        """Check a single Gmail inbox for campaign replies."""
        replies = []
        try:
            mail = imaplib.IMAP4_SSL(self.imap_host, self.imap_port)
            mail.login(user, password)
            mail.select('inbox')

            since_date = (datetime.now() - timedelta(hours=since_hours)).strftime('%d-%b-%Y')
            _, search_data = mail.search(None, f'(SINCE "{since_date}")')
            email_ids = search_data[0].split()

            for eid in email_ids:
                try:
                    _, msg_data = mail.fetch(eid, '(RFC822)')
                    raw = msg_data[0][1]
                    msg = email.message_from_bytes(raw)

                    from_header = self._decode_header(msg.get('From', ''))
                    subject = self._decode_header(msg.get('Subject', ''))

                    if not self._is_reply(subject):
                        continue

                    in_reply_to = msg.get('In-Reply-To', '')
                    references = msg.get('References', '')
                    body = self._get_email_body(msg)

                    sent_email = self._find_sent_email(from_header, in_reply_to, references)
                    if sent_email:
                        self.db.log_reply(
                            email_id=sent_email['id'],
                            reply_subject=subject,
                            reply_body=body,
                        )
                        replies.append({
                            'from': from_header,
                            'subject': subject,
                            'body_preview': body[:200] if body else '',
                            'matched_email': sent_email['recipient_email'],
                            'inbox_checked': user,
                        })
                except Exception:
                    continue

            mail.close()
            mail.logout()

        except imaplib.IMAP4.error as e:
            # Auth failure, wrong password, etc.
            print(f"IMAP login failed for {user}: {e}")
        except Exception as e:
            print(f"IMAP error for {user}: {e}")

        return replies

    def _decode_header(self, header_value: str) -> str:
        decoded = decode_header(header_value)
        result = ""
        for part, charset in decoded:
            if isinstance(part, bytes):
                result += part.decode(charset or 'utf-8', errors='replace')
            else:
                result += str(part)
        return result

    def _is_reply(self, subject: str) -> bool:
        return bool(re.match(r'^(Re|RE|Fwd|FWD|AW|Antwort)[\s]*:', subject))

    def _get_email_body(self, msg) -> str:
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == 'text/plain':
                    try:
                        body = part.get_payload(decode=True).decode('utf-8', errors='replace')
                        break
                    except Exception:
                        pass
        else:
            try:
                body = msg.get_payload(decode=True).decode('utf-8', errors='replace')
            except Exception:
                pass
        return body

    def _find_sent_email(self, from_header: str, in_reply_to: str, references: str) -> Dict:
        """Find the original sent email by Message-ID first, then by sender address."""
        # Match by In-Reply-To Message-ID (most reliable)
        if in_reply_to:
            clean_id = in_reply_to.strip('<>').strip()
            result = self.db.client.table('emails_sent').select('*').eq('message_id', clean_id).execute()
            if result.data:
                return result.data[0]

        # Match by any Message-ID in References chain
        if references:
            for ref in references.split():
                clean_ref = ref.strip('<>').strip()
                result = self.db.client.table('emails_sent').select('*').eq('message_id', clean_ref).execute()
                if result.data:
                    return result.data[0]

        # Fallback: match by sender email address
        sender_email = self._extract_email(from_header)
        if sender_email:
            result = self.db.client.table('emails_sent').select('*').eq(
                'recipient_email', sender_email
            ).order('sent_at', desc=True).limit(1).execute()
            if result.data:
                return result.data[0]

        return None

    def _extract_email(self, header: str) -> str:
        match = re.search(r'<([^>]+)>', header)
        if match:
            return match.group(1).lower()
        if '@' in header:
            return header.strip().lower()
        return ''
