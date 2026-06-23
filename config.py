"""
Configuration Manager for SepticFlow Email Automation
Handles environment variables, anti-spam settings, and SMTP rotation
"""
import os
from dotenv import load_dotenv
from dataclasses import dataclass
from typing import List, Dict

load_dotenv()

@dataclass
class SMTPConfig:
    host: str
    port: int
    user: str
    password: str
    from_email: str
    from_name: str

class Config:
    # Supabase
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
    SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")

    # Tracking
    TRACKING_DOMAIN = os.getenv("TRACKING_DOMAIN", "http://localhost:5000")

    # Anti-Spam Limits
    PER_ACCOUNT_DAILY_LIMIT = int(os.getenv("PER_ACCOUNT_DAILY_LIMIT", "100"))  # per sender account
    DAILY_EMAIL_LIMIT = int(os.getenv("DAILY_EMAIL_LIMIT", "1000"))             # total across all accounts
    HOURLY_EMAIL_LIMIT = int(os.getenv("HOURLY_EMAIL_LIMIT", "15"))             # per account per hour
    DELAY_BETWEEN_EMAILS = int(os.getenv("DELAY_BETWEEN_EMAILS", "120"))        # seconds
    FOLLOWUP_DAYS = int(os.getenv("FOLLOWUP_DAYS", "5"))
    BATCH_SIZE = int(os.getenv("BATCH_SIZE", "10"))

    # SMTP Accounts: 1 primary + up to 9 backups = 10 total senders
    @classmethod
    def get_smtp_accounts(cls) -> List[SMTPConfig]:
        accounts = []

        # Primary account
        if os.getenv("SMTP_HOST"):
            accounts.append(SMTPConfig(
                host=os.getenv("SMTP_HOST", "smtp.gmail.com"),
                port=int(os.getenv("SMTP_PORT", "587")),
                user=os.getenv("SMTP_USER", ""),
                password=os.getenv("SMTP_PASSWORD", ""),
                from_email=os.getenv("SMTP_FROM_EMAIL", ""),
                from_name=os.getenv("SMTP_FROM_NAME", "SepticFlow Pro"),
            ))

        # Backup accounts SMTP_BACKUP_1_* through SMTP_BACKUP_9_*
        for i in range(1, 10):
            host = os.getenv(f"SMTP_BACKUP_{i}_HOST")
            if host:
                accounts.append(SMTPConfig(
                    host=host,
                    port=int(os.getenv(f"SMTP_BACKUP_{i}_PORT", "587")),
                    user=os.getenv(f"SMTP_BACKUP_{i}_USER", ""),
                    password=os.getenv(f"SMTP_BACKUP_{i}_PASSWORD", ""),
                    from_email=os.getenv(f"SMTP_BACKUP_{i}_FROM", ""),
                    from_name=os.getenv("SMTP_FROM_NAME", "SepticFlow Pro"),
                ))

        return accounts

    # IMAP (Reply Tracking)
    IMAP_HOST = os.getenv("IMAP_HOST", "imap.gmail.com")
    IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))
    IMAP_USER = os.getenv("IMAP_USER", "")
    IMAP_PASSWORD = os.getenv("IMAP_PASSWORD", "")

# Anti-Spam Best Practices Configuration
ANTI_SPAM_CONFIG = {
    "max_emails_per_hour": 15,
    "max_emails_per_day": 100,
    "min_delay_seconds": 90,
    "max_delay_seconds": 300,
    "subject_variations": True,
    "content_spinning": True,
    "list_unsubscribe": True,
    "precedence_bulk": True,
    "x_mailer_custom": True,
    "dkim_spf_required": True,
}
