"""
Flask Tracking Server
Handles: Email open tracking pixel, unsubscribe, webhook for bounces
"""
from flask import Flask, request, Response, redirect
from database import SupabaseDB
from config import Config
import base64
import uuid

app = Flask(__name__)
db = SupabaseDB()

@app.route('/track/open/<email_id>')
def track_open(email_id):
    """Tracking pixel - logs when email is opened"""
    ip = request.remote_addr
    user_agent = request.headers.get('User-Agent', '')

    db.log_open(email_id, ip, user_agent)

    # Return 1x1 transparent GIF
    gif = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
    return Response(gif, mimetype='image/gif')

@app.route('/unsubscribe/<email_id>')
def unsubscribe(email_id):
    """Handle unsubscribe requests"""
    # Get the email record
    email_record = db.client.table('emails_sent').select('*, contacts(*)').eq('id', email_id).execute()

    if email_record.data:
        contact_id = email_record.data[0]['contact_id']
        db.update_contact_status(contact_id, 'Unsubscribed')

        return """
        <html><body style="font-family: Arial; text-align: center; padding: 50px;">
        <h2>You've been unsubscribed</h2>
        <p>You will no longer receive emails from SepticFlow Pro.</p>
        <p>If this was a mistake, please contact us.</p>
        </body></html>
        """

    return "Invalid unsubscribe link", 404

@app.route('/webhook/bounce', methods=['POST'])
def webhook_bounce():
    """Handle bounce webhooks from SendGrid/Mailgun"""
    data = request.get_json()

    if data:
        email = data.get('email', '')
        bounce_type = data.get('event', 'bounce')
        reason = data.get('reason', '')

        db.log_bounce(email, bounce_type, reason)

    return '', 200

@app.route('/health')
def health():
    return {'status': 'ok', 'service': 'SepticFlow Tracking Server'}

def run_server():
    app.run(host='0.0.0.0', port=5000, debug=False)

if __name__ == '__main__':
    run_server()
