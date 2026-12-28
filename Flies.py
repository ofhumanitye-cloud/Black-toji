"""
╔══════════════════════════════════════════════════════════════════╗
║          QURESHIxOTP FILE STORE BOT — v5.2.0 PREMIUM ULTIMATE          ║
║          Channel Expiry | Auto Delete | Premium System          ║
╚══════════════════════════════════════════════════════════════════╝
"""

import telebot
import sqlite3
import time
import logging
import hashlib
import re
import threading
from telebot import types
from datetime import datetime
from functools import wraps
from collections import defaultdict

# ─────────────────────────────────────────────
#  CONFIGURATION
# ─────────────────────────────────────────────
BOT_TOKEN = "8668616277:AAF9y0wa5nwoDfYE8gzvjDvWmTYAAknO3gE"
SUPER_ADMIN_IDS = [8872819752]
OWNER_USERNAME = "QURESHIxOTP"
FIXED_CHANNEL = "LegendXtricks2"
FIXED_GROUP = "QURESHIxMODZv1"
DB_FILE = "vk1.db"
LOG_FILE = "vk.log"
RATE_LIMIT_MSG = 10
RATE_LIMIT_WIN = 10
BOT_VERSION = "QURESHIxOTP"

# ─────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
#  BOT INIT
# ─────────────────────────────────────────────
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# ─────────────────────────────────────────────
#  HTML FORMATTING HELPERS
# ─────────────────────────────────────────────
def bold(t): return f"<b>{t}</b>"
def italic(t): return f"<i>{t}</i>"
def under(t): return f"<u>{t}</u>"
def code(t): return f"<code>{t}</code>"
def esc(t): return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

# ─────────────────────────────────────────────
#  DATABASE
# ─────────────────────────────────────────────
def get_conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()

    # Files table
    c.execute("""CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL, file_id TEXT NOT NULL, type TEXT NOT NULL,
        caption TEXT DEFAULT '', label TEXT DEFAULT '',
        created INTEGER DEFAULT (strftime('%s','now')),
        expires INTEGER DEFAULT 0, hits INTEGER DEFAULT 0,
        max_hits INTEGER DEFAULT 0, is_premium INTEGER DEFAULT 0)""")

    c.execute("CREATE INDEX IF NOT EXISTS idx_files_key ON files(key)")

    # Extra channels table with expires_at column
    c.execute("""CREATE TABLE IF NOT EXISTS extra_channels (
        username TEXT PRIMARY KEY, button_name TEXT NOT NULL,
        custom_url TEXT DEFAULT '', added_by INTEGER,
        added_at INTEGER DEFAULT (strftime('%s','now')),
        expires_at INTEGER DEFAULT 0)""")

    # Users table
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
        first_seen INTEGER DEFAULT (strftime('%s','now')),
        last_seen INTEGER DEFAULT (strftime('%s','now')),
        files_recv INTEGER DEFAULT 0, is_banned INTEGER DEFAULT 0,
        is_premium INTEGER DEFAULT 0, premium_expiry INTEGER DEFAULT 0,
        forward_count INTEGER DEFAULT 0, max_forward INTEGER DEFAULT 5)""")

    # Premium forwards table
    c.execute("""CREATE TABLE IF NOT EXISTS premium_forwards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        from_user INTEGER, to_user INTEGER, file_key TEXT,
        forwarded_at INTEGER DEFAULT (strftime('%s','now')))""")

    # Stats table
    c.execute("""CREATE TABLE IF NOT EXISTS stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event TEXT, user_id INTEGER, detail TEXT,
        ts INTEGER DEFAULT (strftime('%s','now')))""")

    # Admins table
    c.execute("""CREATE TABLE IF NOT EXISTS admins (
        user_id INTEGER PRIMARY KEY, username TEXT DEFAULT '',
        added_by INTEGER, added_at INTEGER DEFAULT (strftime('%s','now')))""")

    # Try to add expires_at column if it doesn't exist (for existing databases)
    try:
        c.execute("ALTER TABLE extra_channels ADD COLUMN expires_at INTEGER DEFAULT 0")
        log.info("Added expires_at column to extra_channels")
    except:
        pass

    conn.commit()
    conn.close()
    log.info("Premium Database initialised.")

init_db()

# ─────────────────────────────────────────────
#  CHANNEL EXPIRY HELPERS
# ─────────────────────────────────────────────
def parse_time_string(time_str):
    """Parse time string like 1d, 2h, 30m, 45s and return seconds"""
    time_str = time_str.lower().strip()
    
    if time_str.endswith('d'):
        return int(time_str[:-1]) * 24 * 3600
    elif time_str.endswith('h'):
        return int(time_str[:-1]) * 3600
    elif time_str.endswith('m'):
        return int(time_str[:-1]) * 60
    elif time_str.endswith('s'):
        return int(time_str[:-1])
    else:
        return 0

def format_time_duration(seconds):
    """Format seconds into readable string"""
    if seconds <= 0:
        return "Expired"
    
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    if secs > 0 and days == 0:
        parts.append(f"{secs}s")
    
    return " ".join(parts) if parts else "0s"

def add_channel_with_expiry(username, button_name, added_by, custom_url="", duration_seconds=0):
    """Add channel with expiry time"""
    expires_at = int(time.time()) + duration_seconds if duration_seconds > 0 else 0
    conn = get_conn()
    conn.execute("""INSERT OR REPLACE INTO extra_channels 
                    (username, button_name, custom_url, added_by, added_at, expires_at) 
                    VALUES (?,?,?,?,strftime('%s','now'),?)""",
                 (username, button_name, custom_url, added_by, expires_at))
    conn.commit()
    conn.close()
    
    if expires_at > 0:
        # Schedule expiry check
        threading.Timer(duration_seconds, check_and_remove_expired_channel, args=[username]).start()
    
    return expires_at

def check_and_remove_expired_channel(username):
    """Check if channel expired and remove it"""
    try:
        conn = get_conn()
        row = conn.execute("SELECT expires_at FROM extra_channels WHERE username=?", (username,)).fetchone()
        if row:
            expires_at = row["expires_at"]
            if expires_at > 0 and time.time() >= expires_at:
                conn.execute("DELETE FROM extra_channels WHERE username=?", (username,))
                conn.commit()
                log.info(f"Channel {username} automatically removed due to expiry")
                
                # Notify admins
                admins = get_all_admin_ids()
                for admin_id in admins:
                    try:
                        bot.send_message(admin_id, 
                            f"⏰ <b>Channel Auto-Removed</b>\n\n"
                            f"🔗 Channel: <code>{username}</code>\n"
                            f"📅 Expired at: {datetime.fromtimestamp(expires_at).strftime('%d %b %Y %H:%M:%S')}\n\n"
                            f"<i>The channel has been automatically removed from force-subscribe list.</i>")
                    except:
                        pass
        conn.close()
    except Exception as e:
        log.error(f"Expiry check error for {username}: {e}")

def remove_channel(username):
    conn = get_conn()
    conn.execute("DELETE FROM extra_channels WHERE username=?", (username,))
    conn.commit()
    conn.close()

def get_channels():
    conn = get_conn()
    rows = conn.execute("SELECT username, button_name, custom_url, added_at, expires_at FROM extra_channels").fetchall()
    conn.close()
    return rows

def parse_channel_input(raw):
    raw = raw.strip()
    m = re.match(r"(?:https?://)?t\.me/(\+[\w-]+)", raw)
    if m:
        tok = m.group(1)
        return tok, f"https://t.me/{tok}"
    m = re.match(r"(?:https?://)?t\.me/([\w]+)", raw)
    if m:
        u = m.group(1)
        return u, f"https://t.me/{u}"
    u = raw.lstrip("@").strip()
    return u, f"https://t.me/{u}"

def check_expired_channels_background():
    """Background thread to check expired channels every minute"""
    while True:
        try:
            time.sleep(60)  # Check every minute
            conn = get_conn()
            now = int(time.time())
            expired = conn.execute("SELECT username FROM extra_channels WHERE expires_at > 0 AND expires_at <= ?", (now,)).fetchall()
            for row in expired:
                conn.execute("DELETE FROM extra_channels WHERE username=?", (row["username"],))
                log.info(f"Auto-removed expired channel: {row['username']}")
            conn.commit()
            conn.close()
        except Exception as e:
            log.error(f"Expiry check error: {e}")

# Start background expiry checker
def start_expiry_checker():
    thread = threading.Thread(target=check_expired_channels_background, daemon=True)
    thread.start()
    log.info("Channel expiry checker started")

# ─────────────────────────────────────────────
#  ADMIN HELPERS
# ─────────────────────────────────────────────
def get_all_admin_ids():
    conn = get_conn()
    rows = conn.execute("SELECT user_id FROM admins").fetchall()
    conn.close()
    return list(set(SUPER_ADMIN_IDS + [r["user_id"] for r in rows]))

def is_admin(uid): return uid in get_all_admin_ids()
def is_super_admin(uid): return uid in SUPER_ADMIN_IDS

def add_admin(uid, username, added_by):
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO admins (user_id,username,added_by) VALUES (?,?,?)",
                 (uid, username or "", added_by))
    conn.commit()
    conn.close()

def remove_admin(uid):
    if uid in SUPER_ADMIN_IDS:
        return False
    conn = get_conn()
    conn.execute("DELETE FROM admins WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()
    return True

def list_admins():
    conn = get_conn()
    rows = conn.execute("SELECT user_id,username,added_by,added_at FROM admins ORDER BY added_at").fetchall()
    conn.close()
    return rows

# ─────────────────────────────────────────────
#  PREMIUM HELPERS
# ─────────────────────────────────────────────
def is_premium(user_id):
    conn = get_conn()
    row = conn.execute("SELECT is_premium, premium_expiry FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    if row and row["is_premium"]:
        if row["premium_expiry"] == 0 or row["premium_expiry"] > int(time.time()):
            return True
    return False

def set_premium(user_id, days, added_by):
    expiry = int(time.time()) + (days * 86400) if days > 0 else 0
    conn = get_conn()
    conn.execute("UPDATE users SET is_premium=1, premium_expiry=? WHERE user_id=?", (expiry, user_id))
    conn.commit()
    conn.close()
    log_event("premium_activated", user_id, f"days={days} by {added_by}")

def remove_premium(user_id):
    conn = get_conn()
    conn.execute("UPDATE users SET is_premium=0, premium_expiry=0 WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

def can_forward_message(user_id):
    if is_super_admin(user_id) or is_premium(user_id):
        conn = get_conn()
        row = conn.execute("SELECT forward_count, max_forward FROM users WHERE user_id=?", (user_id,)).fetchone()
        conn.close()
        return row["forward_count"] < row["max_forward"]
    return False

def increment_forward(user_id):
    conn = get_conn()
    conn.execute("UPDATE users SET forward_count=forward_count+1 WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

# ─────────────────────────────────────────────
#  USER HELPERS
# ─────────────────────────────────────────────
def upsert_user(u):
    conn = get_conn()
    conn.execute("""INSERT INTO users (user_id,username,first_name,last_seen)
        VALUES (?,?,?,strftime('%s','now'))
        ON CONFLICT(user_id) DO UPDATE SET
            username=excluded.username,
            first_name=excluded.first_name,
            last_seen=excluded.last_seen""",
        (u.id, u.username or "", u.first_name or ""))
    conn.commit()
    conn.close()

def is_banned(uid):
    conn = get_conn()
    row = conn.execute("SELECT is_banned FROM users WHERE user_id=?", (uid,)).fetchone()
    conn.close()
    return bool(row and row["is_banned"])

def ban_user(uid):
    conn = get_conn()
    conn.execute("UPDATE users SET is_banned=1 WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def unban_user(uid):
    conn = get_conn()
    conn.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def get_all_user_ids():
    conn = get_conn()
    rows = conn.execute("SELECT user_id FROM users WHERE is_banned=0").fetchall()
    conn.close()
    return [r["user_id"] for r in rows]

def get_all_users_with_details(offset=0, limit=10):
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    rows = conn.execute("""
        SELECT user_id, username, first_name, files_recv, is_banned, is_premium, premium_expiry,
               first_seen, last_seen
        FROM users 
        ORDER BY last_seen DESC 
        LIMIT ? OFFSET ?
    """, (limit, offset)).fetchall()
    conn.close()
    return total, rows

def get_premium_users_with_details(offset=0, limit=10):
    now = int(time.time())
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM users WHERE is_premium=1 AND (premium_expiry=0 OR premium_expiry>?)", (now,)).fetchone()[0]
    rows = conn.execute("""
        SELECT user_id, username, first_name, files_recv, premium_expiry, last_seen
        FROM users 
        WHERE is_premium=1 AND (premium_expiry=0 OR premium_expiry>?)
        ORDER BY premium_expiry DESC
        LIMIT ? OFFSET ?
    """, (now, limit, offset)).fetchall()
    conn.close()
    return total, rows

def get_banned_users_with_details(offset=0, limit=10):
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM users WHERE is_banned=1").fetchone()[0]
    rows = conn.execute("""
        SELECT user_id, username, first_name, files_recv, last_seen
        FROM users 
        WHERE is_banned=1
        ORDER BY last_seen DESC
        LIMIT ? OFFSET ?
    """, (limit, offset)).fetchall()
    conn.close()
    return total, rows

def search_users(query, offset=0, limit=10):
    conn = get_conn()
    search_pattern = f"%{query}%"
    try:
        user_id = int(query)
        rows = conn.execute("""
            SELECT user_id, username, first_name, files_recv, is_banned, is_premium, premium_expiry,
                   first_seen, last_seen
            FROM users 
            WHERE user_id = ?
            ORDER BY last_seen DESC
        """, (user_id,)).fetchall()
        total = len(rows)
    except:
        rows = conn.execute("""
            SELECT user_id, username, first_name, files_recv, is_banned, is_premium, premium_expiry,
                   first_seen, last_seen
            FROM users 
            WHERE username LIKE ? OR CAST(user_id AS TEXT) LIKE ?
            ORDER BY last_seen DESC
            LIMIT ? OFFSET ?
        """, (search_pattern, search_pattern, limit, offset)).fetchall()
        count_row = conn.execute("""
            SELECT COUNT(*) FROM users 
            WHERE username LIKE ? OR CAST(user_id AS TEXT) LIKE ?
        """, (search_pattern, search_pattern)).fetchone()
        total = count_row[0] if count_row else 0
    conn.close()
    return total, rows

def get_user_full_details(user_id):
    conn = get_conn()
    row = conn.execute("""
        SELECT u.*, 
               (SELECT COUNT(*) FROM stats WHERE event='file_delivered' AND user_id=u.user_id) as total_downloads
        FROM users u
        WHERE u.user_id = ?
    """, (user_id,)).fetchone()
    conn.close()
    return row

def format_user_card(user):
    premium_status = "⭐ PREMIUM" if user["is_premium"] else "🆓 FREE"
    banned_status = "🚫 BANNED" if user["is_banned"] else "✅ ACTIVE"
    
    if user["premium_expiry"] and user["premium_expiry"] > 0 and user["is_premium"]:
        expiry_date = datetime.fromtimestamp(user["premium_expiry"]).strftime("%d %b %Y")
        premium_text = f"📅 Expires: {expiry_date}"
    elif user["is_premium"]:
        premium_text = "♾️ Lifetime Premium"
    else:
        premium_text = "❌ No Premium"
    
    first_seen = datetime.fromtimestamp(user["first_seen"]).strftime("%d %b %Y")
    last_seen = datetime.fromtimestamp(user["last_seen"]).strftime("%d %b %Y, %H:%M")
    
    username_display = f"@{user['username']}" if user['username'] else "No Username"
    
    return f"""
┌─────────────────────────┐
│  👤 <b>USER DETAILS</b>      │
└─────────────────────────┘

<b>🆔 ID:</b> <code>{user['user_id']}</code>
<b>📛 Name:</b> {esc(user['first_name'] or 'Unknown')}
<b>🔖 Username:</b> {username_display}

<b>📊 Statistics:</b>
• <b>Files Downloaded:</b> <code>{user['files_recv']}</code>
• <b>Total Downloads:</b> <code>{user.get('total_downloads', 0)}</code>

<b>⭐ Premium Status:</b> {premium_status}
• {premium_text}

<b>🚦 Account Status:</b> {banned_status}

<b>📅 Activity:</b>
• <b>First Seen:</b> {first_seen}
• <b>Last Seen:</b> {last_seen}
"""

# ─────────────────────────────────────────────
#  FILE HELPERS
# ─────────────────────────────────────────────
def save_files(key, file_list, ttl=0, max_hits=0, is_premium=0):
    expires = int(time.time()) + ttl * 3600 if ttl > 0 else 0
    conn = get_conn()
    conn.execute("DELETE FROM files WHERE key=?", (key,))
    for item in file_list:
        conn.execute("""INSERT INTO files (key,file_id,type,caption,label,expires,max_hits,is_premium) 
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (key, item[0], item[1], item[2], item[3], expires, max_hits, is_premium))
    conn.commit()
    conn.close()

def get_files(key):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM files WHERE key=? ORDER BY id", (key,)).fetchall()
    conn.close()
    return rows

def increment_hits(key):
    conn = get_conn()
    conn.execute("UPDATE files SET hits=hits+1 WHERE key=?", (key,))
    conn.commit()
    conn.close()

def get_file_hits(key):
    conn = get_conn()
    row = conn.execute("SELECT hits, max_hits FROM files WHERE key=? LIMIT 1", (key,)).fetchone()
    conn.close()
    return row["hits"] if row else 0, row["max_hits"] if row else 0

def delete_file_key(key):
    conn = get_conn()
    conn.execute("DELETE FROM files WHERE key=?", (key,))
    conn.commit()
    conn.close()

def delete_all_files():
    conn = get_conn()
    conn.execute("DELETE FROM files")
    conn.commit()
    conn.close()

def list_all_keys():
    conn = get_conn()
    rows = conn.execute(
        "SELECT key,label,type,hits,created,expires,max_hits,is_premium FROM files GROUP BY key ORDER BY created DESC"
    ).fetchall()
    conn.close()
    return rows

# ─────────────────────────────────────────────
#  STATS / LOG
# ─────────────────────────────────────────────
def log_event(event, user_id=None, detail=""):
    conn = get_conn()
    conn.execute("INSERT INTO stats (event,user_id,detail) VALUES (?,?,?)", (event, user_id, detail))
    conn.commit()
    conn.close()

def get_stats():
    conn = get_conn()
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_files = conn.execute("SELECT COUNT(DISTINCT key) FROM files").fetchone()[0]
    total_served = conn.execute("SELECT SUM(hits) FROM files").fetchone()[0] or 0
    banned_count = conn.execute("SELECT COUNT(*) FROM users WHERE is_banned=1").fetchone()[0]
    premium_count = conn.execute("SELECT COUNT(*) FROM users WHERE is_premium=1").fetchone()[0]
    today = int(datetime.now().replace(hour=0, minute=0, second=0).t