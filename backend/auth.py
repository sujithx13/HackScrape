import hashlib
import hmac
import secrets
import time
from .db import db


def hash_password(password):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)
    return salt.hex()+':'+key.hex()


def verify_password(password, stored):
    try:
        salt, key = stored.split(':')
        derived = hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1)
        return hmac.compare_digest(derived.hex(),key)
    except (ValueError,TypeError): return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def find_admin(token):
    if not token: return None
    with db() as con:
        row = con.execute('SELECT a.id,a.email,a.name FROM sessions s JOIN admins a ON s.admin_id=a.id WHERE s.token_hash=? AND s.expires>?',
                          (token_hash(token),time.time())).fetchone()
    return dict(row) if row else None
