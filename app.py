import os
import sqlite3
import smtplib
from datetime import date, datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from apscheduler.schedulers.background import BackgroundScheduler

# ==========================================================
# GMAIL AYARLARI (Render -> Environment bölməsindən oxunur)
# ==========================================================
GMAIL_USER = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")

DB_NAME = "letters.db"
app = Flask(__name__, static_folder=".")
CORS(app)


# ==========================================================
# VERİLƏNLƏR BAZASI (SQLite)
# ==========================================================
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS letters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            open_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            sent INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


# ==========================================================
# GMAIL GÖNDƏRMƏ FUNKSİYASI
# ==========================================================
def send_gmail(to_email, to_name, title, body, created_at, open_date):
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        raise ValueError("GMAIL_USER və ya GMAIL_APP_PASSWORD təyin edilməyib!")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Time Capsule Opened: {title}"
    msg["From"] = f"Time Capsule <{GMAIL_USER}>"
    msg["To"] = to_email

    text_content = (
        f"Salam {to_name},\n\n"
        f"{created_at} tarixində yazdığınız məktubun açılma vaxtı ({open_date}) çatdı:\n\n"
        f"---\n{body}\n---"
    )

    html_content = f"""
    <div style="font-family: Georgia, serif; max-width: 600px; margin: auto; padding: 24px; background: #fffdf9; border: 1px solid #e4ded3; border-radius: 12px;">
      <h2 style="color: #2c4a3e; margin-top: 0;">{title}</h2>
      <p style="color: #656d68; font-size: 13px;">
        <strong>{to_name}</strong> &bull; Yazılma tarixi: {created_at} &bull; Açılma tarixi: {open_date}
      </p>
      <div style="background: #faf7f0; border-left: 3px solid #b88b4a; padding: 18px; margin: 20px 0; white-space: pre-wrap; line-height: 1.7; font-size: 16px;">
        {body}
      </div>
      <p style="color: #656d68; font-size: 12px; margin-bottom: 0;">
        Bu məktub TimeCapsule sistemi tərəfindən avtomatik göndərilmişdir.
      </p>
    </div>
    """

    msg.attach(MIMEText(text_content, "plain", "utf-8"))
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, to_email, msg.as_string())


# ==========================================================
# ARXA PLAN YOXLAYICISI
# ==========================================================
def check_and_send_due_letters():
    today_str = date.today().isoformat()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT id, name, email, title, body, created_at, open_date FROM letters WHERE open_date <= ? AND sent = 0",
        (today_str,)
    )
    due_letters = cursor.fetchall()

    for letter_id, name, email, title, body, created_at, open_date in due_letters:
        try:
            send_gmail(email, name, title, body, created_at, open_date)
            cursor.execute("UPDATE letters SET sent = 1 WHERE id = ?", (letter_id,))
            conn.commit()
            print(f"[{datetime.now()}] Məktub göndərildi: {email} (ID: {letter_id})")
        except Exception as e:
            print(f"[{datetime.now()}] Xəta baş verdi (ID: {letter_id}): {e}")

    conn.close()


# ==========================================================
# API ENDPOINT-LƏR
# ==========================================================
@app.route("/")
def serve_index():
    return send_from_directory(".", "index.html")


@app.route("/api/letters", methods=["POST"])
def create_letter():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    email = data.get("email", "").strip()
    title = data.get("title", "").strip()
    body = data.get("body", "").strip()
    open_date = data.get("openDate", "").strip()
    created_at = date.today().isoformat()

    if not all([name, email, title, body, open_date]):
        return jsonify({"error": "Bütün xanaları doldurun."}), 400

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO letters (name, email, title, body, open_date, created_at, sent)
        VALUES (?, ?, ?, ?, ?, ?, 0)
        """,
        (name, email, title, body, open_date, created_at)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()

    if open_date <= created_at:
        check_and_send_due_letters()

    return jsonify({"id": new_id, "message": "Məktub serverdə möhürləndi."}), 201


@app.route("/api/letters", methods=["GET"])
def list_letters():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, email, title, open_date, created_at, sent FROM letters ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()

    letters = [
        {
            "id": r[0],
            "name": r[1],
            "email": r[2],
            "title": r[3],
            "openDate": r[4],
            "createdAt": r[5],
            "sent": bool(r[6])
        }
        for r in rows
    ]
    return jsonify(letters)


# Gunicorn ilə işə düşəndə də baza və scheduler işləsin:
init_db()
scheduler = BackgroundScheduler()
scheduler.add_job(func=check_and_send_due_letters, trigger="interval", minutes=1)
scheduler.start()

if __name__ == "__main__":
    print("Server işə düşdü: http://127.0.0.1:5000")
    try:
        app.run(debug=False, host="0.0.0.0", port=5000)
    finally:
        scheduler.shutdown()
