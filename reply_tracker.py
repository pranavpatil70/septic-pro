"""
Reply Tracker using IMAP
Monitors inbox for replies to campaign emails and updates database
"""
import imaplib
import email
from email.header import decode_header
from typing import List, Dict
from datetime import datetime, timedelta
import re
import streamlit as st

from config import Config
from database import SupabaseDB

class ReplyTracker:
    def __init__(self, db: SupabaseDB):
        self.db = db
        self.imap_host = Config.IMAP_HOST
        self.imap_port = Config.IMAP_PORT
        self.imap_user = Config.IMAP_USER
        self.imap_password = Config.IMAP_PASSWORD

    def check_replies(self, since_hours: int = 24) -> List[Dict]:
        """Check inbox for replies to campaign emails"""
        replies = []

        try:
            # Connect to IMAP
            mail = imaplib.IMAP4_SSL(self.imap_host, self.imap_port)
            mail.login(self.imap_user, self.imap_password)
            mail.select('inbox')

            # Search for recent emails
            since_date = (datetime.now() - timedelta(hours=since_hours)).strftime('%d-%b-%Y')
            _, search_data = mail.search(None, f'(SINCE "{since_date}")')

            email_ids = search_data[0].split()

            for email_id in email_ids:
                _, msg_data = mail.fetch(email_id, '(RFC822)')
                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                # Extract info
                from_email = self._decode_header(msg.get('From', ''))
                subject = self._decode_header(msg.get('Subject', ''))

                # Check if this is a reply (has Re: or Fwd:)
                if not self._is_reply(subject):
                    continue

                # Try to find the original campaign email by Message-ID
                in_reply_to = msg.get('In-Reply-To', '')
                references = msg.get('References', '')

                # Extract email body
                body = self._get_email_body(msg)

                # Try to match with sent emails
                sent_email = self._find_sent_email(from_email, in_reply_to, references)

                if sent_email:
                    # Log the reply
                    self.db.log_reply(
                        email_id=sent_email['id'],
                        reply_subject=subject,
                        reply_body=body
                    )

                    replies.append({
                        'from': from_email,
                        'subject': subject,
                        'body_preview': body[:200] if body else '',
                        'matched_email': sent_email['recipient_email']
                    })

            mail.close()
            mail.logout()

        except Exception as e:
            print(f"IMAP Error: {e}")

        return replies

    def _decode_header(self, header_value: str) -> str:
        """Decode email header"""
        decoded = decode_header(header_value)
        result = ""
        for part, charset in decoded:
            if isinstance(part, bytes):
                result += part.decode(charset or 'utf-8', errors='replace')
            else:
                result += part
        return result

    def _is_reply(self, subject: str) -> bool:
        """Check if email is a reply"""
        reply_patterns = [r'^Re:', r'^RE:', r'^Fwd:', r'^FWD:']
        return any(re.match(p, subject, re.IGNORECASE) for p in reply_patterns)

    def _get_email_body(self, msg) -> str:
        """Extract plain text body from email"""
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                if content_type == 'text/plain':
                    try:
                        body = part.get_payload(decode=True).decode('utf-8', errors='replace')
                        break
                    except:
                        pass
        else:
            try:
                body = msg.get_payload(decode=True).decode('utf-8', errors='replace')
            except:
                pass
        return body

    def _find_sent_email(self, from_email: str, in_reply_to: str, references: str) -> Dict:
        """Find the original sent email that this is replying to"""
        # Try matching by Message-ID
        if in_reply_to:
            result = self.db.client.table('emails_sent').select('*').eq('message_id', in_reply_to.strip('<>').strip()).execute()
            if result.data:
                return result.data[0]

        # Try matching by sender email
        result = self.db.client.table('emails_sent').select('*').eq('recipient_email', self._extract_email(from_email)).execute()
        if result.data:
            return result.data[0]

        return None

    def _extract_email(self, header: str) -> str:
        """Extract email address from 'Name <email@domain.com>' format"""
        match = re.search(r'<([^>]+)>', header)
        if match:
            return match.group(1).lower()
        # If no angle brackets, assume it's just the email
        if '@' in header:
            return header.strip().lower()
        return ''
