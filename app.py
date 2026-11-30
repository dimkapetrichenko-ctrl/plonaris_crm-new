import os
import json
import base64
import psycopg2
from psycopg2.extras import DictCursor
from flask import Flask, render_template, request, redirect, url_for, session, send_file, jsonify, flash
from datetime import datetime, timedelta
import pandas as pd
import io
import smtplib
import imaplib
import email
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from email.header import Header, decode_header
from email.utils import formataddr, formatdate, make_msgid
import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader
import re
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)

app.secret_key = os.environ.get('SECRET_KEY', 'plonaris-crm-secret-key-2026')

CRM_USERNAME = os.environ.get('CRM_USERNAME', 'admin')
CRM_PASSWORD = os.environ.get('CRM_PASSWORD', 'Plonaris2026')

DATABASE_URL = os.environ.get('DATABASE_URL')
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')

MAIL_SERVER = (os.environ.get('MAIL_SERVER') or 'mail-serwer444597.lh.pl').strip()
try:
    MAIL_PORT = int((os.environ.get('MAIL_PORT') or '465').strip())
except ValueError:
    MAIL_PORT = 465
MAIL_USERNAME = (os.environ.get('MAIL_USERNAME') or 'biuro@plonaris.pl').strip()
MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD') or ''
MAIL_SENDER_NAME = (os.environ.get('MAIL_SENDER_NAME') or 'PLONARIS Sp. z o.o.').strip()
MAIL_GATEWAY_URL = (os.environ.get('MAIL_GATEWAY_URL') or '').strip()
MAIL_GATEWAY_TOKEN = (os.environ.get('MAIL_GATEWAY_TOKEN') or '').strip()


def get_db_connection():
    conn = psycopg2.connect(DATABASE_URL, sslmode='require')
    return conn


def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


def decode_email_body(msg):
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition"))
            if content_type == "text/plain" and "attachment" not in content_disposition:
                charset = part.get_content_charset() or 'utf-8'
                try:
                    payload = part.get_payload(decode=True)
                    body = payload.decode(charset, errors='ignore')
                    break
                except Exception:
                    pass
    else:
        charset = msg.get_content_charset() or 'utf-8'
        try:
            payload = msg.get_payload(decode=True)
            body = payload.decode(charset, errors='ignore')
        except Exception:
            body = "[Помилка декодування тексту листа]"

    return body.strip()


def send_email_notification(to_email, subject, body_text, attachments=None):
    if not MAIL_SERVER or not MAIL_USERNAME or not MAIL_PASSWORD:
        print("⚠️ Налаштування пошти відсутні!")
        return False, "Не задано MAIL_SERVER, MAIL_USERNAME або MAIL_PASSWORD в Environment Variables."

    try:
        html_content = f"""
        <html>
        <body style="font-family: 'Aptos', Calibri, Arial, sans-serif; color: #1e293b; line-height: 1.6;">
            <div style="font-size: 15px; margin-bottom: 25px;">
                {body_text}
            </div>
            <hr style="border: none; border-top: 1px solid #d3e2d8; margin-top: 30px; margin-bottom: 20px;">
            <table border="0" cellpadding="0" cellspacing="0" style="color: #1e293b;">
                <tr>
                    <td style="vertical-align: top; border-left: 3px solid #2D7F35; padding-left: 15px; font-size: 15px;">
                        <span style="color: #64748b; font-style: italic;">Z poważaniem / Pozdrawiamy</span><br><br>
                        <strong style="font-size: 18px; color: #2D7F35;">PLONARIS Sp. z o.o.</strong><br>
                        <span style="color: #475569; font-weight: 500;">Dział Obsługi Klienta & Sprzedaży</span><br>
                        📧 <a href="mailto:{MAIL_USERNAME}" style="color: #2D7F35; text-decoration: none;">{MAIL_USERNAME}</a>
                    </td>
                </tr>
            </table>
        </body>
        </html>
        """

        msg = MIMEMultipart()
        domain = MAIL_USERNAME.split('@')[-1] if '@' in MAIL_USERNAME else 'plonaris.pl'
        msg['Subject'] = Header(subject, 'utf-8')
        msg['From'] = formataddr((str(Header(MAIL_SENDER_NAME, 'utf-8')), MAIL_USERNAME))
        msg['To'] = to_email
        msg['Reply-To'] = MAIL_USERNAME
        msg['Date'] = formatdate(localtime=True)
        msg['Message-ID'] = make_msgid(domain=domain)

        msg.attach(MIMEText(html_content, 'html', 'utf-8'))

        if attachments:
            for file in attachments:
                if file and file.filename:
                    part = MIMEBase('application', 'octet-stream')
                    part.set_payload(file.read())
                    encoders.encode_base64(part)
                    part.add_header('Content-Disposition', 'attachment', filename=('utf-8', '', file.filename))
                    msg.attach(part)

        # Відправка через HTTPS PHP-шлюз на LH.pl (обхід блокування SMTP-портів на Render Free)
        if MAIL_GATEWAY_URL:
            if not MAIL_GATEWAY_TOKEN:
                return False, "Не задано MAIL_GATEWAY_TOKEN в Environment Variables."

            raw_b64 = base64.b64encode(msg.as_bytes()).decode('ascii')
            payload = {
                'token': MAIL_GATEWAY_TOKEN,
                'smtp_host': MAIL_SERVER,
                'smtp_port': MAIL_PORT,
                'smtp_user': MAIL_USERNAME,
                'smtp_pass': MAIL_PASSWORD,
                'to': to_email,
                'raw_message_b64': raw_b64
            }
            resp = requests.post(
                MAIL_GATEWAY_URL,
                json=payload,
                headers={'User-Agent': 'PlonarisCRM/1.0'},
                timeout=20
            )
            try:
                data = resp.json()
            except Exception:
                return False, f"Шлюз повернув HTTP {resp.status_code}: {resp.text[:200]}"

            if resp.status_code == 200 and data.get('success'):
                return True, None
            return False, data.get('error') or f"Помилка шлюзу (HTTP {resp.status_code})"

        # Прямий SMTP (для локального запуску або платного Render)
        if MAIL_PORT == 465:
            server = smtplib.SMTP_SSL(MAIL_SERVER, MAIL_PORT, timeout=12)
        else:
            server = smtplib.SMTP(MAIL_SERVER, MAIL_PORT, timeout=12)
            server.ehlo()
            server.starttls()
            server.ehlo()

        server.login(MAIL_USERNAME, MAIL_PASSWORD)
        server.sendmail(MAIL_USERNAME, [to_email], msg.as_string())
        server.quit()
        return True, None
    except Exception as e:
        print(f"❌ Помилка відправки пошти: {str(e)}")
        return False, str(e)


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clients (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            nip TEXT,
            country TEXT,
            address TEXT,
            contact_person TEXT,
            position TEXT,
            phone TEXT,
            email TEXT,
            website TEXT,
            buyer_type TEXT,
            brands TEXT,
            contact_person_2 TEXT,
            position_2 TEXT,
            phone_2 TEXT,
            email_2 TEXT,
            interest_level TEXT,
            next_event_date TEXT,
            next_event_type TEXT,
            mayer_reg TEXT,
            whatsapp_1 TEXT,
            whatsapp_2 TEXT,
            is_active BOOLEAN DEFAULT TRUE,
            deactivation_reason TEXT,
            deal_stage TEXT DEFAULT 'none',
            aftermarket_companies TEXT
        )
    ''')

    cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name='clients'")
    existing_columns = [row[0] for row in cursor.fetchall()]

    new_fields = {
        'nip': 'TEXT',
        'website': 'TEXT', 'buyer_type': 'TEXT', 'brands': 'TEXT', 'position': 'TEXT',
        'contact_person_2': 'TEXT', 'position_2': 'TEXT', 'phone_2': 'TEXT', 'email_2': 'TEXT',
        'interest_level': 'TEXT', 'next_event_date': 'TEXT', 'next_event_type': 'TEXT', 'mayer_reg': 'TEXT',
        'whatsapp_1': 'TEXT', 'whatsapp_2': 'TEXT', 'is_active': 'BOOLEAN DEFAULT TRUE', 'deactivation_reason': 'TEXT',
        'deal_stage': "TEXT DEFAULT 'none'",
        'aftermarket_companies': 'TEXT'
    }

    for field, f_type in new_fields.items():
        if field not in existing_columns:
            cursor.execute(f"ALTER TABLE clients ADD COLUMN {field} {f_type};")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS negotiations (
            id SERIAL PRIMARY KEY,
            client_id INTEGER,
            date TEXT,
            result TEXT,
            author TEXT,
            FOREIGN KEY (client_id) REFERENCES clients (id) ON DELETE CASCADE
        )
    ''')

    cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name='negotiations'")
    existing_neg_columns = [row[0] for row in cursor.fetchall()]
    if 'author' not in existing_neg_columns:
        cursor.execute("ALTER TABLE negotiations ADD COLUMN author TEXT DEFAULT 'Продажі';")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tasks (
            id SERIAL PRIMARY KEY,
            text TEXT NOT NULL,
            deadline TEXT,
            author TEXT DEFAULT 'Продажі',
            status TEXT DEFAULT 'in_progress'
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sales_plans (
            id SERIAL PRIMARY KEY,
            client_id INTEGER NOT NULL,
            planned_amount NUMERIC(12, 2) DEFAULT 0,
            month_name TEXT,
            actual_amount NUMERIC(12, 2) DEFAULT 0,
            payment_date TEXT,
            FOREIGN KEY (client_id) REFERENCES clients (id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS lost_demand (
            id SERIAL PRIMARY KEY,
            client_id INTEGER,
            article TEXT NOT NULL,
            title TEXT,
            quantity INTEGER DEFAULT 1,
            status TEXT DEFAULT 'lost',
            note TEXT,
            created_at TEXT,
            FOREIGN KEY (client_id) REFERENCES clients (id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS notebook_pages (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            content TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_messages (
            id SERIAL PRIMARY KEY,
            author TEXT NOT NULL,
            message TEXT,
            file_name TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    conn.commit()
    cursor.close()
    conn.close()


if DATABASE_URL:
    init_db()


@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == CRM_USERNAME and password == CRM_PASSWORD:
            session['logged_in'] = True
            return redirect(url_for('index'))
        else:
            error = 'Невірний логін або пароль'
    return render_template('login.html', error=error)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/')
@login_required
def index():
    search_query = request.args.get('search', '').strip()
    interest_filter = request.args.get('interest', '').strip()
    country_filter = request.args.get('country', '').strip()
    finance_month_filter = request.args.get('finance_month', '').strip()
    status_view = request.args.get('status_view', 'active').strip()

    conn = get_db_connection()

    with conn.cursor() as fix_cursor:
        fix_cursor.execute("""
            UPDATE clients 
            SET country = CASE 
                WHEN LOWER(country) IN ('польша', 'polska', 'poland') THEN 'Польща'
                WHEN LOWER(country) IN ('украина', 'ukraine') THEN 'Україна'
                WHEN LOWER(country) IN ('германия', 'deutschland', 'germany') THEN 'Німеччина'
                WHEN LOWER(country) IN ('словакия', 'slovakia', 'słowacja') THEN 'Словаччина'
                WHEN LOWER(country) IN ('чехия', 'czechia', 'czech republic') THEN 'Чехія'
                WHEN LOWER(country) IN ('австрия', 'austria', 'австрія') THEN 'Австрія'
                WHEN LOWER(country) IN ('турция', 'turkey', 'türkiye', 'туреччина') THEN 'Туреччина'
                WHEN LOWER(country) IN ('испания', 'spain', 'españa', 'іспанія') THEN 'Іспанія'
                WHEN LOWER(country) IN ('франция', 'france', 'франція') THEN 'Франція'
                WHEN LOWER(country) IN ('аргентина', 'argentina') THEN 'Аргентина'
                WHEN LOWER(country) IN ('китай', 'china') THEN 'Китай'
                ELSE country 
            END
            WHERE country IS NOT NULL AND country != '';
        """)
        conn.commit()

    country_cursor = conn.cursor()
    country_cursor.execute("SELECT DISTINCT country FROM clients WHERE country IS NOT NULL AND country != '' ORDER BY country ASC")
    countries = [row[0] for row in country_cursor.fetchall()]
    country_cursor.close()

    stats_cursor = conn.cursor()
    stats_cursor.execute("SELECT COUNT(*) FROM clients WHERE is_active IS NOT FALSE")
    total_clients = stats_cursor.fetchone()[0]

    stats_cursor.execute("SELECT interest_level, COUNT(*) FROM clients WHERE is_active IS NOT FALSE GROUP BY interest_level")
    raw_interest = stats_cursor.fetchall()

    interest_stats = {'не опрацьовано': 0, 'немає зацікавленості': 0, 'середня зацікавленість': 0, 'зацікавленість': 0}
    for row in raw_interest:
        status = row[0] if row[0] else 'не опрацьовано'
        if status in interest_stats:
            interest_stats[status] = row[1]

    stats_cursor.execute("SELECT country, COUNT(*) FROM clients WHERE country IS NOT NULL AND country != '' AND is_active IS NOT FALSE GROUP BY country ORDER BY COUNT(*) DESC")
    country_stats = stats_cursor.fetchall()

    stats_cursor.execute("SELECT buyer_type, COUNT(*) FROM clients WHERE buyer_type IS NOT NULL AND buyer_type != 'не вказано' AND buyer_type != '' AND is_active IS NOT FALSE GROUP BY buyer_type ORDER BY COUNT(*) DESC")
    buyer_type_stats = stats_cursor.fetchall()
    stats_cursor.close()

    dict_cursor = conn.cursor(cursor_factory=DictCursor)
    finance_sql = """
        SELECT sp.id, sp.client_id, sp.planned_amount, sp.month_name, sp.actual_amount, sp.payment_date,
               c.name as client_name, c.country as client_country
        FROM sales_plans sp
        JOIN clients c ON sp.client_id = c.id
    """
    finance_params = []
    if finance_month_filter:
        finance_sql += " WHERE sp.month_name = %s"
        finance_params.append(finance_month_filter)

    finance_sql += " ORDER BY sp.id DESC"
    dict_cursor.execute(finance_sql, finance_params)
    finance_rows = dict_cursor.fetchall()

    total_planned = 0
    total_actual = 0
    finance_plans = []
    for row in finance_rows:
        p_amt = float(row['planned_amount'] or 0)
        a_amt = float(row['actual_amount'] or 0)
        total_planned += p_amt
        total_actual += a_amt
        finance_plans.append({
            'id': row['id'], 'client_id': row['client_id'], 'client_name': row['client_name'],
            'country': row['client_country'] if row['client_country'] else '-',
            'planned_amount': p_amt, 'month_name': row['month_name'] if row['month_name'] else '-',
            'actual_amount': a_amt, 'payment_date': row['payment_date'] if row['payment_date'] else '-'
        })
    total_remaining = total_planned - total_actual

    dict_cursor.execute("""
        SELECT ld.*, c.name as client_name 
        FROM lost_demand ld 
        LEFT JOIN clients c ON ld.client_id = c.id 
        ORDER BY ld.id DESC
    """)
    raw_demand = dict_cursor.fetchall()
    lost_demand_list = [dict(d) for d in raw_demand]

    dict_cursor.execute("""
        SELECT article, title, COUNT(*) as request_count, SUM(quantity) as total_qty
        FROM lost_demand
        GROUP BY article, title
        ORDER BY request_count DESC, total_qty DESC
        LIMIT 10
    """)
    top_demand_raw = dict_cursor.fetchall()
    top_demand = [dict(t) for t in top_demand_raw]

    dict_cursor.execute("SELECT id, name FROM clients WHERE is_active IS NOT FALSE ORDER BY name ASC")
    all_selector_clients = dict_cursor.fetchall()

    dict_cursor.execute("SELECT id, text, deadline, author, status FROM tasks ORDER BY id DESC")
    tasks_raw = dict_cursor.fetchall()
    tasks = [dict(t) for t in tasks_raw]

    cal_cursor = conn.cursor(cursor_factory=DictCursor)
    cal_cursor.execute("SELECT id, name, country, contact_person, phone, next_event_date, next_event_type FROM clients WHERE next_event_date IS NOT NULL AND next_event_date != '' AND is_active IS NOT FALSE")
    all_raw_cal = cal_cursor.fetchall()

    clients_js_data = []
    busy_dates = []
    for r in all_raw_cal:
        c_date = str(r['next_event_date'])
        busy_dates.append(c_date)
        clients_js_data.append({
            'id': int(r['id']),
            'name': str(r['name']).replace('"', '\\"').replace("'", "\\'"),
            'country': str(r['country']).replace('"', '\\"').replace("'", "\\'") if r['country'] else '',
            'contact_person': str(r['contact_person']).replace('"', '\\"').replace("'", "\\'") if r['contact_person'] else '',
            'phone': str(r['phone']) if r['phone'] else '',
            'next_event_date': c_date,
            'next_event_type': str(r['next_event_type']) if r['next_event_type'] else ''
        })
    cal_cursor.close()

    cursor = conn.cursor(cursor_factory=DictCursor)
    sql = """
        SELECT c.*, 
               (SELECT MAX(n.date)::TEXT FROM negotiations n WHERE n.client_id = c.id) AS last_activity,
               (SELECT n.result FROM negotiations n WHERE n.client_id = c.id ORDER BY n.id DESC LIMIT 1) AS last_activity_text
        FROM clients c 
        WHERE 1=1
    """
    params = []

    if status_view == 'active':
        sql += " AND c.is_active IS NOT FALSE"
    elif status_view == 'archived':
        sql += " AND c.is_active IS FALSE"

    if search_query:
        sql += " AND (LOWER(c.name) LIKE LOWER(%s) OR LOWER(COALESCE(c.nip, '')) LIKE LOWER(%s) OR LOWER(c.contact_person) LIKE LOWER(%s) OR LOWER(c.country) LIKE LOWER(%s) OR LOWER(c.buyer_type) LIKE LOWER(%s))"
        params.extend([f"%{search_query}%", f"%{search_query}%", f"%{search_query}%", f"%{search_query}%", f"%{search_query}%"])

    if interest_filter:
        sql += " AND c.interest_level = %s"
        params.append(interest_filter)

    if country_filter:
        sql += " AND c.country = %s"
        params.append(country_filter)

    today_str = datetime.now().strftime("%Y-%m-%d")
    sql += f" ORDER BY (CASE WHEN c.next_event_date = '{today_str}' THEN 0 ELSE 1 END), (CASE WHEN (SELECT MAX(n.date) FROM negotiations n WHERE n.client_id = c.id) IS NULL THEN 1 ELSE 0 END), (SELECT MAX(n.date) FROM negotiations n WHERE n.client_id = c.id) DESC, c.name ASC"

    cursor.execute(sql, params)
    raw_clients = cursor.fetchall()

    clients = []
    for row in raw_clients:
        clients.append({
            'id': int(row['id']),
            'name': row['name'] if row['name'] else '',
            'nip': row['nip'] if row['nip'] else '',
            'country': row['country'] if row['country'] else '',
            'address': row['address'] if row['address'] else '',
            'contact_person': row['contact_person'] if row['contact_person'] else '',
            'position': row['position'] if row['position'] else '',
            'phone': row['phone'] if row['phone'] else '',
            'email': row['email'] if row['email'] else '',
            'website': row['website'] if row['website'] else '',
            'buyer_type': row['buyer_type'] if row['buyer_type'] else 'не вказано',
            'brands': row['brands'] if row['brands'] else '-',
            'aftermarket_companies': row['aftermarket_companies'] if row['aftermarket_companies'] else '',
            'interest_level': row['interest_level'] if row['interest_level'] else 'не опрацьовано',
            'deal_stage': row['deal_stage'] if row['deal_stage'] else 'none',
            'last_activity': row['last_activity'] if row['last_activity'] else '',
            'last_activity_text': row['last_activity_text'] if row['last_activity_text'] else '',
            'next_event_date': str(row['next_event_date']) if row['next_event_date'] else '',
            'next_event_type': str(row['next_event_type']) if row['next_event_type'] else '',
            'mayer_reg': row['mayer_reg'] if row['mayer_reg'] else 'Ні',
            'is_active': row['is_active'] if row['is_active'] is not None else True,
            'deactivation_reason': row['deactivation_reason'] if row['deactivation_reason'] else ''
        })
    cursor.close()
    dict_cursor.close()
    conn.close()

    json_clients = json.dumps(clients_js_data, ensure_ascii=False)
    json_busy_dates = json.dumps(busy_dates, ensure_ascii=False)

    return render_template(
        'index.html',
        clients=clients,
        countries=countries,
        all_selector_clients=all_selector_clients,
        search_query=search_query,
        interest_filter=interest_filter,
        country_filter=country_filter,
        finance_month_filter=finance_month_filter,
        status_view=status_view,
        total_clients=total_clients,
        interest_stats=interest_stats,
        country_stats=country_stats,
        buyer_type_stats=buyer_type_stats,
        finance_plans=finance_plans,
        total_planned=total_planned,
        total_actual=total_actual,
        total_remaining=total_remaining,
        json_clients=json_clients,
        json_busy_dates=json_busy_dates,
        today_date=today_str,
        tasks=tasks,
        json_tasks=json.dumps(tasks, ensure_ascii=False),
        lost_demand_list=lost_demand_list,
        top_demand=top_demand
    )


# МАРШРУТИ ЧАТУ
@app.route('/get_chat_messages')
@login_required
def get_chat_messages():
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=DictCursor)
    cursor.execute("""
        SELECT id, author, message, file_name, 
               TO_CHAR(created_at, 'DD.MM.YYYY HH24:MI') as time_str 
        FROM chat_messages 
        ORDER BY id ASC
    """)
    messages = [dict(r) for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return jsonify({'success': True, 'messages': messages})


@app.route('/send_chat_message', methods=['POST'])
@login_required
def send_chat_message():
    author = request.form.get('author', 'Дмитро')
    message = request.form.get('message', '').strip()

    file_name = None
    file = request.files.get('chat_file')
    if file and file.filename != '':
        upload_folder = 'static/uploads'
        os.makedirs(upload_folder, exist_ok=True)
        safe_name = f"{int(datetime.now().timestamp())}_{file.filename}"
        file_path = os.path.join(upload_folder, safe_name)
        file.save(file_path)
        file_name = safe_name

    if message or file_name:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO chat_messages (author, message, file_name) VALUES (%s, %s, %s)",
            (author, message, file_name)
        )
        conn.commit()
        cursor.close()
        conn.close()

    return jsonify({'success': True})


# МАРШРУТИ ЗАВДАНЬ
@app.route('/add_task', methods=['POST'])
@login_required
def add_task():
    text = request.form.get('text')
    deadline = request.form.get('deadline', '')
    author = request.form.get('author', 'Продажі')
    if text and deadline:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO tasks (text, deadline, author, status) VALUES (%s, %s, %s, 'in_progress')", (text, deadline, author))
        conn.commit()
        cursor.close()
        conn.close()
    return redirect(url_for('index', tab='tasks'))


@app.route('/edit_task/<int:task_id>', methods=['POST'])
@login_required
def edit_task(task_id):
    text = request.form.get('text', '').strip()
    deadline = request.form.get('deadline', '').strip()
    author = request.form.get('author', 'Продажі')
    if text and deadline:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE tasks SET text=%s, deadline=%s, author=%s WHERE id=%s", (text, deadline, author, task_id))
        conn.commit()
        cursor.close()
        conn.close()
    return redirect(url_for('index', tab='tasks'))


@app.route('/toggle_task/<int:task_id>', methods=['POST'])
@login_required
def toggle_task(task_id):
    current_status = request.form.get('current_status')
    new_status = 'completed' if current_status == 'in_progress' else 'in_progress'
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE tasks SET status=%s WHERE id=%s", (new_status, task_id))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('index', tab='tasks'))


@app.route('/delete_task/<int:task_id>', methods=['POST'])
@login_required
def delete_task(task_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM tasks WHERE id=%s", (task_id,))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('index', tab='tasks'))


# АРХІВАЦІЯ / ВІДНОВЛЕННЯ КЛІЄНТА
@app.route('/toggle_client_status/<int:client_id>', methods=['POST'])
@login_required
def toggle_client_status(client_id):
    action = request.form.get('action')
    reason = request.form.get('reason', '').strip()

    conn = get_db_connection()
    cursor = conn.cursor()
    current_date = datetime.now().strftime("%Y-%m-%d %H:%M")

    if action == 'deactivate':
        cursor.execute("UPDATE clients SET is_active = FALSE, deactivation_reason = %s WHERE id = %s", (reason, client_id))
        log_text = f"⛔ [ДЕАКТИВАЦІЯ] Переведено в архів. Причина: {reason or 'Не вказано'}"
        cursor.execute("INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, %s)", (client_id, current_date, log_text, 'CEO'))
    else:
        cursor.execute("UPDATE clients SET is_active = TRUE, deactivation_reason = NULL WHERE id = %s", (client_id,))
        log_text = "🟢 [АКТИВАЦІЯ] Відновлено з архіву в активну базу."
        cursor.execute("INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, %s)", (client_id, current_date, log_text, 'CEO'))

    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('client_detail', client_id=client_id))


# ДЕТАЛІ КЛІЄНТА
@app.route('/client/<int:client_id>', methods=['GET', 'POST'])
@login_required
def client_detail(client_id):
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=DictCursor)

    if request.method == 'POST':
        result_text = request.form.get('result')
        author = request.form.get('author', 'Продажі')
        contact_type = request.form.get('contact_type', 'call')

        type_tags = {
            'call': '[📞 Дзвінок] ',
            'visit': '[🚗 Візит] ',
            'email': '[✉️ Лист] '
        }
        prefix = type_tags.get(contact_type, '')

        if result_text:
            final_text = f"{prefix}{result_text}"
            current_date = datetime.now().strftime("%Y-%m-%d %H:%M")
            cursor.execute(
                "INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, %s)",
                (client_id, current_date, final_text, author)
            )
            conn.commit()
        return redirect(url_for('client_detail', client_id=client_id))

    cursor.execute("SELECT * FROM clients WHERE id = %s", (client_id,))
    raw_client = cursor.fetchone()

    client = dict(raw_client) if raw_client else {}
    fields_to_check = ['nip', 'buyer_type', 'brands', 'website', 'country', 'address',
                       'contact_person', 'position', 'phone', 'email',
                       'contact_person_2', 'position_2', 'phone_2', 'email_2',
                       'interest_level', 'next_event_date', 'next_event_type', 'mayer_reg', 'whatsapp_1', 'whatsapp_2',
                       'is_active', 'deactivation_reason', 'deal_stage', 'aftermarket_companies']
    for field in fields_to_check:
        if field not in client or client[field] is None:
            if field == 'interest_level':
                client[field] = 'не опрацьовано'
            elif field == 'deal_stage':
                client[field] = 'none'
            elif field == 'mayer_reg':
                client[field] = 'Ні'
            elif field == 'is_active':
                client[field] = True
            elif field == 'buyer_type':
                client[field] = 'постачальник'
            else:
                client[field] = ''

    cursor.execute("SELECT COUNT(*), COALESCE(SUM(actual_amount), 0) FROM sales_plans WHERE client_id = %s AND actual_amount > 0", (client_id,))
    deal_stats_row = cursor.fetchone()
    deal_count = deal_stats_row[0] if deal_stats_row else 0
    deal_total_sum = float(deal_stats_row[1]) if deal_stats_row else 0.0

    cursor.execute("SELECT * FROM negotiations WHERE client_id = %s ORDER BY id DESC", (client_id,))
    history = cursor.fetchall()

    cursor.execute("SELECT * FROM lost_demand WHERE client_id = %s ORDER BY id DESC", (client_id,))
    client_lost_demand = cursor.fetchall()

    cursor.execute("""
        SELECT next_event_date, COUNT(*) 
        FROM clients 
        WHERE next_event_date IS NOT NULL AND next_event_date != '' AND is_active IS NOT FALSE
        GROUP BY next_event_date
    """)
    events_by_date = dict(cursor.fetchall())
    json_events_by_date = json.dumps(events_by_date, ensure_ascii=False)

    cursor.close()
    conn.close()
    return render_template(
        'client.html',
        client=client,
        history=history,
        client_lost_demand=client_lost_demand,
        json_events_by_date=json_events_by_date,
        deal_count=deal_count,
        deal_total_sum=deal_total_sum,
        mail_username=MAIL_USERNAME
    )


# ВІДПРАВКА EMAIL КЛІЄНТУ
@app.route('/send_client_email', methods=['POST'])
@login_required
def send_client_email():
    client_id = request.form.get('client_id')
    to_email = request.form.get('email', '').strip()
    subject = request.form.get('subject', '').strip()
    body_html = request.form.get('body', '').strip()
    attachments = request.files.getlist('attachments')

    if not to_email or not subject:
        flash('Вкажіть email одержувача та тему листа.', 'danger')
        return redirect(url_for('client_detail', client_id=client_id))

    success, error_msg = send_email_notification(to_email, subject, body_html, attachments=attachments)

    if success:
        plain_text = BeautifulSoup(body_html, 'html.parser').get_text(separator='\n').strip()
        attached_names = [f.filename for f in attachments if f and f.filename]
        attach_info = f"\n📎 Вкладення: {', '.join(attached_names)}" if attached_names else ""
        log_text = f"[✉️ Лист → {to_email}]\nТема: {subject}\n{plain_text}{attach_info}"

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, %s)",
            (client_id, datetime.now().strftime("%Y-%m-%d %H:%M"), log_text, 'Продажі')
        )
        conn.commit()
        cursor.close()
        conn.close()

        flash(f'✅ Лист успішно надіслано на {to_email} (з адреси {MAIL_USERNAME}).', 'success')
    else:
        flash(f'❌ Помилка відправки: {error_msg}', 'danger')

    return redirect(url_for('client_detail', client_id=client_id))


@app.route('/edit_negotiation/<int:neg_id>', methods=['POST'])
@login_required
def edit_negotiation(neg_id):
    client_id = request.form.get('client_id')
    result_text = request.form.get('result')
    if result_text:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE negotiations SET result = %s WHERE id = %s", (result_text, neg_id))
        conn.commit()
        cursor.close()
        conn.close()
    return redirect(url_for('client_detail', client_id=client_id))


@app.route('/delete_negotiation/<int:neg_id>', methods=['POST'])
@login_required
def delete_negotiation(neg_id):
    client_id = request.form.get('client_id')
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM negotiations WHERE id = %s", (neg_id,))
        conn.commit()
    except Exception as e:
        print(f"❌ Помилка видалення: {str(e)}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('client_detail', client_id=client_id))


@app.route('/add_client', methods=['POST'])
@login_required
def add_client():
    name = request.form.get('name')
    nip = request.form.get('nip', '').strip()
    country = request.form.get('country', '')
    address = request.form.get('address', '')
    buyer_type = request.form.get('buyer_type', 'постачальник')
    interest_level = request.form.get('interest_level', 'не опрацьовано')
    deal_stage = request.form.get('deal_stage', 'none')
    website = request.form.get('website', '')
    next_event_date = request.form.get('next_event_date', '')
    next_event_type = request.form.get('next_event_type', '')
    mayer_reg = request.form.get('mayer_reg', 'Ні')
    whatsapp_1 = request.form.get('whatsapp_1', '')
    whatsapp_2 = request.form.get('whatsapp_2', '')
    aftermarket_companies = request.form.get('aftermarket_companies', '').strip()

    if interest_level != 'зацікавленість':
        deal_stage = 'none'

    selected_brands = request.form.getlist('brands')
    brands = ", ".join(selected_brands) if selected_brands else ""

    contact_person = request.form.get('contact_person', '')
    position = request.form.get('position', '')
    phone = request.form.get('phone', '')
    email = request.form.get('email', '')

    contact_person_2 = request.form.get('contact_person_2', '')
    position_2 = request.form.get('position_2', '')
    phone_2 = request.form.get('phone_2', '')
    email_2 = request.form.get('email_2', '')

    if name:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """INSERT INTO clients (name, nip, country, address, contact_person, position, phone, email, website, buyer_type, brands, 
                                   contact_person_2, position_2, phone_2, email_2, interest_level, next_event_date, next_event_type, mayer_reg, whatsapp_1, whatsapp_2, is_active, deal_stage, aftermarket_companies) 
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s)""",
            (name, nip, country, address, contact_person, position, phone, email, website, buyer_type, brands,
             contact_person_2, position_2, phone_2, email_2, interest_level, next_event_date, next_event_type, mayer_reg, whatsapp_1, whatsapp_2, deal_stage, aftermarket_companies)
        )
        conn.commit()
        cursor.close()
        conn.close()
    return redirect(url_for('index'))


@app.route('/edit_client/<int:client_id>', methods=['POST'])
@login_required
def edit_client(client_id):
    name = request.form.get('name')
    nip = request.form.get('nip', '').strip()
    country = request.form.get('country', '')
    address = request.form.get('address', '')
    buyer_type = request.form.get('buyer_type', 'постачальник')
    interest_level = request.form.get('interest_level', 'не опрацьовано')
    deal_stage = request.form.get('deal_stage', 'none')
    website = request.form.get('website', '')
    next_event_date = request.form.get('next_event_date', '')
    next_event_type = request.form.get('next_event_type', '')
    mayer_reg = request.form.get('mayer_reg', 'Ні')
    whatsapp_1 = request.form.get('whatsapp_1', '')
    whatsapp_2 = request.form.get('whatsapp_2', '')
    aftermarket_companies = request.form.get('aftermarket_companies', '').strip()

    if interest_level != 'зацікавленість':
        deal_stage = 'none'

    selected_brands = request.form.getlist('brands')
    brands = ", ".join(selected_brands) if selected_brands else ""

    contact_person = request.form.get('contact_person', '')
    position = request.form.get('position', '')
    phone = request.form.get('phone', '')
    email = request.form.get('email', '')

    contact_person_2 = request.form.get('contact_person_2', '')
    position_2 = request.form.get('position_2', '')
    phone_2 = request.form.get('phone_2', '')
    email_2 = request.form.get('email_2', '')

    if name:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE clients SET name=%s, nip=%s, country=%s, address=%s, contact_person=%s, position=%s, phone=%s, email=%s, 
                                  website=%s, buyer_type=%s, brands=%s, contact_person_2=%s, position_2=%s, 
                                  phone_2=%s, email_2=%s, interest_level=%s, next_event_date=%s, next_event_type=%s, mayer_reg=%s, whatsapp_1=%s, whatsapp_2=%s, deal_stage=%s, aftermarket_companies=%s WHERE id=%s""",
            (name, nip, country, address, contact_person, position, phone, email, website, buyer_type, brands,
             contact_person_2, position_2, phone_2, email_2, interest_level, next_event_date, next_event_type, mayer_reg, whatsapp_1, whatsapp_2, deal_stage, aftermarket_companies, client_id)
        )
        conn.commit()
        cursor.close()
        conn.close()
    return redirect(url_for('client_detail', client_id=client_id))


@app.route('/delete_client/<int:client_id>', methods=['POST'])
@login_required
def delete_client(client_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM clients WHERE id = %s", (client_id,))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('index'))


@app.route('/toggle_payment_status/<int:plan_id>', methods=['POST'])
@login_required
def toggle_payment_status(plan_id):
    target_status = request.form.get('target_status')

    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=DictCursor)
    cursor.execute("SELECT * FROM sales_plans WHERE id = %s", (plan_id,))
    plan = cursor.fetchone()

    if plan:
        client_id = plan['client_id']
        current_dt = datetime.now().strftime("%Y-%m-%d %H:%M")
        p_amt = float(plan['planned_amount'] or 0)
        a_amt = float(plan['actual_amount'] or 0)

        if target_status == 'paid':
            final_sum = p_amt if p_amt > 0 else a_amt
            p_date = datetime.now().strftime("%Y-%m-%d")
            cursor.execute("UPDATE sales_plans SET actual_amount = %s, payment_date = %s WHERE id = %s", (final_sum, p_date, plan_id))
            cursor.execute("UPDATE clients SET deal_stage = 'paid_shipped' WHERE id = %s", (client_id,))
            log_text = f"🟢 [ОПЛАТА] Рахунок на {final_sum:,.2f} PLN позначено як повністю оплачений."
        else:
            final_plan = p_amt if p_amt > 0 else a_amt
            cursor.execute("UPDATE sales_plans SET planned_amount = %s, actual_amount = 0.0 WHERE id = %s", (final_plan, plan_id))
            cursor.execute("UPDATE clients SET deal_stage = 'offer_sent' WHERE id = %s", (client_id,))
            log_text = f"🟡 [ОЧІКУВАННЯ] Рахунок на {final_plan:,.2f} PLN переведено в стан «Чекаємо оплату»."

        cursor.execute("INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, 'Продажі')", (client_id, current_dt, log_text))
        conn.commit()

    cursor.close()
    conn.close()
    return redirect(url_for('index', tab='finance'))


@app.route('/add_direct_payment', methods=['POST'])
@login_required
def add_direct_payment():
    client_id = request.form.get('client_id')
    amount = request.form.get('amount', 0)
    status_type = request.form.get('status_type', 'waiting')
    payment_date = request.form.get('payment_date', '').strip()
    month_name = request.form.get('month_name', '').strip()
    note = request.form.get('note', '').strip()

    ukr_months = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]
    if not payment_date:
        payment_date = datetime.now().strftime("%Y-%m-%d")

    if not month_name:
        try:
            m_idx = datetime.strptime(payment_date, "%Y-%m-%d").month - 1
            month_name = ukr_months[m_idx]
        except Exception:
            month_name = "Серпень"

    try:
        amt_val = float(amount)
    except Exception:
        amt_val = 0.0

    if client_id and amt_val > 0:
        conn = get_db_connection()
        cursor = conn.cursor()

        if status_type == 'waiting':
            cursor.execute("""
                INSERT INTO sales_plans (client_id, planned_amount, month_name, actual_amount, payment_date)
                VALUES (%s, %s, %s, 0.0, %s)
            """, (client_id, amt_val, month_name, payment_date))

            cursor.execute("UPDATE clients SET deal_stage = 'offer_sent' WHERE id = %s", (client_id,))
            note_str = f" Коментар: {note}" if note else ""
            log_text = f"📄 [ВИСТАВЛЕНО РАХУНОК] Сума {amt_val:,.2f} PLN на дату {payment_date}. Очікуємо оплату.{note_str}"
        else:
            cursor.execute("""
                INSERT INTO sales_plans (client_id, planned_amount, month_name, actual_amount, payment_date)
                VALUES (%s, 0.0, %s, %s, %s)
            """, (client_id, month_name, amt_val, payment_date))

            next_date = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
            cursor.execute("UPDATE clients SET deal_stage = 'paid_shipped', next_event_date = %s, next_event_type = 'call' WHERE id = %s", (next_date, client_id))
            note_str = f" Коментар: {note}" if note else ""
            log_text = f"💰 [ОПЛАТА ВРУЧНУ] Отримано: {amt_val:,.2f} PLN на дату {payment_date}.{note_str}"

        cursor.execute("INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, 'Продажі')",
                       (client_id, datetime.now().strftime("%Y-%m-%d %H:%M"), log_text))

        conn.commit()
        cursor.close()
        conn.close()

    return redirect(url_for('index', tab='finance', finance_month=month_name))


@app.route('/add_quick_sale/<int:client_id>', methods=['POST'])
@login_required
def add_quick_sale(client_id):
    amount = request.form.get('amount', 0)
    invoice_no = request.form.get('invoice_no', '').strip()
    payment_date = request.form.get('payment_date', '').strip()
    month_name = request.form.get('month_name', '').strip()
    next_action_days = int(request.form.get('next_action_days', 7))

    if not payment_date:
        payment_date = datetime.now().strftime("%Y-%m-%d")

    ukr_months = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]
    if not month_name:
        try:
            m_idx = datetime.strptime(payment_date, "%Y-%m-%d").month - 1
            month_name = ukr_months[m_idx]
        except Exception:
            month_name = "Серпень"

    try:
        amt_val = float(amount)
    except Exception:
        amt_val = 0.0

    if amt_val > 0:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO sales_plans (client_id, planned_amount, month_name, actual_amount, payment_date)
            VALUES (%s, 0.0, %s, %s, %s)
        """, (client_id, month_name, amt_val, payment_date))

        try:
            p_date_obj = datetime.strptime(payment_date, "%Y-%m-%d")
            next_date = (p_date_obj + timedelta(days=next_action_days)).strftime("%Y-%m-%d")
        except Exception:
            next_date = (datetime.now() + timedelta(days=next_action_days)).strftime("%Y-%m-%d")

        cursor.execute(
            "UPDATE clients SET deal_stage = 'paid_shipped', next_event_date = %s, next_event_type = 'call' WHERE id = %s",
            (next_date, client_id)
        )

        inv_text = f" Рахунок/ТТН: {invoice_no}." if invoice_no else ""
        current_dt = datetime.now().strftime("%Y-%m-%d %H:%M")
        log_text = f"💰 [ОПЛАТА] Надійшло {amt_val:,.2f} PLN.{inv_text} Контроль отримання на {next_date}."

        cursor.execute(
            "INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, %s)",
            (client_id, current_dt, log_text, 'Продажі')
        )

        conn.commit()
        cursor.close()
        conn.close()

    return redirect(url_for('client_detail', client_id=client_id))


@app.route('/edit_finance_plan/<int:plan_id>', methods=['POST'])
@login_required
def edit_finance_plan(plan_id):
    planned_amount = request.form.get('planned_amount', 0)
    month_name = request.form.get('month_name', '')
    actual_amount = request.form.get('actual_amount', 0)
    payment_date = request.form.get('payment_date', '')
    payment_status = request.form.get('payment_status', 'auto')

    try:
        p_amt = float(planned_amount) if planned_amount else 0.0
    except Exception:
        p_amt = 0.0

    try:
        a_amt = float(actual_amount) if actual_amount else 0.0
    except Exception:
        a_amt = 0.0

    if payment_status == 'paid' and a_amt < p_amt and p_amt > 0:
        a_amt = p_amt

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE sales_plans 
        SET planned_amount = %s, month_name = %s, actual_amount = %s, payment_date = %s 
        WHERE id = %s
    """, (p_amt, month_name, a_amt, payment_date, plan_id))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('index', tab='finance', finance_month=month_name))


@app.route('/delete_finance_plan/<int:plan_id>', methods=['POST'])
@login_required
def delete_finance_plan(plan_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sales_plans WHERE id = %s", (plan_id,))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('index', tab='finance'))


@app.route('/add_finance_plan', methods=['POST'])
@login_required
def add_finance_plan():
    client_id = request.form.get('client_id')
    planned_amount = request.form.get('planned_amount', 0)
    month_name = request.form.get('month_name', '')
    actual_amount = request.form.get('actual_amount', 0)
    payment_date = request.form.get('payment_date', '')

    try:
        p_amt = float(planned_amount) if planned_amount else 0.0
    except Exception:
        p_amt = 0.0

    try:
        a_amt = float(actual_amount) if actual_amount else 0.0
    except Exception:
        a_amt = 0.0

    if client_id:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "INSERT INTO sales_plans (client_id, planned_amount, month_name, actual_amount, payment_date) VALUES (%s, %s, %s, %s, %s)",
            (client_id, p_amt, month_name, a_amt, payment_date if payment_date else None)
        )

        conn.commit()
        cursor.close()
        conn.close()
    return redirect(url_for('index', tab='finance', finance_month=month_name))


@app.route('/upload_invoice_pdf', methods=['POST'])
@login_required
def upload_invoice_pdf():
    file = request.files.get('invoice_file')
    forced_client_id = request.form.get('client_id')

    if not file or file.filename == '':
        return jsonify({'success': False, 'message': 'Файл не обрано!'})

    try:
        reader = PdfReader(file)
        full_text = ""
        for page in reader.pages:
            full_text += page.extract_text() or ""

        inv_data = None
        if GEMINI_API_KEY:
            prompt = f"""
            Проаналізуй текст польського рахунку / фактури та витягни дані у форматі JSON:
            --- ТЕКСТ РАХУНКУ ---
            {full_text}
            --- КІНЕЦЬ ТЕКСТУ ---
            
            Поверни ВИКЛЮЧНО валідний JSON:
            {{
                "invoice_number": "P5/08/2026",
                "buyer_name": "Lech Siewiec",
                "buyer_nip": "85413770273",
                "buyer_address": "Kunowo 53, 73-110 Stargard",
                "date": "2026-08-25",
                "total_amount": 1447.47,
                "items": ["453528-M Pierścień (2 szt)", "464730-M Śruba dwustronna (6 szt)"]
            }}
            """
            try:
                host = "generativelanguage.googleapis.com"
                model_path = "v1beta/models/gemini-2.5-flash:generateContent"
                url = f"https://{host}/{model_path}?key={str(GEMINI_API_KEY).strip()}"

                res = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.0}}, timeout=15)
                raw_res = res.json()['candidates'][0]['content']['parts'][0]['text']
                raw_res = raw_res.replace('```json', '').replace('```', '').strip()
                inv_data = json.loads(raw_res)
            except Exception as e:
                print(f"Gemini fallback: {e}")

        if not inv_data:
            num_match = re.search(r'numer\s+([A-Za-z0-9\/\-]+)', full_text, re.IGNORECASE)
            nip_match = re.search(r'NIP\s*([0-9]{10,11})', full_text)
            date_match = re.search(r'(\d{4}-\d{2}-\d{2})', full_text)
            total_match = re.search(r'(?:Do zapłaty|Razem|brutto)[\s\:\n]+([\d\s]+[\,\.]\d{2})\s*(?:PLN|zł)', full_text, re.IGNORECASE)

            tot_amt = 0.0
            if total_match:
                tot_amt = float(total_match.group(1).replace(' ', '').replace(',', '.'))

            inv_data = {
                "invoice_number": num_match.group(1) if num_match else "FV-Auto",
                "buyer_name": "Контрагент з рахунку",
                "buyer_nip": nip_match.group(1) if nip_match else "",
                "buyer_address": "",
                "date": date_match.group(1) if date_match else datetime.now().strftime("%Y-%m-%d"),
                "total_amount": tot_amt,
                "items": []
            }

        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=DictCursor)

        client_id = forced_client_id
        if not client_id:
            if inv_data.get('buyer_nip'):
                cursor.execute("SELECT id FROM clients WHERE nip = %s", (inv_data['buyer_nip'],))
                row = cursor.fetchone()
                if row:
                    client_id = row['id']

            if not client_id and inv_data.get('buyer_name'):
                cursor.execute("SELECT id FROM clients WHERE LOWER(name) = LOWER(%s)", (inv_data['buyer_name'],))
                row = cursor.fetchone()
                if row:
                    client_id = row['id']

            if not client_id:
                cursor.execute("""
                    INSERT INTO clients (name, nip, address, country, buyer_type, interest_level, deal_stage, is_active)
                    VALUES (%s, %s, %s, 'Польща', 'роздрібний покупець', 'зацікавленість', 'paid_shipped', TRUE)
                    RETURNING id
                """, (inv_data.get('buyer_name', 'Клієнт з фактури'), inv_data.get('buyer_nip', ''), inv_data.get('buyer_address', '')))
                client_id = cursor.fetchone()['id']
            else:
                if inv_data.get('buyer_nip'):
                    cursor.execute("UPDATE clients SET nip = %s WHERE id = %s AND (nip IS NULL OR nip = '')", (inv_data['buyer_nip'], client_id))

        amt_pln = float(inv_data.get('total_amount', 0))

        ukr_months = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]
        pay_date = inv_data.get('date', datetime.now().strftime("%Y-%m-%d"))
        try:
            month_idx = datetime.strptime(pay_date, "%Y-%m-%d").month - 1
            month_name = ukr_months[month_idx]
        except Exception:
            month_name = "Серпень"

        cursor.execute("""
            INSERT INTO sales_plans (client_id, planned_amount, month_name, actual_amount, payment_date)
            VALUES (%s, 0.0, %s, %s, %s)
        """, (client_id, month_name, amt_pln, pay_date))

        try:
            next_date = (datetime.strptime(pay_date, "%Y-%m-%d") + timedelta(days=7)).strftime("%Y-%m-%d")
        except Exception:
            next_date = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")

        cursor.execute("UPDATE clients SET deal_stage = 'paid_shipped', next_event_date = %s, next_event_type = 'call' WHERE id = %s", (next_date, client_id))

        items_str = ", ".join(inv_data.get('items', []))
        items_log = f"\n📦 Товари: {items_str}" if items_str else ""
        current_dt = datetime.now().strftime("%Y-%m-%d %H:%M")
        log_text = f"🧾 [ІМПОРТ РАХУНКУ] Рахунок №{inv_data.get('invoice_number')}. Оплачено: {amt_pln:,.2f} PLN.{items_log}\nПризначено дзвінок-контроль на {next_date}."

        cursor.execute("INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, 'Продажі')", (client_id, current_dt, log_text))

        conn.commit()
        cursor.close()
        conn.close()

        return jsonify({
            'success': True,
            'message': f"Рахунок {inv_data.get('invoice_number')} успішно зчитано як окрему фактуру! Зараховано {amt_pln:,.2f} PLN.",
            'client_id': client_id
        })

    except Exception as e:
        return jsonify({'success': False, 'message': f'Помилка обробки PDF: {str(e)}'})


@app.route('/notes')
@login_required
def get_notes():
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=DictCursor)
    cursor.execute("""
        SELECT id, title, content, 
               TO_CHAR(created_at, 'DD.MM.YYYY') as page_date,
               TO_CHAR(updated_at, 'YYYY-MM-DD HH24:MI') as updated_at 
        FROM notebook_pages 
        ORDER BY id ASC
    """)
    notes = [dict(r) for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return jsonify({'success': True, 'notes': notes})


@app.route('/save_note', methods=['POST'])
@login_required
def save_note():
    data = request.get_json() or {}
    note_id = data.get('id')
    title = data.get('title', 'Без назви').strip() or 'Без назви'
    content = data.get('content', '')

    conn = get_db_connection()
    cursor = conn.cursor()
    if note_id:
        cursor.execute("UPDATE notebook_pages SET title = %s, content = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s RETURNING id", (title, content, note_id))
    else:
        cursor.execute("INSERT INTO notebook_pages (title, content) VALUES (%s, %s) RETURNING id", (title, content))
    saved_id = cursor.fetchone()[0]
    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'success': True, 'id': saved_id})


@app.route('/delete_note/<int:note_id>', methods=['POST'])
@login_required
def delete_note(note_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM notebook_pages WHERE id = %s", (note_id,))
    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'success': True})


@app.route('/import_clients_excel', methods=['POST'])
@login_required
def import_clients_excel():
    file = request.files.get('excel_file')
    if not file or file.filename == '':
        return jsonify({'success': False, 'message': 'Файл не обрано!'})

    try:
        df = pd.read_excel(file)
        df = df.fillna('')

        conn = get_db_connection()
        cursor = conn.cursor()
        imported_count = 0

        for index, row in df.iterrows():
            name = str(row.get('Назва компанії', '')).strip()
            if not name:
                continue

            interest_level = str(row.get('Зацікавленість', '')).strip() or 'не опрацьовано'

            stage_raw = str(row.get('Етап угоди', '')).strip()
            if '1' in stage_raw or 'Запит' in stage_raw: deal_stage = 'request'
            elif '2' in stage_raw or 'Рахунок' in stage_raw: deal_stage = 'offer_sent'
            elif '3' in stage_raw or 'Оплачено' in stage_raw: deal_stage = 'paid_shipped'
            elif '4' in stage_raw or 'Постійний' in stage_raw: deal_stage = 'regular'
            else: deal_stage = 'none'

            buyer_type = str(row.get('Тип покупця', '')).strip()
            if not buyer_type: buyer_type = 'не вказано'

            brands = str(row.get('Пріоритетні бренди', '')).strip()
            aftermarket = str(row.get('Aftermarket оператори', '')).strip()
            website = str(row.get('Веб-сайт', '')).strip()
            country = str(row.get('Країна', '')).strip()
            address = str(row.get('Адреса', '')).strip()

            cp1 = str(row.get('Контактна особа 1', '')).strip()
            pos1 = str(row.get('Посада 1', '')).strip()
            ph1 = str(row.get('Телефон 1', '')).strip()
            wa1 = str(row.get('WhatsApp 1', '')).strip()
            em1 = str(row.get('Email 1', '')).strip()

            cp2 = str(row.get('Контактна особа 2', '')).strip()
            pos2 = str(row.get('Посада 2', '')).strip()
            ph2 = str(row.get('Телефон 2', '')).strip()
            wa2 = str(row.get('WhatsApp 2', '')).strip()
            em2 = str(row.get('Email 2', '')).strip()

            next_date = str(row.get('Дата наступної події', '')).strip()
            if next_date and len(next_date) >= 10: next_date = next_date[:10]
            next_type = str(row.get('Вид наступної події', '')).strip()

            status_raw = str(row.get('Статус клієнта', '')).strip().lower()
            is_active = False if status_raw in ['архів', 'деактивовано', 'неактивний'] else True
            deactivation_reason = str(row.get('Причина деактивації', '')).strip()

            history_raw = str(row.get('Опис розмов та активностей', '')).strip()

            cursor.execute('''
                INSERT INTO clients (
                    name, nip, country, address, contact_person, position, phone, email, website, buyer_type, brands,
                    contact_person_2, position_2, phone_2, email_2, interest_level, next_event_date, next_event_type, mayer_reg, whatsapp_1, whatsapp_2, is_active, deal_stage, aftermarket_companies, deactivation_reason
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                ) RETURNING id
            ''', (
                name, '', country, address, cp1, pos1, ph1, em1, website, buyer_type, brands,
                cp2, pos2, ph2, em2, interest_level, next_date, next_type, 'Ні', wa1, wa2, is_active, deal_stage, aftermarket, deactivation_reason
            ))

            client_id = cursor.fetchone()[0]

            if history_raw:
                records = [r.strip() for r in history_raw.split('\n') if r.strip()]
                for record in records:
                    record_date = datetime.now().strftime("%Y-%m-%d %H:%M")
                    try:
                        if len(record) >= 16 and record[4] == '-' and record[7] == '-':
                            record_date = record[:16]
                            record = record[16:].strip()
                    except Exception:
                        pass

                    cursor.execute("INSERT INTO negotiations (client_id, date, result, author) VALUES (%s, %s, %s, %s)",
                                   (client_id, record_date, record, 'Імпорт'))

            imported_count += 1

        conn.commit()
        cursor.close()
        conn.close()

        return jsonify({'success': True, 'message': f'Успішно імпортовано {imported_count} партнерів!'})

    except Exception as e:
        return jsonify({'success': False, 'message': f'Помилка обробки файлу: {str(e)}'})


@app.route('/export_excel', methods=['GET', 'POST'])
@login_required
def export_excel():
    ids_raw = request.form.get('ids', '') if request.method == 'POST' else request.args.get('ids', '')

    client_ids = []
    if ids_raw:
        for item in ids_raw.split(','):
            item = item.strip()
            if item.isdigit():
                client_ids.append(int(item))

    conn = get_db_connection()
    base_query = """
        SELECT c.name AS "Назва компанії", c.nip AS "NIP / TAX ID", c.interest_level AS "Зацікавленість", 
               CASE 
                   WHEN c.deal_stage = 'request' THEN '1. Запит / Підбір'
                   WHEN c.deal_stage = 'offer_sent' THEN '2. Рахунок (КП) надіслано'
                   WHEN c.deal_stage = 'paid_shipped' THEN '3. Оплачено / Відвантажено'
                   WHEN c.deal_stage = 'regular' THEN '4. Постійний партнер'
                   ELSE 'Немає активної угоди'
               END AS "Етап угоди",
               c.buyer_type AS "Тип покупця",
               c.website AS "Веб-сайт", c.country AS "Країна", c.address AS "Адреса",
               c.contact_person AS "Контактна особа 1", c.position AS "Посада 1", c.phone AS "Телефон 1", c.whatsapp_1 AS "WhatsApp 1", c.email AS "Email 1",
               c.contact_person_2 AS "Контактна особа 2", c.position_2 AS "Посада 2", c.phone_2 AS "Телефон 2", c.whatsapp_2 AS "WhatsApp 2", c.email_2 AS "Email 2",
               c.next_event_date AS "Дата наступної події", c.next_event_type AS "Вид наступної події",
               CASE WHEN c.is_active IS FALSE THEN 'Деактивовано (Архів)' ELSE 'Активний' END AS "Статус",
               c.deactivation_reason AS "Причина деактивації"
        FROM clients c
    """

    if client_ids:
        query = base_query + " WHERE c.id = ANY(%s) ORDER BY c.name ASC"
        df = pd.read_sql(query, conn, params=(client_ids,))
    else:
        query = base_query + " ORDER BY c.name ASC"
        df = pd.read_sql(query, conn)

    conn.close()

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Партнери Plonaris')
    output.seek(0)

    suffix = f"_selected_{len(client_ids)}" if client_ids else ""
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'Plonaris_Partners_{datetime.now().strftime("%Y-%m-%d")}{suffix}.xlsx'
    )


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
