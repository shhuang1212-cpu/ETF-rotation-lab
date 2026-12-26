"""Optional passphrase-protected portable backup using AES-GCM + scrypt.
The cloud demo does not store a passphrase. Never use plaintext for real data.
"""
import os
from .ledger import export_model,import_model
MAGIC=b"WOS2-AESGCM-1\n"
LIMIT=5_000_000

def available():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return True
    except ImportError:return False

def _key(password,salt):
    if not isinstance(password,str) or not 12<=len(password)<=200:raise ValueError("請使用 12–200 字元的獨立備份密語")
    try:
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    except ImportError:raise ValueError("加密元件尚未安裝；不會轉用不安全的做法") from None
    return Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(password.encode("utf-8"))

def encrypt_backup(m,password):
    raw=export_model(m)
    if len(raw)>LIMIT:raise ValueError("備份超過 5 MB")
    salt=os.urandom(16); nonce=os.urandom(12)
    key=_key(password,salt)
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return MAGIC+salt+nonce+AESGCM(key).encrypt(nonce,raw,MAGIC)

def decrypt_backup(raw,password):
    if not raw.startswith(MAGIC) or not len(MAGIC)+44<=len(raw)<=LIMIT+len(MAGIC)+44:
        raise ValueError("不是支援的加密備份格式")
    salt=raw[len(MAGIC):len(MAGIC)+16];nonce=raw[len(MAGIC)+16:len(MAGIC)+28]
    key=_key(password,salt)
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    try:plain=AESGCM(key).decrypt(nonce,raw[len(MAGIC)+28:],MAGIC)
    except InvalidTag:raise ValueError("密語錯誤或備份已被修改，未還原") from None
    return import_model(plain)
