"""
Supabase Database Operations
Handles all CRUD operations for contacts, campaigns, tracking, and follow-ups
"""
from supabase import create_client, Client
from config import Config
from typing import List, Dict, Optional
import uuid
from datetime import datetime, timedelta


class SupabaseDB:
    def __init__(self):
        self.client: Client = create_client(Config.SUPABASE_URL, Config.SUPABASE_KEY)
        service_key = Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_KEY
        self.service_client: Client = create_client(Config.SUPABASE_URL, service_key)

    # ==================== CONTACTS ====================

    def create_contacts_table(self):
        sql = """
        CREATE TABLE IF NOT EXISTS contacts (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            company_name TEXT NOT NULL,
            contact_name TEXT,
            email TEXT NOT NULL UNIQUE,
            phone TEXT,
            address TEXT,
            city TEXT,
            state TEXT,
            zip TEXT,
            business_type TEXT,
            services TEXT,
            notes TEXT,
            source TEXT,
            lead_quality TEXT DEFAULT 'High',
            status TEXT DEFAULT 'Not Contacted',
            email_sent_count INTEGER DEFAULT 0,
            last_email_sent TIMESTAMP,
            created_at TIMESTAMP DEFAULT NOW(),
            updated_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS campaigns (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            name TEXT,
            subject_template TEXT,
            body_template TEXT,
            from_email TEXT,
            status TEXT DEFAULT 'running',
            total_recipients INTEGER DEFAULT 0,
            sent_count INTEGER DEFAULT 0,
            open_count INTEGER DEFAULT 0,
            reply_count INTEGER DEFAULT 0,
            bounce_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT NOW(),
            updated_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS emails_sent (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            campaign_id UUID REFERENCES campaigns(id),
            contact_id UUID REFERENCES contacts(id),
            recipient_email TEXT,
            subject TEXT,
            message_id TEXT,
            smtp_account TEXT,
            status TEXT DEFAULT 'sent',
            sent_at TIMESTAMP DEFAULT NOW(),
            opened_at TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS email_opens (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            email_id UUID REFERENCES emails_sent(id),
            ip_address TEXT,
            user_agent TEXT,
            opened_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS replies (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            email_id UUID REFERENCES emails_sent(id),
            reply_subject TEXT,
            reply_body TEXT,
            replied_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS follow_ups (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            original_email_id UUID REFERENCES emails_sent(id),
            contact_id UUID REFERENCES contacts(id),
            subject TEXT,
            body TEXT,
            scheduled_for TIMESTAMP,
            status TEXT DEFAULT 'scheduled',
            sent_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS bounces (
            id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
            email TEXT,
            bounce_type TEXT,
            reason TEXT,
            bounced_at TIMESTAMP DEFAULT NOW()
        );
        """
        return sql

    def insert_contacts(self, contacts: List[Dict]) -> Dict:
        for contact in contacts:
            contact['id'] = str(uuid.uuid4())
            contact['status'] = 'Not Contacted'
            contact['email_sent_count'] = 0
        result = self.service_client.table('contacts').upsert(
            contacts, on_conflict='email'
        ).execute()
        return result

    def get_contacts(self, status: Optional[str] = None, limit: int = 1000) -> List[Dict]:
        query = self.client.table('contacts').select('*')
        if status:
            query = query.eq('status', status)
        result = query.limit(limit).execute()
        return result.data if result.data else []

    def get_contact_by_email(self, email: str) -> Optional[Dict]:
        result = self.client.table('contacts').select('*').eq('email', email).execute()
        return result.data[0] if result.data else None

    def update_contact_status(self, contact_id: str, status: str):
        self.service_client.table('contacts').update({
            'status': status,
            'updated_at': datetime.now().isoformat()
        }).eq('id', contact_id).execute()

    def increment_email_sent(self, contact_id: str):
        result = self.service_client.table('contacts').select('email_sent_count').eq('id', contact_id).execute()
        current = result.data[0].get('email_sent_count', 0) if result.data else 0
        self.service_client.table('contacts').update({
            'email_sent_count': (current or 0) + 1,
            'last_email_sent': datetime.now().isoformat(),
            'status': 'Emailed',
            'updated_at': datetime.now().isoformat()
        }).eq('id', contact_id).execute()

    # ==================== CAMPAIGNS ====================

    def create_campaign(self, name: str, subject: str, template: str,
                        from_email: str, total_recipients: int) -> str:
        campaign_id = str(uuid.uuid4())
        self.service_client.table('campaigns').insert({
            'id': campaign_id,
            'name': name,
            'subject_template': subject,
            'body_template': template,
            'from_email': from_email,
            'status': 'running',
            'total_recipients': total_recipients,
            'sent_count': 0,
            'open_count': 0,
            'reply_count': 0,
            'bounce_count': 0,
            'created_at': datetime.now().isoformat()
        }).execute()
        return campaign_id

    def increment_campaign_counter(self, campaign_id: str, field: str, by: int = 1):
        """Safely increment a campaign counter field."""
        try:
            result = self.service_client.table('campaigns').select(field).eq('id', campaign_id).execute()
            if result.data:
                current = result.data[0].get(field, 0) or 0
                self.service_client.table('campaigns').update({
                    field: current + by,
                    'updated_at': datetime.now().isoformat()
                }).eq('id', campaign_id).execute()
        except Exception:
            pass

    def update_campaign_status(self, campaign_id: str, status: str):
        self.service_client.table('campaigns').update({
            'status': status,
            'updated_at': datetime.now().isoformat()
        }).eq('id', campaign_id).execute()

    # ==================== EMAILS SENT ====================

    def log_email_sent(self, campaign_id: str, contact_id: str,
                       email: str, subject: str, message_id: str,
                       smtp_account: str, email_id: str = None) -> str:
        email_id = email_id or str(uuid.uuid4())
        self.service_client.table('emails_sent').insert({
            'id': email_id,
            'campaign_id': campaign_id,
            'contact_id': contact_id,
            'recipient_email': email,
            'subject': subject,
            'message_id': message_id,
            'smtp_account': smtp_account,
            'status': 'sent',
            'sent_at': datetime.now().isoformat()
        }).execute()
        return email_id

    def get_emails_to_followup(self, days: int = 5) -> List[Dict]:
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        result = self.client.table('emails_sent').select('*, contacts(*)').eq('status', 'sent').lt('sent_at', cutoff).execute()
        return result.data if result.data else []

    # ==================== OPENS ====================

    def log_open(self, email_id: str, ip_address: str = None, user_agent: str = None):
        # Ignore bot/pre-fetch opens (empty user-agent or known crawlers)
        bot_signals = ['bot', 'crawler', 'preview', 'prefetch', 'google', 'yahoo', 'microsoft']
        if user_agent and any(b in user_agent.lower() for b in bot_signals):
            return

        self.service_client.table('email_opens').insert({
            'email_id': email_id,
            'ip_address': ip_address,
            'user_agent': user_agent,
            'opened_at': datetime.now().isoformat()
        }).execute()

        self.service_client.table('emails_sent').update({
            'status': 'opened',
            'opened_at': datetime.now().isoformat()
        }).eq('id', email_id).execute()

        # Update contact status and campaign open count
        try:
            email_rec = self.client.table('emails_sent').select('contact_id, campaign_id').eq('id', email_id).execute()
            if email_rec.data:
                row = email_rec.data[0]
                if row.get('contact_id'):
                    self.update_contact_status(row['contact_id'], 'Opened')
                if row.get('campaign_id'):
                    self.increment_campaign_counter(row['campaign_id'], 'open_count')
        except Exception:
            pass

    # ==================== REPLIES ====================

    def log_reply(self, email_id: str, reply_subject: str, reply_body: str):
        # Avoid duplicate reply entries
        existing = self.client.table('replies').select('id').eq('email_id', email_id).execute()
        if existing.data:
            return

        self.service_client.table('replies').insert({
            'email_id': email_id,
            'reply_subject': reply_subject,
            'reply_body': reply_body,
            'replied_at': datetime.now().isoformat()
        }).execute()

        email_rec = self.client.table('emails_sent').select('contact_id, campaign_id').eq('id', email_id).execute()
        if email_rec.data:
            row = email_rec.data[0]
            if row.get('contact_id'):
                self.update_contact_status(row['contact_id'], 'Replied')
            self.service_client.table('emails_sent').update({
                'status': 'replied'
            }).eq('id', email_id).execute()
            if row.get('campaign_id'):
                self.increment_campaign_counter(row['campaign_id'], 'reply_count')

    # ==================== FOLLOW-UPS ====================

    def schedule_followup(self, original_email_id: str, contact_id: str,
                          scheduled_for: datetime, subject: str, body: str):
        self.service_client.table('follow_ups').insert({
            'original_email_id': original_email_id,
            'contact_id': contact_id,
            'subject': subject,
            'body': body,
            'scheduled_for': scheduled_for.isoformat(),
            'status': 'scheduled',
            'created_at': datetime.now().isoformat()
        }).execute()

    def get_pending_followups(self) -> List[Dict]:
        now = datetime.now().isoformat()
        result = self.client.table('follow_ups').select('*, contacts(*)').eq('status', 'scheduled').lt('scheduled_for', now).execute()
        return result.data if result.data else []

    def mark_followup_sent(self, followup_id: str):
        self.service_client.table('follow_ups').update({
            'status': 'sent',
            'sent_at': datetime.now().isoformat()
        }).eq('id', followup_id).execute()

    # ==================== BOUNCES ====================

    def log_bounce(self, email: str, bounce_type: str, reason: str, campaign_id: str = None):
        self.service_client.table('bounces').insert({
            'email': email,
            'bounce_type': bounce_type,
            'reason': reason,
            'bounced_at': datetime.now().isoformat()
        }).execute()

        contact = self.get_contact_by_email(email)
        if contact:
            self.update_contact_status(contact['id'], 'Bounced')

        if campaign_id:
            self.increment_campaign_counter(campaign_id, 'bounce_count')

    # ==================== DASHBOARD STATS ====================

    def get_dashboard_stats(self) -> Dict:
        contacts = self.client.table('contacts').select('*', count='exact').execute()
        emails = self.client.table('emails_sent').select('*', count='exact').execute()
        opens = self.client.table('email_opens').select('*', count='exact').execute()
        replies = self.client.table('replies').select('*', count='exact').execute()
        bounces = self.client.table('bounces').select('*', count='exact').execute()
        campaigns = self.client.table('campaigns').select('*', count='exact').execute()

        total_contacts = contacts.count if hasattr(contacts, 'count') and contacts.count else len(contacts.data or [])
        total_emails = emails.count if hasattr(emails, 'count') and emails.count else len(emails.data or [])
        total_opens = opens.count if hasattr(opens, 'count') and opens.count else len(opens.data or [])
        total_replies = replies.count if hasattr(replies, 'count') and replies.count else len(replies.data or [])
        total_bounces = bounces.count if hasattr(bounces, 'count') and bounces.count else len(bounces.data or [])
        total_campaigns = campaigns.count if hasattr(campaigns, 'count') and campaigns.count else len(campaigns.data or [])

        open_rate = round((total_opens / total_emails * 100), 2) if total_emails > 0 else 0
        reply_rate = round((total_replies / total_emails * 100), 2) if total_emails > 0 else 0
        bounce_rate = round((total_bounces / total_emails * 100), 2) if total_emails > 0 else 0

        return {
            'total_contacts': total_contacts,
            'total_emails_sent': total_emails,
            'total_opens': total_opens,
            'total_replies': total_replies,
            'total_bounces': total_bounces,
            'total_campaigns': total_campaigns,
            'open_rate': open_rate,
            'reply_rate': reply_rate,
            'bounce_rate': bounce_rate,
        }
