"""Account helpers for ClipCademy accounts."""

import hashlib
import hmac
import json
import logging
import re
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


_EMAIL = re.compile(r"^[^\s@]+@([^\s@]+)$")
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_LENGTH = 64
LOG = logging.getLogger(__name__)


def normalize_email(value):
    """Return a canonical email address; ownership is established by verification."""
    if not isinstance(value, str):
        raise ValueError("email address is invalid")
    address = value.strip()
    match = _EMAIL.fullmatch(address)
    if not match or "." not in match.group(1) or address.startswith("@"):
        raise ValueError("email address is invalid")
    return address.casefold()


def normalize_uva_email(value):
    """Compatibility alias for callers from the original UVA-only pilot."""
    return normalize_email(value)


def hash_password(password):
    """Return a salted scrypt record; the input password is never included."""
    if not isinstance(password, str) or len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N,
                           r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_LENGTH)
    return {"salt": salt.hex(), "digest": digest.hex()}


def verify_password(password, record):
    """Compare a password against a scrypt record without leaking timing data."""
    if not isinstance(password, str) or not isinstance(record, dict):
        return False
    try:
        salt = bytes.fromhex(record["salt"])
        expected = bytes.fromhex(record["digest"])
        if len(salt) != 16 or len(expected) != _SCRYPT_LENGTH:
            return False
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N,
                               r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_LENGTH)
    except (KeyError, TypeError, ValueError, MemoryError):
        return False
    return hmac.compare_digest(actual, expected)


def _utc(value=None):
    instant = value or datetime.now(timezone.utc)
    if isinstance(instant, str):
        instant = datetime.fromisoformat(instant.replace("Z", "+00:00"))
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_age(age):
    if type(age) is str and re.fullmatch(r"\d{1,3}", age.strip()):
        age = int(age.strip())
    if type(age) is not int or age < 18 or age > 120:
        raise ValueError("age must be 18 or older")
    return age


class AccountStore:
    """Small SQLite account store with file-backed email delivery for local use."""

    def __init__(self, db_path, email_dir=None, *, connection=None, lock=None, mail_delivery=None):
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.email_dir = Path(email_dir) if email_dir else db_path.parent / "outbox"
        self.mail_delivery = mail_delivery or self._deliver_local
        if mail_delivery is None:
            self.email_dir.mkdir(parents=True, exist_ok=True)
        self._owns_connection = connection is None
        self.db = connection if connection is not None else sqlite3.connect(str(db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = lock if lock is not None else threading.RLock()
        # Bound by the course API so teacher deletion can purge owned course data in
        # the same database transaction as the account row.
        self.owned_data_deleter = None
        self.owned_data_cleanup = None
        with self.lock, self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    password_salt TEXT NOT NULL,
                    password_digest TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('teacher','student')),
                    created_at TEXT NOT NULL,
                    age_confirmed_at TEXT,
                    verified_at TEXT,
                    deleted_at TEXT
                );
                CREATE TABLE IF NOT EXISTS account_tokens (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id),
                    purpose TEXT NOT NULL CHECK(purpose IN ('verify','reset','signin')),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS pilot_premium (
                    user_id TEXT PRIMARY KEY
                );
                CREATE INDEX IF NOT EXISTS account_tokens_user_purpose
                    ON account_tokens(user_id, purpose, expires_at);
                CREATE TABLE IF NOT EXISTS account_sessions (
                    session_hash TEXT PRIMARY KEY,
                    csrf_hash TEXT NOT NULL,
                    user_id TEXT NOT NULL REFERENCES users(user_id),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS account_sessions_user ON account_sessions(user_id);
                CREATE TABLE IF NOT EXISTS account_login_failures (
                    key_hash TEXT NOT NULL,
                    occurred REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS account_login_failures_time
                    ON account_login_failures(key_hash, occurred);
                CREATE TABLE IF NOT EXISTS account_signin_codes (
                    code_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS account_trusted_devices (
                    device_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_attempt_counts (
                    user_id TEXT PRIMARY KEY REFERENCES users(user_id),
                    attempts INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS anonymized_attempt_counts (
                    count_id INTEGER PRIMARY KEY,
                    attempts INTEGER NOT NULL,
                    deleted_at TEXT NOT NULL
                );
            """)
            user_columns = {row['name'] for row in self.db.execute('PRAGMA table_info(users)')}
            if 'age_confirmed_at' not in user_columns:
                self.db.execute('ALTER TABLE users ADD COLUMN age_confirmed_at TEXT')

    def close(self):
        if self._owns_connection:
            with self.lock:
                self.db.close()

    def user_by_email(self, email):
        email = normalize_email(email)
        with self.lock:
            row = self.db.execute("SELECT * FROM users WHERE email=? AND deleted_at IS NULL", (email,)).fetchone()
        return row

    def user_by_id(self, user_id):
        with self.lock:
            return self.db.execute("SELECT * FROM users WHERE user_id=? AND deleted_at IS NULL", (user_id,)).fetchone()

    def has_pilot_premium(self, user_id):
        with self.lock:
            return bool(self.db.execute('SELECT 1 FROM pilot_premium WHERE user_id=?', (user_id,)).fetchone())

    def set_pilot_premium(self, user_id, enabled):
        with self.lock, self.db:
            user = self.user_by_id(user_id)
            if not user or user['role'] != 'teacher' or not user['verified_at']:
                return False
            if enabled:
                self.db.execute('INSERT OR IGNORE INTO pilot_premium VALUES (?)', (user_id,))
            else:
                self.db.execute('DELETE FROM pilot_premium WHERE user_id=?', (user_id,))
            return True

    def user_count(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def _deliver_local(self, email, purpose, token, expires_at):
        message = {"to": email, "purpose": purpose, "token": token, "expires_at": expires_at}
        path = self.email_dir / f"{uuid.uuid4().hex}.json"
        path.write_text(json.dumps(message, ensure_ascii=False), encoding="utf-8")

    def last_local_email(self):
        files = sorted(self.email_dir.glob("*.json"), key=lambda path: path.stat().st_mtime_ns)
        if not files:
            raise LookupError("no local email has been written")
        return json.loads(files[-1].read_text(encoding="utf-8"))

    def _issue_token(self, user_id, email, purpose, lifetime):
        token = secrets.token_urlsafe(32)
        created = _utc()
        expires = _utc(datetime.now(timezone.utc) + lifetime)
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self.lock, self.db:
            self.db.execute("INSERT INTO account_tokens VALUES (?, ?, ?, ?, ?, NULL)",
                            (digest, user_id, purpose, created, expires))
        try:
            self.mail_delivery(email, purpose, token, expires)
        except OSError as error:
            with self.lock, self.db:
                self.db.execute("DELETE FROM account_tokens WHERE token_hash=? AND used_at IS NULL", (digest,))
            LOG.warning("account_mail_delivery_failed purpose=%s type=%s", purpose, type(error).__name__)
            return False
        return True

    def sign_up(self, email, password, display_name, role, age=None):
        email = normalize_email(email)
        _validate_age(age)
        if not isinstance(display_name, str) or not display_name.strip() or len(display_name.strip()) > 100:
            raise ValueError("display name must contain 1 to 100 characters")
        if role not in ("teacher", "student"):
            raise ValueError("role must be teacher or student")
        record = hash_password(password)
        user_id = str(uuid.uuid4())
        with self.lock, self.db:
            existing = self.db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone()
            if existing:
                return {"accepted": True}
            self.db.execute("INSERT INTO users (user_id,email,password_salt,password_digest,display_name,role,created_at,age_confirmed_at) "
                            "VALUES (?,?,?,?,?,?,?,?)",
                            (user_id, email, record["salt"], record["digest"], display_name.strip(), role, _utc(), _utc()))
        if not self._issue_token(user_id, email, "verify", timedelta(hours=24)):
            with self.lock, self.db:
                self.db.execute("DELETE FROM users WHERE user_id=? AND verified_at IS NULL", (user_id,))
        return {"accepted": True}

    def complete_profile(self, user_id, display_name, age=None):
        if not isinstance(display_name, str) or not display_name.strip() or len(display_name.strip()) > 100:
            raise ValueError("display name must contain 1 to 100 characters")
        with self.lock:
            user = self.user_by_id(user_id)
        if not user:
            raise ValueError("account no longer exists")
        age_confirmed_at = user['age_confirmed_at']
        if not age_confirmed_at:
            _validate_age(age)
            age_confirmed_at = _utc()
        with self.lock, self.db:
            self.db.execute("UPDATE users SET display_name=?, age_confirmed_at=? WHERE user_id=? AND deleted_at IS NULL",
                            (display_name.strip(), age_confirmed_at, user_id))
        return self.user_by_id(user_id)

    def verify_email(self, token, now=None):
        if not isinstance(token, str) or not token:
            return False
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        current = _utc(now)
        # Opening an unexpired link again still confirms: mail scanners (Microsoft Safe Links) open it before the person
        # does. Confirming is idempotent, so unlike a reset link it doesn't need to be single-use.
        with self.lock, self.db:
            row = self.db.execute("SELECT t.user_id, t.used_at FROM account_tokens t JOIN users u ON u.user_id=t.user_id "
                                  "WHERE t.token_hash=? AND t.purpose='verify' AND t.expires_at > ? "
                                  "AND u.deleted_at IS NULL", (digest, current)).fetchone()
            if not row:
                return False
            if row["used_at"] is None:
                self.db.execute("UPDATE account_tokens SET used_at=? WHERE token_hash=?", (current, digest))
            self.db.execute("UPDATE users SET verified_at=COALESCE(verified_at, ?) WHERE user_id=?",
                            (current, row["user_id"]))
            return True

    def resend_verification(self, email):
        """Email a fresh link to an unconfirmed account; the answer never says whether the account exists."""
        try:
            email = normalize_email(email)
        except ValueError:
            return {"accepted": True}
        with self.lock:
            user = self.db.execute("SELECT user_id FROM users WHERE email=? AND verified_at IS NULL "
                                   "AND deleted_at IS NULL", (email,)).fetchone()
        if user:
            self._issue_token(user["user_id"], email, "verify", timedelta(hours=24))
        return {"accepted": True}

    def request_password_reset(self, email):
        try:
            email = normalize_email(email)
        except ValueError:
            return {"accepted": True}
        with self.lock:
            user = self.db.execute("SELECT user_id,email FROM users WHERE email=? AND verified_at IS NOT NULL "
                                   "AND deleted_at IS NULL", (email,)).fetchone()
        if user:
            self._issue_token(user["user_id"], email, "reset", timedelta(hours=1))
        return {"accepted": True}

    def reset_password(self, token, password, now=None):
        try:
            new_record = hash_password(password)
        except ValueError:
            return False
        if not isinstance(token, str) or not token:
            return False
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        current = _utc(now)
        with self.lock, self.db:
            row = self.db.execute("SELECT user_id FROM account_tokens WHERE token_hash=? AND purpose='reset' "
                                  "AND used_at IS NULL AND expires_at>?", (digest, current)).fetchone()
            if not row:
                return False
            self.db.execute("UPDATE account_tokens SET used_at=? WHERE token_hash=?", (current, digest))
            self.db.execute("UPDATE users SET password_salt=?,password_digest=? WHERE user_id=? AND deleted_at IS NULL",
                            (new_record["salt"], new_record["digest"], row["user_id"]))
            self.db.execute("DELETE FROM account_sessions WHERE user_id=?", (row["user_id"],))
            return True

    def authenticate(self, email, password):
        try:
            email = normalize_email(email)
        except ValueError:
            return None
        with self.lock:
            user = self.db.execute("SELECT * FROM users WHERE email=? AND deleted_at IS NULL AND verified_at IS NOT NULL",
                                   (email,)).fetchone()
        if not user:
            return None
        record = {"salt": user["password_salt"], "digest": user["password_digest"]}
        return user if verify_password(password, record) else None

    @staticmethod
    def _session_csrf(token):
        return hmac.new(token.encode(), b'clipcademy:account-csrf:v1', hashlib.sha256).hexdigest()

    def create_session(self, user_id, lifetime=timedelta(hours=8)):
        session_token = secrets.token_urlsafe(32)
        csrf_token = self._session_csrf(session_token)
        created = _utc()
        expires = _utc(datetime.now(timezone.utc) + lifetime)
        with self.lock, self.db:
            self.db.execute("INSERT INTO account_sessions VALUES (?, ?, ?, ?, ?)",
                            (hashlib.sha256(session_token.encode()).hexdigest(),
                             hashlib.sha256(csrf_token.encode()).hexdigest(), user_id, created, expires))
        return {"session_token": session_token, "csrf_token": csrf_token, "expires_at": expires}

    def session(self, token, now=None):
        if not isinstance(token, str) or not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            return self.db.execute("SELECT s.user_id,s.csrf_hash,s.created_at,s.expires_at,u.email,u.display_name,u.role,u.age_confirmed_at "
                                   "FROM account_sessions s JOIN users u ON u.user_id=s.user_id "
                                   "WHERE s.session_hash=? AND s.expires_at>? AND u.deleted_at IS NULL",
                                   (digest, _utc(now))).fetchone()

    def revoke_session(self, token):
        if not isinstance(token, str) or not token:
            return False
        with self.lock, self.db:
            cursor = self.db.execute("DELETE FROM account_sessions WHERE session_hash=?",
                                     (hashlib.sha256(token.encode()).hexdigest(),))
            return cursor.rowcount == 1

    def restore_csrf(self, token, session):
        csrf = self._session_csrf(token)
        digest = hashlib.sha256(csrf.encode()).hexdigest()
        if not hmac.compare_digest(digest, session['csrf_hash']):
            # Earlier sessions used a random value. Upgrade that session once, without changing its cookie.
            with self.lock, self.db:
                self.db.execute('UPDATE account_sessions SET csrf_hash=? WHERE session_hash=? AND csrf_hash=?',
                                (digest, hashlib.sha256(token.encode()).hexdigest(), session['csrf_hash']))
        return csrf

    def revoke_user_sessions(self, user_id):
        with self.lock, self.db:
            self.db.execute("DELETE FROM account_sessions WHERE user_id=?", (user_id,))

    @staticmethod
    def _rate_key(value):
        return hashlib.sha256(str(value).encode("utf-8")).hexdigest()

    def signin_limited(self, email, ip, now_epoch=None):
        current = now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp()
        keys = (self._rate_key("email:" + str(email).strip().casefold()), self._rate_key("ip:" + str(ip)))
        with self.lock:
            return any(self.db.execute("SELECT COUNT(*) FROM account_login_failures WHERE key_hash=? AND occurred>?",
                                       (key, current - 900)).fetchone()[0] >= 5 for key in keys)

    def record_signin_failure(self, email, ip, now_epoch=None):
        current = now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp()
        keys = (self._rate_key("email:" + str(email).strip().casefold()), self._rate_key("ip:" + str(ip)))
        with self.lock, self.db:
            self.db.executemany("INSERT INTO account_login_failures(key_hash,occurred) VALUES (?,?)",
                                ((key, current) for key in keys))
            self.db.execute("DELETE FROM account_login_failures WHERE occurred<?", (current - 900,))

    def clear_signin_failures(self, email, ip):
        keys = (self._rate_key("email:" + str(email).strip().casefold()), self._rate_key("ip:" + str(ip)))
        with self.lock, self.db:
            self.db.executemany("DELETE FROM account_login_failures WHERE key_hash=?", ((key,) for key in keys))

    def begin_signin(self, user_id, email):
        code = f"{secrets.randbelow(1_000_000):06d}"
        created = _utc()
        expires = _utc(datetime.now(timezone.utc) + timedelta(minutes=10))
        with self.lock, self.db:
            self.db.execute("DELETE FROM account_signin_codes WHERE user_id=? AND used_at IS NULL", (user_id,))
            self.db.execute("INSERT INTO account_signin_codes(code_hash,user_id,created_at,expires_at) VALUES (?,?,?,?)",
                            (hashlib.sha256(code.encode()).hexdigest(), user_id, created, expires))
        self.mail_delivery(email, "signin", code, expires)

    def verify_signin_code(self, email, code, now=None):
        try:
            email = normalize_email(email)
        except ValueError:
            return None
        if not isinstance(code, str) or not re.fullmatch(r"\d{6}", code):
            return None
        current = _utc(now)
        digest = hashlib.sha256(code.encode()).hexdigest()
        with self.lock, self.db:
            user = self.db.execute("SELECT user_id FROM users WHERE email=? AND verified_at IS NOT NULL "
                                   "AND deleted_at IS NULL", (email,)).fetchone()
            if not user:
                return None
            row = self.db.execute("SELECT * FROM account_signin_codes WHERE user_id=? AND used_at IS NULL "
                                  "AND expires_at>? ORDER BY created_at DESC LIMIT 1", (user["user_id"], current)).fetchone()
            if not row:
                return None
            if not hmac.compare_digest(row["code_hash"], digest):
                attempts = row["attempts"] + 1
                self.db.execute("UPDATE account_signin_codes SET attempts=?,used_at=? WHERE code_hash=?",
                                (attempts, current if attempts >= 5 else None, row["code_hash"]))
                return None
            self.db.execute("UPDATE account_signin_codes SET used_at=? WHERE code_hash=?", (current, row["code_hash"]))
            return user["user_id"]

    def remember_device(self, user_id, token, lifetime=timedelta(days=30)):
        created = _utc()
        expires = _utc(datetime.now(timezone.utc) + lifetime)
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO account_trusted_devices VALUES (?,?,?,?)",
                            (hashlib.sha256(token.encode()).hexdigest(), user_id, created, expires))

    def trusted_device_user(self, email, token, now=None):
        try:
            email = normalize_email(email)
        except ValueError:
            return None
        if not isinstance(token, str) or not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            row = self.db.execute("SELECT d.user_id FROM account_trusted_devices d JOIN users u USING(user_id) "
                                  "WHERE d.device_hash=? AND d.expires_at>? AND u.email=? "
                                  "AND u.deleted_at IS NULL AND u.verified_at IS NOT NULL",
                                  (digest, _utc(now), email)).fetchone()
        return row["user_id"] if row else None

    def record_attempt_count(self, user_id, count=1):
        if type(count) is not int or count < 0:
            raise ValueError("attempt count must be a non-negative integer")
        with self.lock, self.db:
            self.db.execute("INSERT INTO account_attempt_counts(user_id,attempts) VALUES (?,?) "
                            "ON CONFLICT(user_id) DO UPDATE SET attempts=attempts+excluded.attempts",
                            (user_id, count))

    def anonymized_attempt_total(self):
        with self.lock:
            return self.db.execute("SELECT COALESCE(SUM(attempts),0) FROM anonymized_attempt_counts").fetchone()[0]

    def delete_account(self, user_id):
        deleted = _utc()
        owned_data = []
        with self.lock, self.db:
            user = self.db.execute("SELECT email FROM users WHERE user_id=? AND deleted_at IS NULL", (user_id,)).fetchone()
            if not user:
                return False
            if self.owned_data_deleter:
                owned_data = self.owned_data_deleter(user_id) or []
            attempts = self.db.execute("SELECT attempts FROM account_attempt_counts WHERE user_id=?",
                                       (user_id,)).fetchone()
            attempt_count = attempts[0] if attempts else 0
            tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'class_memberships' in tables:
                self.db.execute("DELETE FROM class_memberships WHERE user_id=?", (user_id,))
            if 'feedback' in tables:
                self.db.execute("DELETE FROM feedback WHERE user_id=?", (user_id,))
            if 'course_sessions' in tables:
                sessions = "SELECT session_id FROM course_sessions WHERE user_id=?"
                if 'course_clip_views' in tables:
                    self.db.execute(f"DELETE FROM course_clip_views WHERE session_id IN ({sessions})", (user_id,))
                attempt_count += self.db.execute(
                    f"DELETE FROM course_attempts WHERE session_id IN ({sessions})", (user_id,)).rowcount
                self.db.execute(f"DELETE FROM course_progress WHERE session_id IN ({sessions})", (user_id,))
                self.db.execute("DELETE FROM course_sessions WHERE user_id=?", (user_id,))
            if attempt_count:
                self.db.execute("INSERT INTO anonymized_attempt_counts(attempts,deleted_at) VALUES (?,?)",
                                (attempt_count, deleted))
            for table in ("account_sessions", "account_tokens", "account_signin_codes",
                          "account_trusted_devices", "account_attempt_counts", "pilot_premium"):
                self.db.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
            self.db.execute("DELETE FROM account_login_failures WHERE key_hash=?",
                            (self._rate_key("email:" + user["email"]),))
            self.db.execute("DELETE FROM users WHERE user_id=?", (user_id,))
        if owned_data and self.owned_data_cleanup:
            self.owned_data_cleanup(owned_data)
        return True
