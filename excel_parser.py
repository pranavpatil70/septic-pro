"""
Excel Upload Parser
Handles reading the lead sheet and converting to Supabase format
"""
import pandas as pd
from typing import List, Dict
import streamlit as st

class ExcelParser:
    @staticmethod
    def parse_excel(file) -> List[Dict]:
        """Parse uploaded Excel file into contact records"""
        try:
            df = pd.read_excel(file, sheet_name='All Leads')
        except:
            # Try first sheet if 'All Leads' doesn't exist
            df = pd.read_excel(file)

        # Clean column names
        df.columns = [c.strip().replace(' ', '_').lower() for c in df.columns]

        # Map columns
        column_mapping = {
            'company_name': 'company_name',
            'contact_name': 'contact_name',
            'email': 'email',
            'phone': 'phone',
            'address': 'address',
            'city': 'city',
            'state': 'state',
            'zip': 'zip',
            'business_type': 'business_type',
            'services': 'services',
            'notes': 'notes',
            'source': 'source',
            'lead_quality': 'lead_quality'
        }

        # Rename if needed
        for old, new in column_mapping.items():
            if old in df.columns and old != new:
                df = df.rename(columns={old: new})

        # Clean data
        df = df.dropna(subset=['email'])
        df['email'] = df['email'].astype(str).str.strip().str.lower()
        df = df[df['email'].str.contains('@', na=False)]
        df = df[df['email'].str.len() > 5]

        # Remove duplicates
        df = df.drop_duplicates(subset=['email'])

        # Fill NaN
        df = df.fillna('')

        # Convert to dict
        contacts = df.to_dict('records')

        # Clean up keys
        clean_contacts = []
        for contact in contacts:
            clean_contact = {}
            for k, v in contact.items():
                if k in column_mapping.values():
                    clean_contact[k] = str(v) if v is not None else ''
            clean_contacts.append(clean_contact)

        return clean_contacts

    @staticmethod
    def validate_emails(contacts: List[Dict]) -> tuple:
        """Validate emails and return valid/invalid lists"""
        import re
        email_pattern = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')

        valid = []
        invalid = []

        for contact in contacts:
            email = contact.get('email', '')
            if email_pattern.match(email):
                valid.append(contact)
            else:
                invalid.append(contact)

        return valid, invalid
