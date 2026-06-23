"""
SepticFlow Pro - Email Automation Dashboard
Complete Streamlit app for managing bulk email campaigns
"""
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import time
import json

import os
import ssl
import smtplib
from dotenv import load_dotenv
from jinja2 import Template as J2Template, TemplateSyntaxError

from database import SupabaseDB
from excel_parser import ExcelParser
from email_templates import get_template, TEMPLATES, EmailTemplate
from email_engine import EmailEngine
from reply_tracker import ReplyTracker
from config import Config, ANTI_SPAM_CONFIG

# Page config
st.set_page_config(
    page_title="SepticFlow Pro - Email Automation",
    page_icon="📧",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize session state
if 'db' not in st.session_state:
    try:
        st.session_state.db = SupabaseDB()
    except Exception as e:
        st.error("**Supabase connection failed.** Make sure `SUPABASE_URL` and `SUPABASE_KEY` are set in your Streamlit Cloud Secrets (App Settings → Secrets).")
        st.code(str(e))
        st.stop()
if 'engine' not in st.session_state:
    st.session_state.engine = EmailEngine(st.session_state.db)
if 'tracker' not in st.session_state:
    st.session_state.tracker = ReplyTracker(st.session_state.db)
if 'campaign_running' not in st.session_state:
    st.session_state.campaign_running = False

# Custom CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        color: #2c5282;
        margin-bottom: 0.5rem;
    }
    .sub-header {
        font-size: 1.1rem;
        color: #718096;
        margin-bottom: 2rem;
    }
    .metric-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 1.5rem;
        border-radius: 10px;
        color: white;
        text-align: center;
    }
    .metric-value {
        font-size: 2.5rem;
        font-weight: bold;
    }
    .metric-label {
        font-size: 0.9rem;
        opacity: 0.9;
    }
    .status-badge {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        border-radius: 9999px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .status-not-contacted { background: #fed7d7; color: #c53030; }
    .status-emailed { background: #bee3f8; color: #2b6cb0; }
    .status-opened { background: #c6f6d5; color: #276749; }
    .status-replied { background: #9ae6b4; color: #22543d; }
    .status-bounced { background: #feebc8; color: #c05621; }
    .status-unsubscribed { background: #e2e8f0; color: #4a5568; }
</style>
""", unsafe_allow_html=True)


# ─── Custom Template Helpers ───────────────────────────────────────────────────

def _custom_templates_path() -> str:
    return os.path.join(os.path.dirname(__file__), 'custom_templates.json')

def _load_custom_templates() -> dict:
    path = _custom_templates_path()
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def _save_custom_templates(templates: dict):
    with open(_custom_templates_path(), 'w', encoding='utf-8') as f:
        json.dump(templates, f, indent=2, ensure_ascii=False)

def _all_templates() -> dict:
    """Built-in templates (read-only) merged with user-created custom templates."""
    result = {k: {**v, '_builtin': True} for k, v in TEMPLATES.items()}
    result.update({k: {**v, '_builtin': False} for k, v in _load_custom_templates().items()})
    return result

def _get_any_template(key: str) -> EmailTemplate:
    """Return EmailTemplate for either a built-in or custom template key."""
    all_t = _all_templates()
    t = all_t.get(key) or all_t.get('direct_value')
    return EmailTemplate(t['subject'], t['body'])


# ─── Sidebar ──────────────────────────────────────────────────────────────────

def render_sidebar():
    with st.sidebar:
        st.markdown("## SepticFlow Pro")
        st.markdown("---")

        page = st.radio("Navigation", [
            "Dashboard",
            "Upload Leads",
            "Send Campaign",
            "Campaigns",
            "Contacts",
            "Replies",
            "Email Templates",
            "Email Accounts",
            "Settings"
        ])

        st.markdown("---")

        # Quick stats in sidebar
        try:
            stats = st.session_state.db.get_dashboard_stats()
            st.markdown("### Quick Stats")
            st.metric("Total Contacts", stats['total_contacts'])
            st.metric("Emails Sent", stats['total_emails_sent'])
            st.metric("Open Rate", f"{stats['open_rate']}%")
            st.metric("Reply Rate", f"{stats['reply_rate']}%")
        except:
            st.info("Connect to Supabase to see stats")

        return page


# ─── Dashboard ────────────────────────────────────────────────────────────────

def render_dashboard():
    st.markdown('<div class="main-header">Dashboard</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Overview of your email automation performance</div>', unsafe_allow_html=True)

    try:
        stats = st.session_state.db.get_dashboard_stats()

        col1, col2, col3, col4, col5 = st.columns(5)

        with col1:
            st.metric("Total Contacts", stats['total_contacts'])
        with col2:
            st.metric("Emails Sent", stats['total_emails_sent'])
        with col3:
            st.metric("Opens", stats['total_opens'])
        with col4:
            st.metric("Replies", stats['total_replies'])
        with col5:
            st.metric("Bounces", stats['total_bounces'])

        st.markdown("---")

        col1, col2 = st.columns(2)

        with col1:
            st.subheader("Campaign Performance")
            metrics_data = {
                'Metric': ['Open Rate', 'Reply Rate', 'Bounce Rate'],
                'Percentage': [stats['open_rate'], stats['reply_rate'], stats['bounce_rate']]
            }
            metrics_df = pd.DataFrame(metrics_data)
            st.bar_chart(metrics_df.set_index('Metric'))

            st.info(f"Industry Benchmarks: Open 20-25% (Yours: {stats['open_rate']}%), Reply 1-3% (Yours: {stats['reply_rate']}%), Bounce <2% (Yours: {stats['bounce_rate']}%)")

        with col2:
            st.subheader("Sending Status")
            try:
                sending_stats = st.session_state.engine.get_sending_stats()
                st.write(f"Sent Today: {sending_stats['sent_today']} / {sending_stats['daily_limit']}")
                st.progress(sending_stats['sent_today'] / sending_stats['daily_limit'])
                st.write(f"Sent This Hour: {sending_stats['sent_this_hour']} / {sending_stats['hourly_limit']}")
                st.progress(sending_stats['sent_this_hour'] / sending_stats['hourly_limit'])
                st.write(f"Remaining Today: {sending_stats['remaining_today']}")
                st.write(f"Remaining This Hour: {sending_stats['remaining_hour']}")
                if sending_stats['remaining_today'] < 10:
                    st.warning("Approaching daily limit!")
            except:
                st.info("Start a campaign to see sending stats")

        st.markdown("---")
        st.subheader("Recent Activity")
        try:
            recent = st.session_state.db.client.table('emails_sent').select('*').order('sent_at', desc=True).limit(10).execute()
            if recent.data:
                recent_df = pd.DataFrame(recent.data)
                recent_df['sent_at'] = pd.to_datetime(recent_df['sent_at']).dt.strftime('%Y-%m-%d %H:%M')
                st.dataframe(recent_df[['recipient_email', 'subject', 'status', 'sent_at']], use_container_width=True)
            else:
                st.info("No emails sent yet. Start your first campaign!")
        except Exception as e:
            st.error(f"Error loading recent activity: {e}")

    except Exception as e:
        st.error(f"Dashboard error: {e}")
        st.info("Make sure Supabase is connected and tables are created.")


# ─── Upload Leads ─────────────────────────────────────────────────────────────

def render_upload():
    st.markdown('<div class="main-header">Upload Leads</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Upload your Excel sheet to import contacts</div>', unsafe_allow_html=True)

    uploaded_file = st.file_uploader("Upload Excel file", type=['xlsx', 'xls'])

    if uploaded_file:
        try:
            parser = ExcelParser()
            contacts = parser.parse_excel(uploaded_file)
            st.success(f"Found {len(contacts)} contacts in the file")

            valid, invalid = parser.validate_emails(contacts)

            col1, col2 = st.columns(2)
            with col1:
                st.metric("Valid Emails", len(valid))
            with col2:
                st.metric("Invalid Emails", len(invalid))

            if invalid:
                with st.expander("View Invalid Emails"):
                    for inv in invalid:
                        st.text(f"X {inv.get('email', 'N/A')} - {inv.get('company_name', 'Unknown')}")

            with st.expander("Preview Contacts"):
                preview_df = pd.DataFrame(valid[:10])
                st.dataframe(preview_df, use_container_width=True)

            if st.button("Import to Database", type="primary"):
                with st.spinner("Importing contacts..."):
                    try:
                        result = st.session_state.db.insert_contacts(valid)
                        st.success(f"Successfully imported {len(valid)} contacts!")
                        st.balloons()
                    except Exception as e:
                        st.error(f"Import failed: {e}")
                        st.info("Note: If contacts already exist, they will be updated (upsert).")

        except Exception as e:
            st.error(f"Error parsing file: {e}")
            st.info("Make sure your Excel file has columns: Company Name, Email, etc.")


# ─── Send Campaign ────────────────────────────────────────────────────────────

def render_send_campaign():
    st.markdown('<div class="main-header">Send Campaign</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Create and send personalized email campaigns</div>', unsafe_allow_html=True)

    all_tpl = _all_templates()

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Campaign Settings")
        campaign_name = st.text_input("Campaign Name", value=f"Campaign {datetime.now().strftime('%Y-%m-%d')}")
        template_key = st.selectbox(
            "Email Template",
            options=list(all_tpl.keys()),
            format_func=lambda k: f"{'[Built-in] ' if all_tpl[k].get('_builtin') else '[Custom] '}{all_tpl[k]['name']}"
        )

        with st.expander("Preview Template"):
            st.write(f"Subject: {all_tpl[template_key]['subject']}")
            st.html(all_tpl[template_key]['body'][:500] + "...")

    with col2:
        st.subheader("Target Audience")
        try:
            all_contacts = st.session_state.db.get_contacts()
            if not all_contacts:
                st.warning("No contacts in database. Upload leads first!")
                return

            st.write(f"Total Contacts: {len(all_contacts)}")
            status_filter = st.multiselect("Filter by Status", options=list(set(c['status'] for c in all_contacts)), default=['Not Contacted'])
            state_filter = st.multiselect("Filter by State", options=sorted(list(set(c['state'] for c in all_contacts if c.get('state')))))

            filtered = all_contacts
            if status_filter:
                filtered = [c for c in filtered if c.get('status') in status_filter]
            if state_filter:
                filtered = [c for c in filtered if c.get('state') in state_filter]

            st.write(f"Selected for Campaign: {len(filtered)} contacts")

            with st.expander("View Selected Contacts"):
                selected_df = pd.DataFrame(filtered)
                st.dataframe(selected_df[['company_name', 'email', 'city', 'state', 'status']], use_container_width=True)
        except Exception as e:
            st.error(f"Error loading contacts: {e}")
            return

    st.markdown("---")
    st.subheader("Anti-Spam Settings")
    col1, col2, col3 = st.columns(3)
    with col1:
        daily_limit = st.number_input("Daily Limit", value=Config.DAILY_EMAIL_LIMIT, min_value=1, max_value=500)
    with col2:
        hourly_limit = st.number_input("Hourly Limit", value=Config.HOURLY_EMAIL_LIMIT, min_value=1, max_value=100)
    with col3:
        delay = st.number_input("Delay Between Emails (sec)", value=Config.DELAY_BETWEEN_EMAILS, min_value=30, max_value=600)

    st.info("Anti-Spam Protection: SMTP rotation, random delays, unique Message-IDs, List-Unsubscribe headers, rate limiting")

    st.markdown("---")

    if st.button("LAUNCH CAMPAIGN", type="primary", disabled=len(filtered) == 0 or st.session_state.campaign_running):
        if len(filtered) == 0:
            st.error("No contacts selected!")
            return

        st.session_state.campaign_running = True
        template = _get_any_template(template_key)
        campaign_id = st.session_state.db.create_campaign(
            name=campaign_name,
            subject=all_tpl[template_key]['subject'],
            template=template_key,
            from_email=Config.get_smtp_accounts()[0].from_email if Config.get_smtp_accounts() else "",
            total_recipients=len(filtered)
        )

        progress_container = st.container()
        with progress_container:
            progress_bar = st.progress(0)
            status_text = st.empty()
            log_container = st.empty()

            sent_count = 0
            failed_count = 0
            logs = []

            for i, contact in enumerate(filtered):
                if not st.session_state.campaign_running:
                    status_text.warning("Campaign paused by user")
                    break

                progress = (i + 1) / len(filtered)
                progress_bar.progress(progress)
                status_text.write(f"Sending {i+1}/{len(filtered)}: {contact.get('company_name', contact['email'])}")

                rendered = template.render(contact, campaign_id, "")

                result = st.session_state.engine.send_single(
                    contact=contact,
                    campaign_id=campaign_id,
                    subject=rendered['subject'],
                    body_html=rendered['body_html'],
                    body_text=rendered['body_text']
                )

                if result['success']:
                    sent_count += 1
                    logs.append(f"OK Sent to {contact['email']}")
                else:
                    failed_count += 1
                    logs.append(f"FAIL {contact['email']}: {result.get('error', 'Unknown')}")

                log_container.text("\n".join(logs[-5:]))

                if i < len(filtered) - 1:
                    delay_time = st.session_state.engine._get_random_delay()
                    status_text.write(f"Waiting {delay_time}s before next send...")
                    time.sleep(delay_time)

            st.session_state.campaign_running = False
            progress_bar.empty()
            status_text.empty()

            st.success(f"Campaign Complete! Sent: {sent_count}, Failed: {failed_count}, Total: {sent_count + failed_count}")
            st.balloons()


# ─── Campaigns ────────────────────────────────────────────────────────────────

def render_campaigns():
    st.markdown('<div class="main-header">Campaigns</div>', unsafe_allow_html=True)
    try:
        campaigns = st.session_state.db.client.table('campaigns').select('*').order('created_at', desc=True).execute()
        if campaigns.data:
            for campaign in campaigns.data:
                with st.expander(f"{campaign['name']} - {campaign['status'].upper()}"):
                    col1, col2, col3, col4 = st.columns(4)
                    with col1:
                        st.metric("Sent", campaign['sent_count'])
                    with col2:
                        st.metric("Opens", campaign['open_count'])
                    with col3:
                        st.metric("Replies", campaign['reply_count'])
                    with col4:
                        st.metric("Bounces", campaign['bounce_count'])
                    st.write(f"Created: {campaign['created_at']}")
                    st.write(f"From: {campaign['from_email']}")
                    st.write(f"Subject: {campaign['subject_template']}")
        else:
            st.info("No campaigns yet. Start your first campaign!")
    except Exception as e:
        st.error(f"Error loading campaigns: {e}")


# ─── Contacts ─────────────────────────────────────────────────────────────────

def render_contacts():
    st.markdown('<div class="main-header">Contacts</div>', unsafe_allow_html=True)
    try:
        contacts = st.session_state.db.get_contacts()
        if contacts:
            df = pd.DataFrame(contacts)
            search = st.text_input("Search contacts...")
            if search:
                df = df[df.astype(str).apply(lambda x: x.str.contains(search, case=False)).any(axis=1)]
            status_filter = st.multiselect("Filter by Status", options=df['status'].unique().tolist())
            if status_filter:
                df = df[df['status'].isin(status_filter)]
            st.dataframe(df, use_container_width=True)
            if st.button("Export to CSV"):
                csv = df.to_csv(index=False)
                st.download_button("Download CSV", csv, "contacts.csv", "text/csv")
        else:
            st.info("No contacts in database. Upload leads first!")
    except Exception as e:
        st.error(f"Error loading contacts: {e}")


# ─── Replies ──────────────────────────────────────────────────────────────────

def render_replies():
    st.markdown('<div class="main-header">Replies and Follow-ups</div>', unsafe_allow_html=True)
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Recent Replies")
        try:
            replies = st.session_state.db.client.table('replies').select('*, emails_sent(*)').order('replied_at', desc=True).limit(20).execute()
            if replies.data:
                for reply in replies.data:
                    st.markdown(f"**From:** {reply['emails_sent']['recipient_email']} | **Subject:** {reply['reply_subject']} | **Date:** {reply['replied_at'][:10]}")
                    st.text(f"{reply['reply_body'][:200]}...")
                    st.markdown("---")
            else:
                st.info("No replies yet. Check back later or click Check Inbox below.")
        except Exception as e:
            st.error(f"Error loading replies: {e}")

    with col2:
        st.subheader("Pending Follow-ups")
        try:
            followups = st.session_state.db.get_pending_followups()
            if followups:
                for fu in followups:
                    st.write(f"{fu['contacts']['company_name']} - Due: {fu['scheduled_for'][:10]}")
            else:
                st.info("No pending follow-ups")
        except:
            st.info("No follow-ups scheduled")

        st.markdown("---")
        if st.button("Check Inbox for Replies"):
            with st.spinner("Checking inbox..."):
                try:
                    new_replies = st.session_state.tracker.check_replies(since_hours=24)
                    if new_replies:
                        st.success(f"Found {len(new_replies)} new replies!")
                        for reply in new_replies:
                            st.write(f"{reply['from']}: {reply['subject']}")
                    else:
                        st.info("No new replies found")
                except Exception as e:
                    st.error(f"Error checking inbox: {e}")


# ─── Email Templates ──────────────────────────────────────────────────────────

def render_template_manager():
    st.markdown('<div class="main-header">Email Templates</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Create, edit, and preview email templates side by side with real contact data</div>', unsafe_allow_html=True)

    custom = _load_custom_templates()
    all_tpl = _all_templates()

    SENTINEL = "__new__"
    options = [SENTINEL] + list(all_tpl.keys())

    def fmt_opt(k):
        if k == SENTINEL:
            return "+ New Template"
        t = all_tpl[k]
        tag = "[Built-in]" if t.get('_builtin') else "[Custom]"
        return f"{tag} {t['name']}"

    selected_key = st.selectbox("Select template", options, format_func=fmt_opt)

    is_new = selected_key == SENTINEL
    tpl_data = {} if is_new else all_tpl[selected_key]
    is_builtin = tpl_data.get('_builtin', False)

    st.markdown("---")
    col_editor, col_preview = st.columns(2)

    # ── Editor ────────────────────────────────────────────────────────────────
    with col_editor:
        st.subheader("Editor" if not is_builtin else "Template (read-only)")

        if is_new:
            t_id = st.text_input(
                "Template ID",
                placeholder="my_custom_template",
                help="Unique key with no spaces — used internally",
                key="tpl_new_id"
            )
        else:
            t_id = selected_key

        t_name = st.text_input(
            "Template Name",
            value=tpl_data.get('name', ''),
            disabled=is_builtin,
            key=f"tpl_name_{selected_key}"
        )
        t_subject = st.text_input(
            "Subject Line",
            value=tpl_data.get('subject', ''),
            disabled=is_builtin,
            help="Use {{company_name}}, {{contact_name}}, {{city}}, etc.",
            key=f"tpl_subj_{selected_key}"
        )
        t_body = st.text_area(
            "Email Body (HTML)",
            value=tpl_data.get('body', ''),
            height=460,
            disabled=is_builtin,
            help="Full HTML supported. Use {{variable}} placeholders for personalization.",
            key=f"tpl_body_{selected_key}"
        )

        if is_new:
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Save Template", type="primary"):
                    tid = t_id.strip().replace(" ", "_")
                    if not tid:
                        st.error("Template ID is required.")
                    elif tid in TEMPLATES or tid in custom:
                        st.error(f"ID '{tid}' is already taken. Choose a different one.")
                    elif not t_name.strip() or not t_subject.strip() or not t_body.strip():
                        st.error("Name, subject, and body are all required.")
                    else:
                        custom[tid] = {'name': t_name, 'subject': t_subject, 'body': t_body}
                        _save_custom_templates(custom)
                        st.success(f"Template '{t_name}' saved!")
                        st.rerun()
        elif not is_builtin:
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Save Changes", type="primary"):
                    if not t_name.strip() or not t_subject.strip() or not t_body.strip():
                        st.error("All fields are required.")
                    else:
                        custom[selected_key] = {'name': t_name, 'subject': t_subject, 'body': t_body}
                        _save_custom_templates(custom)
                        st.success("Changes saved!")
                        st.rerun()
            with c2:
                confirm_del = st.checkbox("Confirm deletion")
                if st.button("Delete Template", disabled=not confirm_del):
                    del custom[selected_key]
                    _save_custom_templates(custom)
                    st.warning(f"Template '{tpl_data['name']}' deleted.")
                    st.rerun()
        else:
            st.info("Built-in templates are read-only. Select '+ New Template' to create your own.")

        with st.expander("Available variables"):
            st.markdown("""
| Variable | Description |
|---|---|
| `{{company_name}}` | Company name |
| `{{contact_name}}` | Contact person's name |
| `{{email}}` | Email address |
| `{{city}}` | City |
| `{{state}}` | State |
| `{{phone}}` | Phone number |
| `{{services}}` | Services offered |
| `{{tracking_pixel}}` | Open-tracking pixel (auto-set when sending) |
""")

    # ── Live Preview ──────────────────────────────────────────────────────────
    with col_preview:
        st.subheader("Live Preview")

        dummy_contact = {
            'company_name': 'Smith Septic Services',
            'contact_name': 'John Smith',
            'email': 'john@smithseptic.com',
            'city': 'Nashville',
            'state': 'TN',
            'phone': '(615) 555-0123',
            'services': 'Septic Pumping & Inspections',
        }

        try:
            contacts = st.session_state.db.get_contacts()
        except Exception:
            contacts = []

        if contacts:
            labels = [f"{c.get('company_name', '?')} — {c.get('email', '')}" for c in contacts[:50]]
            idx = st.selectbox(
                "Preview with contact:",
                range(len(labels)),
                format_func=lambda i: labels[i],
                key="tpl_preview_contact"
            )
            preview_contact = contacts[idx]
        else:
            st.caption("No contacts in DB — using example contact")
            preview_contact = dummy_contact

        preview_subject = t_subject
        preview_body = t_body

        if not preview_subject and not preview_body:
            st.info("Fill in the template fields on the left to see a preview.")
        else:
            try:
                rendered_subj = J2Template(preview_subject).render(**preview_contact)
                rendered_body = J2Template(preview_body).render(**preview_contact, tracking_pixel="")

                st.markdown(f"**To:** `{preview_contact.get('email', '')}`")
                st.markdown(f"**Subject:** {rendered_subj}")
                st.divider()
                st.components.v1.html(rendered_body, height=500, scrolling=True)

                with st.expander("Plain text version"):
                    et = EmailTemplate(preview_subject, preview_body)
                    st.text(et._html_to_text(rendered_body))

                with st.expander("Contact data used"):
                    st.json({k: v for k, v in preview_contact.items() if k != 'id'})

            except TemplateSyntaxError as e:
                st.error(f"Template syntax error: {e}")
            except Exception as e:
                st.error(f"Preview error: {e}")


# ─── Email Accounts ───────────────────────────────────────────────────────────

def _test_smtp_login(host, port, user, password) -> tuple[bool, str]:
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP(host, int(port), timeout=10) as s:
            s.starttls(ctx)
            s.login(user, password)
        return True, "Connected successfully"
    except smtplib.SMTPAuthenticationError:
        return False, "Wrong password or App Password not enabled"
    except Exception as e:
        return False, str(e)


def _append_account_to_env(email: str, password: str, slot_index: int):
    """Append a new SMTP account block to .env at the given slot index (0 = primary)."""
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    if slot_index == 0:
        block = (
            f"\n# Gmail Account 1 (added via UI)\n"
            f"SMTP_HOST=smtp.gmail.com\nSMTP_PORT=587\n"
            f"SMTP_USER={email}\nSMTP_PASSWORD={password}\nSMTP_FROM_EMAIL={email}\n"
        )
    else:
        n = slot_index
        block = (
            f"\n# Gmail Account {slot_index + 1} (added via UI)\n"
            f"SMTP_BACKUP_{n}_HOST=smtp.gmail.com\nSMTP_BACKUP_{n}_PORT=587\n"
            f"SMTP_BACKUP_{n}_USER={email}\nSMTP_BACKUP_{n}_PASSWORD={password}\n"
            f"SMTP_BACKUP_{n}_FROM={email}\n"
        )
    with open(env_path, 'a', encoding='utf-8') as f:
        f.write(block)
    load_dotenv(override=True)


def render_email_accounts():
    st.markdown('<div class="main-header">Email Accounts</div>', unsafe_allow_html=True)

    tab1, tab2 = st.tabs(["Manage Accounts", "Email Preview"])

    # ── Tab 1: Manage Accounts ──────────────────────────────────────────────
    with tab1:
        accounts = Config.get_smtp_accounts()
        engine_stats = {}
        if hasattr(st.session_state, 'engine') and st.session_state.engine:
            for acct in st.session_state.engine.get_sending_stats().get('accounts', []):
                engine_stats[acct['email']] = acct

        if accounts:
            st.info(f"{len(accounts)} account(s) configured — {Config.PER_ACCOUNT_DAILY_LIMIT * len(accounts)} emails/day total")
            for i, acct in enumerate(accounts):
                live = engine_stats.get(acct.from_email, {})
                sent = live.get('sent_today', 0)
                limit = Config.PER_ACCOUNT_DAILY_LIMIT
                with st.expander(f"Account {i+1}: {acct.from_email} — {sent}/{limit} sent today"):
                    col1, col2, col3 = st.columns([2, 1, 1])
                    with col1:
                        st.write(f"**Host:** {acct.host}:{acct.port}")
                        st.write(f"**User:** {acct.user}")
                    with col2:
                        st.metric("Sent today", sent)
                        st.metric("Remaining", limit - sent)
                    with col3:
                        if st.button("Test", key=f"test_{i}"):
                            ok, msg = _test_smtp_login(acct.host, acct.port, acct.user, acct.password)
                            if ok:
                                st.success(msg)
                            else:
                                st.error(msg)
                    if sent > 0:
                        st.progress(sent / limit)
        else:
            st.warning("No accounts configured yet. Add one below.")

        st.markdown("---")
        st.subheader("Add a New Gmail Account")
        with st.form("add_account_form"):
            new_email = st.text_input("Gmail address", placeholder="yourname@gmail.com")
            new_password = st.text_input("App Password (16 chars from Google Account → Security → App Passwords)", type="password")
            submitted = st.form_submit_button("Test & Add Account")

        if submitted:
            if not new_email or not new_password:
                st.error("Please fill in both fields.")
            elif any(a.from_email == new_email for a in accounts):
                st.warning(f"{new_email} is already configured.")
            elif len(accounts) >= 10:
                st.error("Maximum 10 accounts reached.")
            else:
                with st.spinner("Testing connection..."):
                    ok, msg = _test_smtp_login("smtp.gmail.com", 587, new_email, new_password)
                if ok:
                    slot = len(accounts)
                    _append_account_to_env(new_email, new_password, slot)
                    # Refresh engine accounts without full restart
                    st.session_state.engine.smtp_accounts = Config.get_smtp_accounts()
                    st.session_state.engine._account_counters = {
                        i: {'sent_today': 0, 'sent_this_hour': 0,
                            'hour_start': __import__('datetime').datetime.now(),
                            'day_start': __import__('datetime').datetime.now()}
                        for i in range(len(st.session_state.engine.smtp_accounts))
                    }
                    st.success(f"Account {new_email} added and verified! Now sending {Config.PER_ACCOUNT_DAILY_LIMIT * len(Config.get_smtp_accounts())} emails/day total.")
                    st.rerun()
                else:
                    st.error(f"Connection failed: {msg}")
                    st.info("Make sure 2-Step Verification is on and you're using an App Password (not your regular Gmail password).")

    # ── Tab 2: Email Preview ────────────────────────────────────────────────
    with tab2:
        st.subheader("Preview Email with a Real Contact")
        try:
            contacts = st.session_state.db.get_contacts()
        except Exception:
            contacts = []

        if not contacts:
            st.warning("No contacts in database yet. Upload leads first via the Upload Leads page.")
        else:
            col1, col2 = st.columns(2)
            with col1:
                contact_labels = [
                    f"{c.get('company_name', 'Unknown')} — {c.get('email', '')}"
                    for c in contacts[:50]
                ]
                selected_idx = st.selectbox("Pick a contact", range(len(contact_labels)),
                                            format_func=lambda i: contact_labels[i])
                contact = contacts[selected_idx]

            with col2:
                all_tpl = _all_templates()
                template_key = st.selectbox(
                    "Pick a template",
                    list(all_tpl.keys()),
                    format_func=lambda k: f"{'[Built-in] ' if all_tpl[k].get('_builtin') else '[Custom] '}{all_tpl[k]['name']}"
                )

            template = _get_any_template(template_key)
            rendered = template.render(contact, "preview-000", "")

            st.markdown("---")
            st.markdown(f"**To:** {contact.get('email', '')}")
            st.markdown(f"**Subject:** {rendered['subject']}")
            st.markdown("**Body preview:**")
            st.components.v1.html(rendered['body_html'], height=550, scrolling=True)

            with st.expander("Plain text version"):
                st.text(rendered['body_text'])

            with st.expander("Contact data used"):
                st.json({k: v for k, v in contact.items() if k != 'id'})


# ─── Settings ─────────────────────────────────────────────────────────────────

def render_settings():
    st.markdown('<div class="main-header">Settings</div>', unsafe_allow_html=True)

    st.subheader("SMTP Accounts & Daily Quota")
    accounts = Config.get_smtp_accounts()
    if accounts:
        # Pull live per-account stats from the engine if available
        engine_stats = {}
        if hasattr(st.session_state, 'engine') and st.session_state.engine:
            stats = st.session_state.engine.get_sending_stats()
            for acct in stats.get('accounts', []):
                engine_stats[acct['email']] = acct

        total_capacity = Config.PER_ACCOUNT_DAILY_LIMIT * len(accounts)
        st.info(f"{len(accounts)} sender account(s) configured — {total_capacity} emails/day total capacity ({Config.PER_ACCOUNT_DAILY_LIMIT}/account)")

        for i, account in enumerate(accounts):
            live = engine_stats.get(account.from_email, {})
            sent = live.get('sent_today', 0)
            limit = Config.PER_ACCOUNT_DAILY_LIMIT
            label = f"Account {i+1}: {account.from_email} — {sent}/{limit} sent today"
            with st.expander(label):
                col1, col2 = st.columns(2)
                with col1:
                    st.write(f"**Host:** {account.host}")
                    st.write(f"**Port:** {account.port}")
                    st.write(f"**User:** {account.user}")
                    st.write(f"**From Name:** {account.from_name}")
                with col2:
                    st.metric("Sent today", sent)
                    st.metric("Remaining today", limit - sent)
                    if live:
                        st.metric("Sent this hour", live.get('sent_this_hour', 0))
                if sent > 0:
                    st.progress(sent / limit)
    else:
        st.warning("No SMTP accounts configured. Add them to your .env file.")
        st.info("Copy `.env.example` to `.env` and fill in your SMTP credentials. Add up to 10 accounts for 1000 emails/day.")

    st.markdown("---")
    st.subheader("Supabase Connection")
    st.write(f"URL: {Config.SUPABASE_URL}")
    st.write(f"Connected: {'Yes' if Config.SUPABASE_URL else 'No'}")

    st.markdown("---")
    st.subheader("Database Setup")
    if st.button("Show SQL Setup Script"):
        sql = st.session_state.db.create_contacts_table()
        st.code(sql, language='sql')
        st.info("Run this SQL in your Supabase SQL Editor to create tables")

    st.markdown("---")
    st.subheader("Anti-Spam Settings")
    st.json(ANTI_SPAM_CONFIG)


# ─── Main ─────────────────────────────────────────────────────────────────────

page = render_sidebar()

if page == "Dashboard":
    render_dashboard()
elif page == "Upload Leads":
    render_upload()
elif page == "Send Campaign":
    render_send_campaign()
elif page == "Campaigns":
    render_campaigns()
elif page == "Contacts":
    render_contacts()
elif page == "Replies":
    render_replies()
elif page == "Email Templates":
    render_template_manager()
elif page == "Email Accounts":
    render_email_accounts()
elif page == "Settings":
    render_settings()
