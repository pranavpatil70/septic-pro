"""
Email Template System with Anti-Spam Personalization
Generates unique emails for each recipient to avoid spam filters
"""
from jinja2 import Template
import random
from typing import Dict

class EmailTemplate:
    def __init__(self, subject_template: str, body_template: str):
        self.subject_template = subject_template
        self.body_template = body_template

        # Anti-spam: Multiple subject line variations
        self.subject_variations = [
            "{{company_name}} - I built something for septic companies",
            "Quick question about {{company_name}}",
            "15-min demo for {{company_name}}?",
            "{{company_name}} - Save 10+ hours/week",
            "Are you still using paper routes at {{company_name}}?",
        ]

    def render(self, contact: Dict, campaign_id: str, tracking_pixel_url: str = "") -> Dict:
        """Render personalized email with anti-spam variations"""

        # Select random subject variation
        subject_raw = random.choice(self.subject_variations)
        subject_template = Template(subject_raw)
        subject = subject_template.render(**contact)

        # Add slight randomization to avoid identical subjects
        if random.random() > 0.5:
            subject = subject.replace("?", " - quick question")

        # Render body
        body_template = Template(self.body_template)
        body_html = body_template.render(
            **contact,
            tracking_pixel=tracking_pixel_url,
            unsubscribe_link=f"{{unsubscribe_url}}"
        )

        # Generate plain text version (anti-spam best practice)
        body_text = self._html_to_text(body_html)

        return {
            'subject': subject,
            'body_html': body_html,
            'body_text': body_text
        }

    def _html_to_text(self, html: str) -> str:
        """Convert HTML to plain text"""
        import re
        text = re.sub('<br\s*/?>', '\n', html)
        text = re.sub('<p\s*/?>', '\n\n', text)
        text = re.sub('<[^>]+>', '', text)
        text = re.sub('\n{3,}', '\n\n', text)
        return text.strip()

# Pre-built templates
TEMPLATES = {
    'direct_value': {
        'name': 'Direct Value Proposition',
        'subject': '{{company_name}} - I built something for septic companies',
        'body': """
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
        <p>Hi {{contact_name or 'there'}},</p>

        <p>I came across <strong>{{company_name}}</strong> while researching septic service businesses in {{city}}. 
        I noticed you're in the septic pumping business - a field I deeply respect because it's essential, 
        high-ticket work that keeps communities running.</p>

        <p>I also know it's a business where owners often spend their evenings doing paperwork instead of being home with family.</p>

        <p>So I built something specifically for septic companies like yours:</p>

        <h3 style="color: #2c5282;">SepticFlow Pro - Management Software Built for Septic Companies</h3>

        <ul>
        <li><strong>Route Optimization</strong> - Stop driving in circles. Save $18+/day in fuel</li>
        <li><strong>Automated Scheduling</strong> - Never double-book or miss a customer again</li>
        <li><strong>Customer Reminders</strong> - Auto-emails 30 days before pumping is due (recurring revenue!)</li>
        <li><strong>EPA Compliance Tracking</strong> - Waste manifests, driver certs, vehicle inspections</li>
        <li><strong>Mobile Field App</strong> - Your techs check off jobs, take photos, get signatures on-site</li>
        <li><strong>One-Click Invoicing</strong> - Generate and send invoices in 30 seconds</li>
        </ul>

        <p>I made a quick demo just for septic businesses. You can see screenshots here: 
        <a href="https://yourdomain.com/demo" style="color: #2c5282;">View Demo Screenshots</a></p>

        <p><strong>The best part?</strong> No complex setup. No 6-month onboarding. You can be up and running in under an hour.</p>

        <p>I'd love to show you a 10-minute demo over Zoom next week. Would <strong>Tuesday or Thursday</strong> work for you?</p>

        <p>Best,<br>
        [Your Name]<br>
        [Your Phone]</p>

        <p style="font-size: 12px; color: #666;">
        P.S. - I built this after talking to 12 septic company owners who all said the same thing: 
        "I know I need software, but everything out there is built for HVAC/plumbers, not for us." 
        So I built it specifically for septic.
        </p>

        <img src="{{tracking_pixel}}" width="1" height="1" alt="" />
        </body>
        </html>
        """
    },

    'pain_agitation': {
        'name': 'Pain-Agitation-Solution',
        'subject': 'Are you still using paper routes for {{company_name}}?',
        'body': """
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
        <p>Hi {{contact_name or 'there'}},</p>

        <p>Quick question: How much time does your team spend every week on:</p>

        <ul>
        <li>Figuring out which customer is due for pumping?</li>
        <li>Driving back and forth across town because routes weren't optimized?</li>
        <li>Chasing down unpaid invoices from 3 months ago?</li>
        <li>Manually writing waste manifest logs for EPA compliance?</li>
        </ul>

        <p>If you're like most septic companies I talk to, the answer is: <em>"Too much."</em></p>

        <p>I built <strong>SepticFlow Pro</strong> to fix exactly these problems.</p>

        <p>It's not another generic CRM. It's built specifically for septic tank pumping and portable toilet rental businesses.</p>

        <p>See the full feature demo here: <a href="https://yourdomain.com/demo">View Demo</a></p>

        <p>Want to see if it's a fit for <strong>{{company_name}}</strong>? I can give you a quick 15-minute walkthrough this week. No pressure, no sales pitch - just a demo.</p>

        <p>What day works best?</p>

        <p>[Your Name]</p>

        <img src="{{tracking_pixel}}" width="1" height="1" alt="" />
        </body>
        </html>
        """
    },

    'short_direct': {
        'name': 'Short & Direct',
        'subject': '15-min demo of septic-specific software?',
        'body': """
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
        <p>Hi {{contact_name or 'there'}},</p>

        <p>I built a management tool specifically for septic companies after noticing most software is made for HVAC/plumbers, not for your industry.</p>

        <p>It handles route optimization, automated customer reminders, EPA compliance tracking, and mobile field checklists.</p>

        <p>Screenshots: <a href="https://yourdomain.com/demo">View Demo</a></p>

        <p>Worth a 15-min demo this week?</p>

        <p>[Your Name]<br>[Phone]</p>

        <img src="{{tracking_pixel}}" width="1" height="1" alt="" />
        </body>
        </html>
        """
    },

    'follow_up': {
        'name': 'Follow-Up Email',
        'subject': 'Re: {{company_name}} - One more thing',
        'body': """
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
        <p>Hi {{contact_name or 'there'}},</p>

        <p>Wanted to follow up on my email about SepticFlow Pro.</p>

        <p>I know you're busy running {{company_name}}, so I'll keep this short:</p>

        <p>I just added a new feature that auto-calculates the optimal pumping schedule based on tank size and household occupancy - basically predicting when each customer will need you next, so you can book them before they call a competitor.</p>

        <p>Happy to show you how it works in a quick 10-minute call.</p>

        <p>If now's not the right time, totally understand. Just reply "not now" and I'll circle back in a few months.</p>

        <p>Best,<br>[Your Name]</p>

        <img src="{{tracking_pixel}}" width="1" height="1" alt="" />
        </body>
        </html>
        """
    }
}

def get_template(template_key: str) -> EmailTemplate:
    t = TEMPLATES.get(template_key, TEMPLATES['direct_value'])
    return EmailTemplate(t['subject'], t['body'])
