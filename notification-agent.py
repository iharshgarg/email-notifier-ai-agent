import imaplib
import smtplib
import email
import json
import time
from email.mime.text import MIMEText
from google import genai
from config import (
    API_KEY,
    EMAIL_PASSWORD,
    EMAIL_ADDRESS,
    SALES_EMAIL,
    TECH_EMAIL,
)

# ================= CONFIG =================
IMAP_SERVER = "imap.gmail.com"
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587

MODEL = "models/gemini-flash-latest"

POLL_INTERVAL_SECONDS = 3  # ⏱️ check every 3 seconds
# =========================================

client = genai.Client(api_key=API_KEY)


# ================= GEMINI ANALYSIS + WRITING =================
def analyze_and_compose_email(subject: str, body: str) -> dict | None:
    prompt = f"""
You are a helpful, professional human assistant working inside a company.

TASK:
1. Read and understand the customer's email
2. Decide whether it should go to SALES or TECHNICAL team
3. Determine urgency: low, medium, or high
4. Write a short, clear internal email in YOUR OWN WORDS
5. Explain what the customer wants in a natural, human way
6. Add helpful tips or context that could help the team respond better

IMPORTANT RULES:
- Do NOT include the customer's email ID in the subject
- Do NOT repeat customer identifiers unnecessarily
- Assume the team will see the customer email separately

STYLE:
- Friendly
- Professional
- Natural (not robotic)
- Concise but informative

STRICT OUTPUT RULES:
- Return ONLY valid JSON
- No markdown
- No explanation
- No extra text

JSON FORMAT:
{{
  "category": "sales | technical",
  "urgency": "low | medium | high",
  "subject": "Short, helpful subject line (no email IDs)",
  "body": "Well-written internal email body"
}}

CUSTOMER EMAIL SUBJECT:
{subject}

CUSTOMER EMAIL BODY:
{body}
"""

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
    )

    raw = response.text.strip()

    if raw.startswith("```"):
        raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        return json.loads(raw)
    except Exception:
        print("❌ Failed to parse Gemini response")
        print(raw)
        return None


# ================= EMAIL SENDER =================
def send_notification(
    to_email: str,
    subject: str,
    body: str,
    customer_email: str,
    urgency: str,
):
    final_subject = f"{subject} [{urgency.upper()}]"

    final_body = f"""{body}

Customer Email: {customer_email}
"""

    msg = MIMEText(final_body)
    msg["Subject"] = final_subject
    msg["From"] = EMAIL_ADDRESS
    msg["To"] = to_email
    msg["Reply-To"] = customer_email

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
        server.send_message(msg)


# ================= PROCESS INBOX ONCE =================
def process_inbox_once():
    mail = imaplib.IMAP4_SSL(IMAP_SERVER)
    mail.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
    mail.select("inbox")

    status, messages = mail.search(None, "UNSEEN")
    email_ids = messages[0].split()

    if not email_ids:
        mail.logout()
        return  # 🔇 stay silent when no emails

    print(f"📬 {len(email_ids)} new email(s) found")

    for e_id in email_ids:
        _, msg_data = mail.fetch(e_id, "(RFC822)")
        raw_email = msg_data[0][1]
        msg = email.message_from_bytes(raw_email)

        subject = msg.get("Subject", "")
        from_header = msg.get("From", "")
        customer_email = email.utils.parseaddr(from_header)[1]

        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body += part.get_payload(decode=True).decode(errors="ignore")
        else:
            body = msg.get_payload(decode=True).decode(errors="ignore")

        print("🧠 Processing email from:", customer_email)

        result = analyze_and_compose_email(subject, body)

        if not result:
            print("⚠️ Skipping email due to LLM failure")
            continue

        category = result.get("category")
        urgency = result.get("urgency", "medium")
        new_subject = result.get("subject")
        new_body = result.get("body")

        print(f"➡️ Routed to {category.upper()} | Urgency: {urgency.upper()}")

        if category == "sales":
            send_notification(
                SALES_EMAIL,
                new_subject,
                new_body,
                customer_email,
                urgency,
            )
        else:
            send_notification(
                TECH_EMAIL,
                new_subject,
                new_body,
                customer_email,
                urgency,
            )

        mail.store(e_id, "+FLAGS", "\\Seen")

    mail.logout()


# ================= MAIN LOOP =================
def run_agent_forever():
    print("🤖 AI Email Agent running (polling every 3s)...")

    while True:
        try:
            process_inbox_once()
        except Exception as e:
            print("🔥 Agent error:", e)

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    run_agent_forever()
