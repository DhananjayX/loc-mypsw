# loc-mypsw

A small password manager for the Linux desktop. It keeps your user IDs and
passwords in one file on your own computer and never connects to the internet.

## Features

- Add a user ID, password and optional comment without unlocking.
- Show all passwords with one master password. They hide again after 60 seconds.
- Copy a password or delete an entry while the passwords are shown.
- Search by user ID or comment, and click a comment to edit it.
- See when each entry was added or its password last copied.
- Change the master password at any time.
- Save an optional hint, shown after 5 wrong tries.

## Install and run

You need Python 3 and GTK 3. On Ubuntu or Debian:

```bash
sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 python3-cryptography
git clone https://github.com/DhananjayX/loc-mypsw.git
cd loc-mypsw
./app.py
```

The first time you run it, you choose a master password of at least 8
characters. It can't be only digits unless it has 16 or more.

**If you forget the master password, your saved passwords can't be recovered.**

## Where your data is stored

Everything is in one file, outside this repository:

```
~/.local/share/loc-mypsw/vault.json
```

To back it up, copy it somewhere private, ideally on another drive:

```bash
cp -p ~/.local/share/loc-mypsw/vault.json ~/vault-backup.json
```

To restore it, close the app and copy the backup over the original. Never commit
a vault file to git.

## Security

- Each password is encrypted with a 3072-bit RSA public key (OAEP, SHA-256),
  which is why adding one needs no unlock.
- The matching private key is encrypted with a key derived from the master
  password using scrypt. The master password itself is never stored.
- The vault file can be read only by your Linux user.

Know the limits:

- **User IDs, comments, dates and the hint are not encrypted.** Don't put secrets
  in them.
- A copied password stays on the clipboard until something else replaces it.
- This is a personal project and has not had an independent security audit.

## Files

| File | Purpose |
|---|---|
| `app.py` | Starts the app and handles the first-time setup |
| `main_window.py` | Main window: list, search and buttons |
| `password_dialog.py` | Asks for the master password |
| `vault.py` | Encryption and storage, with no UI code |
