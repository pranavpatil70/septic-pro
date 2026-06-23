"""
SepticFlow Pro - Email Automation Dashboard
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

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="SepticFlow Pro - Email Automation",
    page_icon="📧",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── Session state init ────────────────────────────────────────────────────────
if 'db' not in st.session_state:
    try:
        st.session_state.db = SupabaseDB()
    except Exception as e:
        st.error("**Supabase connection failed.** Add `SUPABASE_URL` and `SUPABASE_KEY` to Streamlit Cloud Secrets (App Settings → Secrets).")
        st.code(str(e))
        st.stop()

if 'engine' not in st.session_state:
    st.session_state.engine = EmailEngine(st.session_state.db)
if 'tracker' not in st.session_state:
    st.session_state.tracker = ReplyTracker(st.session_state.db)
if 'campaign_running' not in st.session_state:
    st.session_state.campaign_running = False

# ── Global CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .main-header { font-size:2.2rem; font-weight:bold; color:#2c5282; margin-bottom:0.3rem; }
    .sub-header  { font-size:1rem; color:#718096; margin-bottom:1.5rem; }
    .flow-box    { background:#f7fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px 18px; text-align:center; font-size:13px; }
    .flow-arrow  { text-align:center; font-size:22px; color:#4a5568; line-height:1.2; }
    .badge-sent  { background:#bee3f8; color:#2b6cb0; padding:2px 10px; border-radius:9999px; font-size:12px; font-weight:600; }
    .badge-open  { background:#c6f6d5; color:#276749; padding:2px 10px; border-radius:9999px; font-size:12px; font-weight:600; }
    .badge-reply { background:#9ae6b4; color:#22543d; padding:2px 10px; border-radius:9999px; font-size:12px; font-weight:600; }
    .badge-bounce{ background:#feebc8; color:#c05621; padding:2px 10px; border-radius:9999px; font-size:12px; font-weight:600; }
    .badge-unsub { background:#e2e8f0; color:#4a5568; padding:2px 10px; border-radius:9999px; font-size:12px; font-weight:600; }
</style>
""", unsafe_allow_html=True)


# ── Custom template helpers ───────────────────────────────────────────────────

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
    result = {k: {**v, '_builtin': True} for k, v in TEMPLATES.items()}
    result.update({k: {**v, '_builtin': False} for k, v in _load_custom_templates().items()})
    return result

def _get_any_template(key: str) -> EmailTemplate:
    all_t = _all_templates()
    t = all_t.get(key) or all_t.get('direct_value')
    return EmailTemplate(t['subject'], t['body'])


# ── Sidebar ───────────────────────────────────────────────────────────────────

def render_sidebar():
    with st.sidebar:
        st.markdown("## SepticFlow Pro")
        st.markdown("---")
        page = st.radio("Navigation", [
            "Dashboard",
            "System Flow",
            "Upload Leads",
            "Send Campaign",
            "Campaigns",
            "Contacts",
            "Replies",
            "Email Templates",
            "Email Accounts",
            "Settings",
        ])
        st.markdown("---")
        try:
            stats = st.session_state.db.get_dashboard_stats()
            st.markdown("### Quick Stats")
            st.metric("Contacts", stats['total_contacts'])
            st.metric("Sent", stats['total_emails_sent'])
            st.metric("Open Rate", f"{stats['open_rate']}%")
            st.metric("Reply Rate", f"{stats['reply_rate']}%")
        except Exception:
            st.info("Connect to Supabase to see stats")

        # Show account count
        accounts = Config.get_smtp_accounts()
        if accounts:
            st.markdown("---")
            st.markdown(f"**{len(accounts)} Gmail account(s)** active")
            capacity = Config.PER_ACCOUNT_DAILY_LIMIT * len(accounts)
            st.caption(f"{capacity} emails/day capacity")

        return page


# ── Dashboard ─────────────────────────────────────────────────────────────────

def render_dashboard():
    st.markdown('<div class="main-header">Dashboard</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Real-time overview of all campaign activity</div>', unsafe_allow_html=True)

    try:
        stats = st.session_state.db.get_dashboard_stats()

        # Top metrics
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("Contacts", stats['total_contacts'])
        c2.metric("Emails Sent", stats['total_emails_sent'])
        c3.metric("Opens", stats['total_opens'])
        c4.metric("Replies", stats['total_replies'])
        c5.metric("Bounces", stats['total_bounces'])
        c6.metric("Campaigns", stats['total_campaigns'])

        st.markdown("---")

        col1, col2 = st.columns(2)

        with col1:
            st.subheader("Performance Rates")
            rates_df = pd.DataFrame({
                'Metric': ['Open Rate', 'Reply Rate', 'Bounce Rate'],
                '%': [stats['open_rate'], stats['reply_rate'], stats['bounce_rate']]
            })
            st.bar_chart(rates_df.set_index('Metric'))
            st.caption("Benchmarks: Opens 20-25% · Replies 1-3% · Bounces <2%")

        with col2:
            st.subheader("Sending Capacity")
            try:
                s = st.session_state.engine.get_sending_stats()
                daily_pct = s['sent_today'] / s['daily_limit'] if s['daily_limit'] > 0 else 0
                hourly_pct = s['sent_this_hour'] / s['hourly_limit'] if s['hourly_limit'] > 0 else 0

                st.write(f"**Today:** {s['sent_today']} / {s['daily_limit']} ({s['remaining_today']} remaining)")
                st.progress(min(daily_pct, 1.0))
                st.write(f"**This hour:** {s['sent_this_hour']} / {s['hourly_limit']} ({s['remaining_hour']} remaining)")
                st.progress(min(hourly_pct, 1.0))

                if daily_pct > 0.9:
                    st.warning("Approaching daily limit!")

                # Per-account table
                if s['accounts']:
                    st.markdown("**Per-account breakdown:**")
                    acct_df = pd.DataFrame([{
                        'Account': a['email'].split('@')[0] + '@...',
                        'Sent Today': a['sent_today'],
                        'This Hour': a['sent_this_hour'],
                        'Daily Left': a['daily_limit'] - a['sent_today'],
                    } for a in s['accounts']])
                    st.dataframe(acct_df, use_container_width=True, hide_index=True)
            except Exception:
                st.info("Start a campaign to see live sending stats")

        st.markdown("---")
        st.subheader("Recent Activity")
        try:
            recent = st.session_state.db.client.table('emails_sent').select(
                'recipient_email, subject, status, smtp_account, sent_at'
            ).order('sent_at', desc=True).limit(15).execute()
            if recent.data:
                df = pd.DataFrame(recent.data)
                df['sent_at'] = pd.to_datetime(df['sent_at']).dt.strftime('%Y-%m-%d %H:%M')
                df['smtp_account'] = df['smtp_account'].str.split('@').str[0]
                st.dataframe(df, use_container_width=True, hide_index=True)
            else:
                st.info("No emails sent yet — launch your first campaign!")
        except Exception as e:
            st.error(f"Recent activity error: {e}")

    except Exception as e:
        st.error(f"Dashboard error: {e}")
        st.info("Make sure Supabase is connected and tables are created (Settings → Show SQL Setup Script).")


# ── System Flow ───────────────────────────────────────────────────────────────

def render_system_flow():
    st.markdown('<div class="main-header">System Flow</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">End-to-end process: from lead upload to tracked reply</div>', unsafe_allow_html=True)

    accounts = Config.get_smtp_accounts()
    n_accounts = len(accounts)
    account_labels = "<br>".join(
        [f"📮 {a.from_email}" for a in accounts]
    ) if accounts else "📮 No accounts configured"

    mermaid_diagram = f"""
flowchart TD
    A["📊 <b>Upload Leads</b><br/>Excel → Supabase contacts table"]
    B["⚙️ <b>Campaign Setup</b><br/>Pick template · Filter audience"]
    C["🔄 <b>SMTP Rotation Engine</b><br/>Round-robin across {n_accounts} account(s)<br/>{Config.PER_ACCOUNT_DAILY_LIMIT}/day per account · {Config.HOURLY_EMAIL_LIMIT}/hour"]
    D["✉️ <b>Email Composition</b><br/>Jinja2 personalization<br/>+ Tracking pixel injected<br/>+ Unsubscribe footer<br/>+ Anti-spam headers"]
    E["✈️ <b>Email Delivered</b><br/>Random {Config.DELAY_BETWEEN_EMAILS}s±2min delay between sends"]

    OPEN["👁️ <b>Opened</b><br/>Pixel fires → Flask server<br/>→ email_opens table"]
    REPLY["💬 <b>Replied</b><br/>IMAP scan all {n_accounts} inbox(es)<br/>Match by Message-ID<br/>→ replies table"]
    BOUNCE["⚠️ <b>Hard Bounce</b><br/>SMTPRecipientsRefused<br/>→ bounces table"]
    UNSUB["🚫 <b>Unsubscribed</b><br/>Click opt-out link<br/>→ contact status updated"]

    FUCHECK["⏰ <b>Follow-up Check</b><br/>No reply after {Config.FOLLOWUP_DAYS} days?"]
    FU["📤 <b>Follow-up Sent</b><br/>Via follow_ups table"]

    DB[("🗄️ <b>Supabase DB</b><br/>contacts · campaigns<br/>emails_sent · email_opens<br/>replies · bounces · follow_ups")]
    DASH["📈 <b>Dashboard</b><br/>Real-time rates · per-account stats<br/>Campaign performance"]

    A --> B --> C --> D --> E
    E --> OPEN
    E --> REPLY
    E --> BOUNCE
    E --> UNSUB
    OPEN & REPLY & BOUNCE & UNSUB --> DB
    DB --> FUCHECK
    FUCHECK -->|"Yes"| FU --> D
    FUCHECK -->|"No reply needed"| DASH
    DB --> DASH

    style A    fill:#ebf8ff,stroke:#3182ce,color:#1a202c
    style B    fill:#ebf8ff,stroke:#3182ce,color:#1a202c
    style C    fill:#e9d8fd,stroke:#6b46c1,color:#1a202c
    style D    fill:#e9d8fd,stroke:#6b46c1,color:#1a202c
    style E    fill:#e9d8fd,stroke:#6b46c1,color:#1a202c
    style OPEN   fill:#c6f6d5,stroke:#38a169,color:#1a202c
    style REPLY  fill:#c6f6d5,stroke:#38a169,color:#1a202c
    style BOUNCE fill:#feebc8,stroke:#dd6b20,color:#1a202c
    style UNSUB  fill:#e2e8f0,stroke:#718096,color:#1a202c
    style FUCHECK fill:#fefcbf,stroke:#d69e2e,color:#1a202c
    style FU   fill:#fefcbf,stroke:#d69e2e,color:#1a202c
    style DB   fill:#1a202c,stroke:#4a5568,color:#f7fafc
    style DASH fill:#2c5282,stroke:#2b6cb0,color:#f7fafc
"""

    mermaid_html = f"""
<!DOCTYPE html>
<html>
<head>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
<style>
  body {{ margin:0; background:#fff; font-family:Arial,sans-serif; }}
  .mermaid {{ max-width:100%; }}
</style>
</head>
<body>
<div class="mermaid">
{mermaid_diagram}
</div>
<script>
  mermaid.initialize({{ startOnLoad: true, theme: 'base',
    themeVariables: {{ fontSize: '13px' }},
    flowchart: {{ htmlLabels: true, curve: 'basis' }}
  }});
</script>
</body>
</html>
"""
    st.components.v1.html(mermaid_html, height=820, scrolling=True)

    st.markdown("---")

    # Legend / feature status
    st.subheader("Feature Status")
    f1, f2, f3, f4 = st.columns(4)

    tracking_ok = bool(Config.TRACKING_DOMAIN and 'localhost' not in Config.TRACKING_DOMAIN)
    imap_ok = bool(Config.IMAP_USER)
    smtp_ok = n_accounts > 0

    with f1:
        icon = "✅" if smtp_ok else "❌"
        st.metric(f"{icon} SMTP Rotation", f"{n_accounts} account(s)")
        st.caption("Round-robin across all Gmail accounts")

    with f2:
        icon = "✅" if tracking_ok else "⚠️"
        st.metric(f"{icon} Open Tracking", "Active" if tracking_ok else "Localhost only")
        st.caption(f"TRACKING_DOMAIN: {Config.TRACKING_DOMAIN or 'not set'}")

    with f3:
        icon = "✅" if imap_ok else "❌"
        st.metric(f"{icon} Reply Tracking", f"{n_accounts} inbox(es)" if imap_ok else "Not configured")
        st.caption("Scans all Gmail accounts via IMAP")

    with f4:
        st.metric("✅ Bounce Detection", "Active")
        st.caption("Caught at SMTP send time (hard bounces)")


# ── Upload Leads ──────────────────────────────────────────────────────────────

def render_upload():
    st.markdown('<div class="main-header">Upload Leads</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Import contacts from Excel into Supabase</div>', unsafe_allow_html=True)

    uploaded_file = st.file_uploader("Upload Excel file", type=['xlsx', 'xls'])
    if uploaded_file:
        try:
            parser = ExcelParser()
            contacts = parser.parse_excel(uploaded_file)
            st.success(f"Found {len(contacts)} contacts")

            valid, invalid = parser.validate_emails(contacts)
            col1, col2 = st.columns(2)
            col1.metric("Valid Emails", len(valid))
            col2.metric("Invalid / Skipped", len(invalid))

            if invalid:
                with st.expander("View invalid emails"):
                    for inv in invalid:
                        st.text(f"✗ {inv.get('email', 'N/A')} — {inv.get('company_name', '')}")

            with st.expander("Preview (first 10)"):
                st.dataframe(pd.DataFrame(valid[:10]), use_container_width=True)

            if st.button("Import to Database", type="primary"):
                with st.spinner("Importing..."):
                    try:
                        st.session_state.db.insert_contacts(valid)
                        st.success(f"Imported {len(valid)} contacts!")
                        st.balloons()
                    except Exception as e:
                        st.error(f"Import failed: {e}")
        except Exception as e:
            st.error(f"Parse error: {e}")
            st.info("Make sure the Excel file has columns: Company Name, Email, City, State, etc.")


# ── Send Campaign ─────────────────────────────────────────────────────────────

def render_send_campaign():
    st.markdown('<div class="main-header">Send Campaign</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Create and launch a personalized email campaign</div>', unsafe_allow_html=True)

    all_tpl = _all_templates()

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Campaign Settings")
        campaign_name = st.text_input("Campaign Name", value=f"Campaign {datetime.now().strftime('%Y-%m-%d')}")
        template_key = st.selectbox(
            "Email Template",
            list(all_tpl.keys()),
            format_func=lambda k: f"{'[Built-in] ' if all_tpl[k].get('_builtin') else '[Custom] '}{all_tpl[k]['name']}"
        )
        with st.expander("Preview Template"):
            st.write(f"**Subject:** {all_tpl[template_key]['subject']}")
            st.html(all_tpl[template_key]['body'][:600] + "...")

    with col2:
        st.subheader("Target Audience")
        try:
            all_contacts = st.session_state.db.get_contacts()
            if not all_contacts:
                st.warning("No contacts yet — upload leads first!")
                return

            st.write(f"Total in DB: **{len(all_contacts)}**")
            status_filter = st.multiselect(
                "Filter by Status",
                options=list(set(c['status'] for c in all_contacts)),
                default=['Not Contacted']
            )
            state_filter = st.multiselect(
                "Filter by State",
                options=sorted(set(c['state'] for c in all_contacts if c.get('state')))
            )

            filtered = all_contacts
            if status_filter:
                filtered = [c for c in filtered if c.get('status') in status_filter]
            if state_filter:
                filtered = [c for c in filtered if c.get('state') in state_filter]

            st.write(f"Selected for campaign: **{len(filtered)}**")
            with st.expander("View selected contacts"):
                st.dataframe(
                    pd.DataFrame(filtered)[['company_name', 'email', 'city', 'state', 'status']],
                    use_container_width=True
                )
        except Exception as e:
            st.error(f"Error loading contacts: {e}")
            return

    st.markdown("---")
    st.subheader("Sending Settings")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.number_input("Daily Limit", value=Config.DAILY_EMAIL_LIMIT, min_value=1, max_value=500)
    with c2:
        st.number_input("Hourly Limit", value=Config.HOURLY_EMAIL_LIMIT, min_value=1, max_value=100)
    with c3:
        st.number_input("Delay Between Emails (sec)", value=Config.DELAY_BETWEEN_EMAILS, min_value=30, max_value=600)

    accounts = Config.get_smtp_accounts()
    if accounts:
        st.info(f"**{len(accounts)} Gmail account(s)** active — {Config.PER_ACCOUNT_DAILY_LIMIT * len(accounts)} emails/day capacity. Tracking pixel + unsubscribe footer injected automatically.")
    else:
        st.error("No Gmail accounts configured. Add them in Email Accounts or Streamlit Secrets.")
        return

    st.markdown("---")

    if st.button("LAUNCH CAMPAIGN", type="primary",
                  disabled=not filtered or st.session_state.campaign_running):

        st.session_state.campaign_running = True
        template = _get_any_template(template_key)
        campaign_id = st.session_state.db.create_campaign(
            name=campaign_name,
            subject=all_tpl[template_key]['subject'],
            template=template_key,
            from_email=accounts[0].from_email,
            total_recipients=len(filtered)
        )

        progress_bar = st.progress(0)
        status_text = st.empty()
        log_box = st.empty()
        sent_count = failed_count = 0
        logs = []

        for i, contact in enumerate(filtered):
            if not st.session_state.campaign_running:
                status_text.warning("Campaign stopped.")
                break

            progress_bar.progress((i + 1) / len(filtered))
            status_text.write(f"Sending {i+1}/{len(filtered)}: {contact.get('company_name', contact['email'])}")

            rendered = template.render(contact, campaign_id, "")
            result = st.session_state.engine.send_single(
                contact=contact,
                campaign_id=campaign_id,
                subject=rendered['subject'],
                body_html=rendered['body_html'],
                body_text=rendered['body_text'],
            )

            if result['success']:
                sent_count += 1
                logs.append(f"✓ {contact['email']} via {result.get('smtp_used', '?').split('@')[0]}")
            else:
                failed_count += 1
                logs.append(f"✗ {contact['email']}: {result.get('error', '?')}")

            log_box.text("\n".join(logs[-6:]))

            if i < len(filtered) - 1:
                delay = st.session_state.engine._get_random_delay()
                status_text.write(f"Waiting {delay}s...")
                time.sleep(delay)

        st.session_state.campaign_running = False
        st.session_state.db.update_campaign_status(campaign_id, 'completed')
        progress_bar.empty()
        status_text.empty()
        st.success(f"Campaign complete! ✓ Sent: {sent_count}  ✗ Failed: {failed_count}")
        st.balloons()


# ── Campaigns ─────────────────────────────────────────────────────────────────

def render_campaigns():
    st.markdown('<div class="main-header">Campaigns</div>', unsafe_allow_html=True)
    try:
        result = st.session_state.db.client.table('campaigns').select('*').order('created_at', desc=True).execute()
        if result.data:
            for c in result.data:
                total = c['total_recipients'] or 1
                with st.expander(f"{c['name']}  —  {c['status'].upper()}  —  {(c.get('created_at') or '')[:10]}"):
                    m1, m2, m3, m4, m5 = st.columns(5)
                    m1.metric("Sent", c['sent_count'])
                    m2.metric("Opens", c['open_count'])
                    m3.metric("Replies", c['reply_count'])
                    m4.metric("Bounces", c['bounce_count'])
                    open_rate = round(c['open_count'] / max(c['sent_count'], 1) * 100, 1)
                    m5.metric("Open Rate", f"{open_rate}%")
                    st.caption(f"From: {c['from_email']}  ·  Recipients: {c['total_recipients']}  ·  Subject: {c['subject_template']}")
        else:
            st.info("No campaigns yet. Start your first campaign!")
    except Exception as e:
        st.error(f"Error loading campaigns: {e}")


# ── Contacts ──────────────────────────────────────────────────────────────────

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

            # Status summary
            status_counts = df['status'].value_counts()
            cols = st.columns(min(len(status_counts), 6))
            for i, (status, count) in enumerate(status_counts.items()):
                cols[i % len(cols)].metric(status, count)

            st.dataframe(df, use_container_width=True, hide_index=True)
            if st.button("Export to CSV"):
                csv = df.to_csv(index=False)
                st.download_button("Download CSV", csv, "contacts.csv", "text/csv")
        else:
            st.info("No contacts yet. Upload leads first!")
    except Exception as e:
        st.error(f"Error loading contacts: {e}")


# ── Replies ───────────────────────────────────────────────────────────────────

def render_replies():
    st.markdown('<div class="main-header">Replies & Follow-ups</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Recent Replies")
        try:
            replies = st.session_state.db.client.table('replies').select(
                '*, emails_sent(recipient_email, subject, smtp_account)'
            ).order('replied_at', desc=True).limit(25).execute()
            if replies.data:
                for r in replies.data:
                    es = r.get('emails_sent') or {}
                    st.markdown(
                        f"**From:** {es.get('recipient_email', '?')} &nbsp;|&nbsp; "
                        f"**Re:** {r['reply_subject']} &nbsp;|&nbsp; "
                        f"**{(r.get('replied_at') or '')[:10]}**"
                    )
                    with st.expander("View reply"):
                        st.text(r.get('reply_body', '')[:800])
                    st.divider()
            else:
                st.info("No replies yet. Click 'Check All Inboxes' to scan.")
        except Exception as e:
            st.error(f"Error loading replies: {e}")

    with col2:
        st.subheader("Check for New Replies")
        accounts = Config.get_smtp_accounts()

        hours = st.slider("Look back (hours)", 1, 168, 24)

        if st.button("Check All Inboxes", type="primary"):
            with st.spinner(f"Scanning {len(accounts)} inbox(es) for replies..."):
                try:
                    new_replies = st.session_state.tracker.check_all_inboxes(since_hours=hours)
                    if new_replies:
                        st.success(f"Found {len(new_replies)} new reply/replies!")
                        for r in new_replies:
                            st.write(f"✓ **{r['from']}** → {r['subject']} *(inbox: {r.get('inbox_checked', '?')})*")
                    else:
                        st.info("No new replies found in any inbox.")
                except Exception as e:
                    st.error(f"IMAP error: {e}")

        st.markdown("---")
        st.subheader("Pending Follow-ups")
        try:
            followups = st.session_state.db.get_pending_followups()
            if followups:
                for fu in followups:
                    company = fu.get('contacts', {}).get('company_name', 'Unknown') if fu.get('contacts') else 'Unknown'
                    st.write(f"📅 {company} — Due: {(fu.get('scheduled_for') or '')[:10]}")
            else:
                st.info("No pending follow-ups.")
        except Exception:
            st.info("No follow-ups scheduled.")


# ── Email Templates ───────────────────────────────────────────────────────────

def render_template_manager():
    st.markdown('<div class="main-header">Email Templates</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Create, edit, and preview templates side by side with real contact data</div>', unsafe_allow_html=True)

    custom = _load_custom_templates()
    all_tpl = _all_templates()

    SENTINEL = "__new__"
    options = [SENTINEL] + list(all_tpl.keys())

    def fmt_opt(k):
        if k == SENTINEL:
            return "+ New Template"
        t = all_tpl[k]
        return f"{'[Built-in]' if t.get('_builtin') else '[Custom]'} {t['name']}"

    selected_key = st.selectbox("Select template", options, format_func=fmt_opt)
    is_new = selected_key == SENTINEL
    tpl_data = {} if is_new else all_tpl[selected_key]
    is_builtin = tpl_data.get('_builtin', False)

    st.markdown("---")
    col_editor, col_preview = st.columns(2)

    with col_editor:
        st.subheader("Editor" if not is_builtin else "Template (read-only)")

        if is_new:
            t_id = st.text_input("Template ID", placeholder="my_template_key",
                                  help="Unique key, no spaces", key="tpl_new_id")
        else:
            t_id = selected_key

        t_name = st.text_input("Name", value=tpl_data.get('name', ''),
                                disabled=is_builtin, key=f"tpl_name_{selected_key}")
        t_subject = st.text_input("Subject Line", value=tpl_data.get('subject', ''),
                                   disabled=is_builtin, key=f"tpl_subj_{selected_key}",
                                   help="Use {{company_name}}, {{contact_name}}, {{city}}, …")
        t_body = st.text_area("Email Body (HTML)", value=tpl_data.get('body', ''),
                               height=440, disabled=is_builtin, key=f"tpl_body_{selected_key}",
                               help="Full HTML. Use {{variable}} placeholders.")

        if is_new:
            if st.button("Save Template", type="primary"):
                tid = t_id.strip().replace(" ", "_")
                if not tid:
                    st.error("Template ID required.")
                elif tid in TEMPLATES or tid in custom:
                    st.error(f"ID '{tid}' already taken.")
                elif not t_name.strip() or not t_subject.strip() or not t_body.strip():
                    st.error("All fields are required.")
                else:
                    custom[tid] = {'name': t_name, 'subject': t_subject, 'body': t_body}
                    _save_custom_templates(custom)
                    st.success(f"Template '{t_name}' saved!")
                    st.rerun()
        elif not is_builtin:
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Save Changes", type="primary"):
                    custom[selected_key] = {'name': t_name, 'subject': t_subject, 'body': t_body}
                    _save_custom_templates(custom)
                    st.success("Saved!")
                    st.rerun()
            with c2:
                confirm = st.checkbox("Confirm delete")
                if st.button("Delete", disabled=not confirm):
                    del custom[selected_key]
                    _save_custom_templates(custom)
                    st.warning("Deleted.")
                    st.rerun()
        else:
            st.info("Built-in templates are read-only. Select '+ New Template' to create your own.")

        with st.expander("Available variables"):
            st.markdown("""
| Variable | Description |
|---|---|
| `{{company_name}}` | Company name |
| `{{contact_name}}` | Contact's name |
| `{{email}}` | Email address |
| `{{city}}` | City |
| `{{state}}` | State |
| `{{phone}}` | Phone |
| `{{services}}` | Services offered |
| `{{tracking_pixel}}` | Open-tracking pixel (auto-injected) |
""")

    with col_preview:
        st.subheader("Live Preview")
        dummy = {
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
            idx = st.selectbox("Preview with contact:", range(len(labels)),
                               format_func=lambda i: labels[i], key="tpl_preview_contact")
            preview_contact = contacts[idx]
        else:
            st.caption("No contacts in DB — using example contact")
            preview_contact = dummy

        if not t_subject and not t_body:
            st.info("Fill in the editor fields to see a preview.")
        else:
            try:
                rendered_subj = J2Template(t_subject).render(**preview_contact)
                rendered_body = J2Template(t_body).render(**preview_contact, tracking_pixel="")
                st.markdown(f"**To:** `{preview_contact.get('email', '')}`")
                st.markdown(f"**Subject:** {rendered_subj}")
                st.divider()
                st.components.v1.html(rendered_body, height=480, scrolling=True)
                with st.expander("Plain text"):
                    st.text(EmailTemplate(t_subject, t_body)._html_to_text(rendered_body))
                with st.expander("Contact data"):
                    st.json({k: v for k, v in preview_contact.items() if k != 'id'})
            except TemplateSyntaxError as e:
                st.error(f"Template syntax error: {e}")
            except Exception as e:
                st.error(f"Preview error: {e}")


# ── Email Accounts ────────────────────────────────────────────────────────────

def _test_smtp_login(host, port, user, password) -> tuple[bool, str]:
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP(host, int(port), timeout=10) as s:
            s.starttls(ctx)
            s.login(user, password)
        return True, "Connected successfully"
    except smtplib.SMTPAuthenticationError:
        return False, "Auth failed — wrong password or App Password not enabled"
    except Exception as e:
        return False, str(e)


def _append_account_to_env(email: str, password: str, slot_index: int):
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

    with tab1:
        accounts = Config.get_smtp_accounts()
        engine_stats = {}
        try:
            for acct in st.session_state.engine.get_sending_stats().get('accounts', []):
                engine_stats[acct['email']] = acct
        except Exception:
            pass

        if accounts:
            capacity = Config.PER_ACCOUNT_DAILY_LIMIT * len(accounts)
            st.info(f"**{len(accounts)} account(s)** — {capacity} emails/day total capacity")

            for i, acct in enumerate(accounts):
                live = engine_stats.get(acct.from_email, {})
                sent = live.get('sent_today', 0)
                limit = Config.PER_ACCOUNT_DAILY_LIMIT
                with st.expander(f"Account {i+1}: {acct.from_email} — {sent}/{limit} sent today"):
                    c1, c2, c3 = st.columns([2, 1, 1])
                    with c1:
                        st.write(f"**Host:** {acct.host}:{acct.port}")
                        st.write(f"**User:** {acct.user}")
                    with c2:
                        st.metric("Sent today", sent)
                        st.metric("Remaining", limit - sent)
                    with c3:
                        if st.button("Test SMTP", key=f"test_{i}"):
                            ok, msg = _test_smtp_login(acct.host, acct.port, acct.user, acct.password)
                            (st.success if ok else st.error)(msg)
                        if st.button("Test IMAP", key=f"imap_{i}"):
                            try:
                                import imaplib
                                m = imaplib.IMAP4_SSL('imap.gmail.com', 993)
                                m.login(acct.user, acct.password)
                                m.logout()
                                st.success("IMAP OK")
                            except Exception as e:
                                st.error(f"IMAP failed: {e}")
                    if sent > 0:
                        st.progress(sent / limit)
        else:
            st.warning("No accounts configured yet. Add one below.")

        st.markdown("---")
        st.subheader("Add a New Gmail Account")
        with st.form("add_account_form"):
            new_email = st.text_input("Gmail address", placeholder="yourname@gmail.com")
            new_password = st.text_input(
                "App Password (16 chars — Google Account → Security → App Passwords)",
                type="password"
            )
            submitted = st.form_submit_button("Test & Add Account")

        if submitted:
            if not new_email or not new_password:
                st.error("Fill in both fields.")
            elif any(a.from_email == new_email for a in accounts):
                st.warning(f"{new_email} is already configured.")
            elif len(accounts) >= 10:
                st.error("Maximum 10 accounts.")
            else:
                with st.spinner("Testing..."):
                    ok, msg = _test_smtp_login("smtp.gmail.com", 587, new_email, new_password)
                if ok:
                    slot = len(accounts)
                    _append_account_to_env(new_email, new_password, slot)
                    st.session_state.engine.smtp_accounts = Config.get_smtp_accounts()
                    st.session_state.engine._account_counters = {
                        i: {'sent_today': 0, 'sent_this_hour': 0,
                            'hour_start': datetime.now(), 'day_start': datetime.now()}
                        for i in range(len(st.session_state.engine.smtp_accounts))
                    }
                    st.success(f"Account {new_email} added! Capacity: {Config.PER_ACCOUNT_DAILY_LIMIT * len(Config.get_smtp_accounts())} emails/day")
                    st.rerun()
                else:
                    st.error(f"Connection failed: {msg}")
                    st.info("Enable 2-Step Verification, then generate an App Password (not your Gmail password).")

        st.info("⚠️ On Streamlit Cloud, accounts added here persist only until the app restarts. Add them permanently via App Settings → Secrets.")

    with tab2:
        st.subheader("Preview Email with a Real Contact")
        try:
            contacts = st.session_state.db.get_contacts()
        except Exception:
            contacts = []

        if not contacts:
            st.warning("No contacts in database yet.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                labels = [f"{c.get('company_name', 'Unknown')} — {c.get('email', '')}" for c in contacts[:50]]
                idx = st.selectbox("Contact", range(len(labels)), format_func=lambda i: labels[i])
                contact = contacts[idx]
            with c2:
                all_tpl = _all_templates()
                tk = st.selectbox("Template", list(all_tpl.keys()),
                                   format_func=lambda k: f"{'[Built-in] ' if all_tpl[k].get('_builtin') else '[Custom] '}{all_tpl[k]['name']}")

            template = _get_any_template(tk)
            rendered = template.render(contact, "preview-000", "")

            st.markdown("---")
            st.markdown(f"**To:** {contact.get('email', '')}")
            st.markdown(f"**Subject:** {rendered['subject']}")
            st.components.v1.html(rendered['body_html'], height=520, scrolling=True)
            with st.expander("Plain text"):
                st.text(rendered['body_text'])
            with st.expander("Contact data"):
                st.json({k: v for k, v in contact.items() if k != 'id'})


# ── Settings ──────────────────────────────────────────────────────────────────

def render_settings():
    st.markdown('<div class="main-header">Settings</div>', unsafe_allow_html=True)

    st.subheader("SMTP Accounts & Daily Quota")
    accounts = Config.get_smtp_accounts()
    if accounts:
        engine_stats = {}
        try:
            stats = st.session_state.engine.get_sending_stats()
            for acct in stats.get('accounts', []):
                engine_stats[acct['email']] = acct
        except Exception:
            pass

        capacity = Config.PER_ACCOUNT_DAILY_LIMIT * len(accounts)
        st.info(f"{len(accounts)} account(s) — {capacity} emails/day ({Config.PER_ACCOUNT_DAILY_LIMIT}/account)")

        for i, acct in enumerate(accounts):
            live = engine_stats.get(acct.from_email, {})
            sent = live.get('sent_today', 0)
            limit = Config.PER_ACCOUNT_DAILY_LIMIT
            with st.expander(f"Account {i+1}: {acct.from_email} — {sent}/{limit}"):
                c1, c2 = st.columns(2)
                with c1:
                    st.write(f"**Host:** {acct.host}:{acct.port}  **User:** {acct.user}")
                with c2:
                    st.metric("Sent today", sent)
                    st.metric("Remaining", limit - sent)
                if sent > 0:
                    st.progress(sent / limit)
    else:
        st.warning("No SMTP accounts configured.")

    st.markdown("---")
    st.subheader("Tracking Configuration")
    st.write(f"**TRACKING_DOMAIN:** `{Config.TRACKING_DOMAIN}`")
    if 'localhost' in (Config.TRACKING_DOMAIN or ''):
        st.warning("Open tracking is pointed at localhost — it won't work on Streamlit Cloud. Deploy the tracking server separately and update TRACKING_DOMAIN in Secrets.")
    else:
        st.success("Tracking domain configured — open tracking is active.")

    st.markdown("---")
    st.subheader("Supabase")
    st.write(f"**URL:** `{Config.SUPABASE_URL}`")

    st.markdown("---")
    st.subheader("Database Setup")
    if st.button("Show SQL Setup Script"):
        st.code(st.session_state.db.create_contacts_table(), language='sql')
        st.info("Run this in Supabase → SQL Editor to create all tables.")

    st.markdown("---")
    st.subheader("Anti-Spam Config")
    st.json(ANTI_SPAM_CONFIG)


# ── Main ──────────────────────────────────────────────────────────────────────

page = render_sidebar()

if page == "Dashboard":
    render_dashboard()
elif page == "System Flow":
    render_system_flow()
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
