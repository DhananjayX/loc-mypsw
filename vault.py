"""Encrypted storage for user IDs and passwords. Contains no UI code.

Each password is encrypted with an RSA public key, so adding needs no unlock.
The matching private key is itself encrypted with a key derived from the master
password (scrypt). The master password is never stored.

User IDs, comments, dates and the hint are not encrypted.
"""

import base64
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

DEFAULT_PATH = Path.home() / ".local/share/loc-mypsw/vault.json"
MIN_LENGTH = 8
MIN_LENGTH_DIGITS_ONLY = 16  # digits alone are much easier to guess
MAX_PASSWORD_BYTES = 300  # limit of a 3072-bit RSA key


class VaultError(Exception):
    """A problem whose message can be shown to the user."""


class WrongPasswordError(VaultError):
    pass


class Vault:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)

    def exists(self):
        return self.path.exists()

    def create(self, master_password, hint=""):
        if self.exists():
            raise VaultError("A vault already exists.")
        private_key = rsa.generate_private_key(65537, 3072, default_backend())
        private_bytes = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        self._save({
            "version": 1,
            **self._lock(private_bytes, master_password, hint),
            "public_key": self._public_text(private_key.public_key()),
            "entries": [],
        })

    def check_master_password(self, master_password):
        """Raise WrongPasswordError if the master password is wrong."""
        self._unlock(self._load(), master_password)

    def hint(self):
        return self._load().get("hint", "")

    def change_master_password(self, old_password, new_password, hint=""):
        """Lock the same private key with a new password. Entries are unchanged."""
        data = self._load()
        private_bytes = self._unlock(data, old_password)
        data.update(self._lock(private_bytes, new_password, hint))
        self._save(data)

    def entries(self):
        """Return everything except the passwords. "key" identifies an entry."""
        return [
            {
                "key": entry["password"],  # encrypted text, unique per entry
                "user_id": entry["user_id"],
                "comment": entry.get("comment", ""),
                "last_used": entry.get("last_used", ""),
            }
            for entry in self._load()["entries"]
        ]

    def add(self, user_id, password, comment=""):
        if not user_id or not password:
            raise VaultError("Enter both a user ID and a password.")
        if len(password.encode()) > MAX_PASSWORD_BYTES:
            raise VaultError("That password is too long.")

        data = self._load()
        public_key = serialization.load_pem_public_key(
            data["public_key"].encode(), default_backend()
        )
        encrypted = public_key.encrypt(password.encode(), self._padding(user_id))
        data["entries"].append({
            "user_id": user_id,
            "password": base64.b64encode(encrypted).decode(),
            "comment": comment,
            "last_used": self._now(),
        })
        self._save(data)

    def mark_used(self, key):
        """Set an entry's date to now and return it."""
        now = self._now()
        self._update(key, "last_used", now)
        return now

    def set_comment(self, key, comment):
        self._update(key, "comment", comment)

    def delete(self, key):
        data = self._load()
        remaining = [e for e in data["entries"] if e["password"] != key]
        if len(remaining) == len(data["entries"]):
            raise VaultError("That entry no longer exists.")
        data["entries"] = remaining
        self._save(data)

    def _update(self, key, field, value):
        data = self._load()
        for entry in data["entries"]:
            if entry["password"] == key:
                entry[field] = value
                self._save(data)
                return
        raise VaultError("That entry no longer exists.")

    @staticmethod
    def _now():
        return datetime.now().strftime("%Y-%m-%d %H:%M")

    def decrypt_all(self, master_password):
        """Return a dict of entry key -> password."""
        data = self._load()
        private_key = serialization.load_pem_private_key(
            self._unlock(data, master_password), None, default_backend()
        )
        if self._public_text(private_key.public_key()) != data["public_key"]:
            raise VaultError("The vault file has been tampered with.")
        try:
            return {
                entry["password"]: private_key.decrypt(
                    base64.b64decode(entry["password"]),
                    self._padding(entry["user_id"]),
                ).decode()
                for entry in data["entries"]
            }
        except ValueError:
            raise VaultError("The vault file is damaged or was changed.") from None

    def _lock(self, private_bytes, master_password, hint):
        """Encrypt the private key. Returns the fields to save."""
        # Checked only when setting it, so older 6-digit PINs still unlock.
        if len(master_password) < MIN_LENGTH:
            raise VaultError(f"Use at least {MIN_LENGTH} characters.")
        if master_password.isdigit() and len(master_password) < MIN_LENGTH_DIGITS_ONLY:
            raise VaultError("Don't use only digits. Add letters or symbols.")
        if master_password.casefold() in hint.casefold():
            raise VaultError("The hint must not contain the master password.")
        salt = os.urandom(16)
        locked_key = Fernet(self._derive_key(master_password, salt)).encrypt(private_bytes)
        return {
            "salt": base64.b64encode(salt).decode(),
            "locked_private_key": locked_key.decode(),
            "hint": hint,
        }

    def _unlock(self, data, master_password):
        """Return the decrypted private key."""
        key = self._derive_key(master_password, base64.b64decode(data["salt"]))
        try:
            return Fernet(key).decrypt(data["locked_private_key"].encode())
        except InvalidToken:
            raise WrongPasswordError("Wrong master password.") from None

    @staticmethod
    def _derive_key(master_password, salt):
        # Deliberately slow and memory-hungry (128 MB) to hinder guessing.
        kdf = Scrypt(salt, 32, 2**17, 8, 1, default_backend())
        return base64.urlsafe_b64encode(kdf.derive(master_password.encode()))

    @staticmethod
    def _padding(user_id):
        # The label ties each password to its user ID, so they can't be swapped.
        return padding.OAEP(
            padding.MGF1(hashes.SHA256()), hashes.SHA256(), user_id.encode()
        )

    @staticmethod
    def _public_text(public_key):
        return public_key.public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()

    def _load(self):
        return json.loads(self.path.read_text())

    def _save(self, data):
        # Write a new file, then swap it in, so a crash can't leave half a vault.
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=self.path.parent)  # owner-only (0600)
        try:
            with os.fdopen(fd, "w") as file:
                json.dump(data, file, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_name, self.path)
        except BaseException:
            os.unlink(temp_name)
            raise
