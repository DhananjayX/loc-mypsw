#!/usr/bin/python3

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from main_window import MainWindow
from password_dialog import CHOOSE_MESSAGE, PasswordDialog
from vault import Vault, VaultError


def set_up_vault(vault):
    """First run: choose the master password. Returns False if cancelled."""
    dialog = PasswordDialog(
        None,
        "Create your master password",
        f"{CHOOSE_MESSAGE} You only do this once. Adding passwords never "
        "needs it; seeing them does. If you forget it, they can't be recovered.",
        confirm=True,
    )
    try:
        while True:
            master_password = dialog.ask()
            if master_password is None:
                return False
            try:
                vault.create(master_password, dialog.get_hint())
                return True
            except VaultError as error:
                dialog.show_error(str(error))
    finally:
        dialog.destroy()


def main():
    vault = Vault()
    if not vault.exists() and not set_up_vault(vault):
        return
    window = MainWindow(vault)
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
