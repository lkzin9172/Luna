import sqlite3
from threading import RLock

class Database:
    def __init__(self, path):
        self.path = path
        self.lock = RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init()

    def _init(self):
        with self.lock, self.conn:
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS settings(guild_id INTEGER, key TEXT, value TEXT, PRIMARY KEY(guild_id,key));
            CREATE TABLE IF NOT EXISTS keys(key TEXT PRIMARY KEY, guild_id INTEGER, expires_at TEXT, max_uses INTEGER, uses INTEGER DEFAULT 0, revoked INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS key_users(key TEXT, user_id INTEGER, PRIMARY KEY(key,user_id));
            CREATE TABLE IF NOT EXISTS queue_entries(queue_key TEXT, user_id INTEGER, display_name TEXT, avatar_url TEXT, price REAL, style TEXT, mode TEXT, size TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(queue_key,user_id));
            CREATE TABLE IF NOT EXISTS wins(guild_id INTEGER, user_id INTEGER, wins INTEGER DEFAULT 0, PRIMARY KEY(guild_id,user_id));
            CREATE TABLE IF NOT EXISTS mediators(guild_id INTEGER, user_id INTEGER, count INTEGER DEFAULT 0, PRIMARY KEY(guild_id,user_id));
            """)

    def set_setting(self, guild_id, key, value):
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO settings VALUES(?,?,?) ON CONFLICT(guild_id,key) DO UPDATE SET value=excluded.value", (guild_id,key,value))

    def get_setting(self, guild_id, key):
        with self.lock:
            row = self.conn.execute("SELECT value FROM settings WHERE guild_id=? AND key=?", (guild_id,key)).fetchone()
            return row["value"] if row else None

    def create_key(self, key, guild_id, expires_at, max_uses):
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO keys(key,guild_id,expires_at,max_uses) VALUES(?,?,?,?)", (key,guild_id,expires_at,max_uses))

    def activate_key(self, key, guild_id, user_id):
        from datetime import datetime, timezone
        with self.lock, self.conn:
            row = self.conn.execute("SELECT * FROM keys WHERE key=? AND guild_id=?", (key,guild_id)).fetchone()
            if not row: return "missing"
            if row["revoked"]: return "revoked"
            if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc): return "expired"
            exists = self.conn.execute("SELECT 1 FROM key_users WHERE key=? AND user_id=?", (key,user_id)).fetchone()
            if exists: return "ok"
            if row["uses"] >= row["max_uses"]: return "used"
            self.conn.execute("INSERT INTO key_users VALUES(?,?)", (key,user_id))
            self.conn.execute("UPDATE keys SET uses=uses+1 WHERE key=?", (key,))
            return "ok"

    def revoke_key(self, key):
        with self.lock, self.conn:
            self.conn.execute("UPDATE keys SET revoked=1 WHERE key=?", (key,))

    def queue_add(self, key, user_id, name, avatar, price, style, mode, size):
        with self.lock, self.conn:
            self.conn.execute("INSERT OR IGNORE INTO queue_entries(queue_key,user_id,display_name,avatar_url,price,style,mode,size) VALUES(?,?,?,?,?,?,?,?)",
                              (key,user_id,name,avatar,price,style,mode,size))

    def queue_get(self, key):
        with self.lock:
            return self.conn.execute("SELECT * FROM queue_entries WHERE queue_key=? ORDER BY created_at", (key,)).fetchall()

    def queue_remove(self, key, user_id):
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM queue_entries WHERE queue_key=? AND user_id=?", (key,user_id))

    def queue_count_prefix(self, prefix):
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) n FROM queue_entries WHERE queue_key LIKE ?", (prefix+"%",)).fetchone()["n"]

    def queue_clear_prefix(self, prefix):
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM queue_entries WHERE queue_key LIKE ?", (prefix+"%",))

    def add_win(self, guild_id, user_id):
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO wins VALUES(?,?,1) ON CONFLICT(guild_id,user_id) DO UPDATE SET wins=wins+1", (guild_id,user_id))

    def get_wins(self, guild_id, user_id):
        with self.lock:
            row = self.conn.execute("SELECT wins FROM wins WHERE guild_id=? AND user_id=?", (guild_id,user_id)).fetchone()
            return row["wins"] if row else 0

    def top_wins(self, guild_id, limit):
        with self.lock:
            return self.conn.execute("SELECT user_id,wins FROM wins WHERE guild_id=? ORDER BY wins DESC LIMIT ?", (guild_id,limit)).fetchall()

    def add_mediator(self, guild_id, user_id, amount):
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO mediators VALUES(?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET count=count+excluded.count", (guild_id,user_id,amount))

    def top_mediators(self, guild_id, limit):
        with self.lock:
            return self.conn.execute("SELECT user_id,count FROM mediators WHERE guild_id=? ORDER BY count DESC LIMIT ?", (guild_id,limit)).fetchall()
