"""
Supabase Database Operations
Handles all CRUD operations for contacts, campaigns, tracking, and follow-ups
"""
from supabase import create_client, Client
from config import Config
from typing import List, Dict, Optional
import uuid
from datetime import datetime, timedelta
import json

class SupabaseDB:
    def __init__(self):
        self.client: Client = create_client(Config.SUPABASE_URL, Config.SUPABASE_KEY)
        service_key = Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_KEY
        self.service_client: Client = create_client(Config.SUPABASE_URL, service_key)

    # ==================== CONTACTS ====================
    def create_contacts_table(self):
        """Create contacts table if not exists (run once in Supabase SQL editor)"""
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
        """
        # Note: Run this in Supabase SQL Editor manually
        return sql

    def insert_contacts(self, contacts: List[Dict]) -> Dict:
        """Bulk insert contacts from Excel"""
        # Add tracking fields
        for contact in contacts:
            contact['id'] = str(uuid.uuid4())
            contact['status'] = 'Not Contacted'
            contact['email_sent_count'] = 0

        result = self.service_client.table('contacts').upsert(
            contacts, 
            on_conflict='email'
        ).execute()
        return result

    def get_contacts(self, status: Optional[str] = None, limit: int = 1000) -> List[Dict]:
        """Get contacts with optional filtering"""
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
        self.service_client.table('contacts').update({
            'email_sent_count': self.service_client.rpc('increment', {'x': 1}),
            'last_email_sent': datetime.now().isoformat(),
            'status': 'Emailed'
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

    def get_campaign_stats(self, campaign_id: str) -> Dict:
        result = self.client.table('campaigns').select('*').eq('id', campaign_id).execute()
        return result.data[0] if result.data else {}

    def update_campaign_stats(self, campaign_id: str, field: str, value: int):
        self.service_client.table('campaigns').update({
            field: value,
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
        """Get emails that need follow-up (no reply after X days)"""
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        result = self.client.table('emails_sent').select('*, contacts(*)').eq('status', 'sent').lt('sent_at', cutoff).execute()
        return result.data if result.data else []

    # ==================== OPENS ====================
    def log_open(self, email_id: str, ip_address: str = None, user_agent: str = None):
        self.service_client.table('email_opens').insert({
            'email_id': email_id,
            'ip_address': ip_address,
            'user_agent': user_agent,
            'opened_at': datetime.now().isoformat()
        }).execute()

        # Update email status
        self.service_client.table('emails_sent').update({
            'status': 'opened',
            'opened_at': datetime.now().isoformat()
        }).eq('id', email_id).execute()

    # ==================== REPLIES ====================
    def log_reply(self, email_id: str, reply_subject: str, reply_body: str):
        self.service_client.table('replies').insert({
            'email_id': email_id,
            'reply_subject': reply_subject,
            'reply_body': reply_body,
            'replied_at': datetime.now().isoformat()
        }).execute()

        # Update email and contact status
        email = self.client.table('emails_sent').select('*').eq('id', email_id).execute()
        if email.data:
            contact_id = email.data[0]['contact_id']
            self.update_contact_status(contact_id, 'Replied')
            self.service_client.table('emails_sent').update({
                'status': 'replied'
            }).eq('id', email_id).execute()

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
    def log_bounce(self, email: str, bounce_type: str, reason: str):
        self.service_client.table('bounces').insert({
            'email': email,
            'bounce_type': bounce_type,
            'reason': reason,
            'bounced_at': datetime.now().isoformat()
        }).execute()

        # Update contact
        contact = self.get_contact_by_email(email)
        if contact:
            self.update_contact_status(contact['id'], 'Bounced')

    # ==================== DASHBOARD STATS ====================
    def get_dashboard_stats(self) -> Dict:
        contacts = self.client.table('contacts').select('*', count='exact').execute()
        emails = self.client.table('emails_sent').select('*', count='exact').execute()
        opens = self.client.table('email_opens').select('*', count='exact').execute()
        replies = self.client.table('replies').select('*', count='exact').execute()
        bounces = self.client.table('bounces').select('*', count='exact').execute()
        campaigns = self.client.table('campaigns').select('*', count='exact').execute()

        total_contacts = contacts.count if hasattr(contacts, 'count') else len(contacts.data)
        total_emails = emails.count if hasattr(emails, 'count') else len(emails.data)
        total_opens = opens.count if hasattr(opens, 'count') else len(opens.data)
        total_replies = replies.count if hasattr(replies, 'count') else len(replies.data)
        total_bounces = bounces.count if hasattr(bounces, 'count') else len(bounces.data)
        total_campaigns = campaigns.count if hasattr(campaigns, 'count') else len(campaigns.data)

        open_rate = (total_opens / total_emails * 100) if total_emails > 0 else 0
        reply_rate = (total_replies / total_emails * 100) if total_emails > 0 else 0
        bounce_rate = (total_bounces / total_emails * 100) if total_emails > 0 else 0

        return {
            'total_contacts': total_contacts,
            'total_emails_sent': total_emails,
            'total_opens': total_opens,
            'total_replies': total_replies,
            'total_bounces': total_bounces,
            'total_campaigns': total_campaigns,
            'open_rate': round(open_rate, 2),
            'reply_rate': round(reply_rate, 2),
            'bounce_rate': round(bounce_rate, 2)
        }
