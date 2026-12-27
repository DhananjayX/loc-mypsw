import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from password_dialog import CHOOSE_MESSAGE, PasswordDialog
from vault import VaultError, WrongPasswordError

HIDDEN = "******"
AUTO_HIDE_SECONDS = 60
WRONG_TRIES_BEFORE_HINT = 5
ENTER_MESSAGE = (
    "Enter your current master password. "
    "If you haven't changed it yet, this is your 6-digit PIN."
)

# Columns of the list. KEY is not displayed.
KEY, USER_ID, PASSWORD, COMMENT, LAST_USED = range(5)


class MainWindow(Gtk.Window):
    """Add user IDs and passwords, and show them after unlocking."""

    # Everything is scoped to .main so dialogs keep the normal system look.
    CSS = b"""
    .main { background-image: linear-gradient(135deg, #1B2A41, #324A6D 60%, #3E6C8F); }
    .main label { color: #E8EEF5; }
    .main .title { font-size: 20px; font-weight: bold; }

    .main entry {
        background-color: #F5F8FB; background-image: none; color: #1B2A41;
        border: 1px solid #5B7694; border-radius: 6px; box-shadow: none;
        padding: 4px 10px; caret-color: #1B2A41;
    }
    .main entry:focus { border-color: #7DB9E8; }

    .main button {
        background-color: #4A6A8F; background-image: none;
        border: 1px solid #6C8AAC; border-radius: 6px;
        box-shadow: none; text-shadow: none; padding: 6px 14px;
    }
    .main button:hover { background-color: #5B80AB; }
    .main button:disabled { background-color: #34495F; border-color: #465D77; }
    .main button:disabled label { color: #8FA3B8; }

    .main scrolledwindow { border: 1px solid #5B7694; }
    .main treeview.view { background-color: #F5F8FB; color: #1B2A41; }
    .main treeview.view:selected { background-color: #2F6FA8; color: #FFFFFF; }
    .main treeview.view header button {
        background-color: #DCE5EE; border-radius: 0; border-color: #C3D0DD;
    }
    .main treeview.view header button label { color: #1B2A41; font-weight: bold; }
    """

    def __init__(self, vault, width=850, height=750):
        super().__init__(title="My Passwords")
        self.vault = vault
        self.revealed = False
        self.passwords = {}  # entry key -> password, filled only while revealed
        self.hide_timer = None
        self.wrong_tries = 0
        self.set_default_size(width, min(height, self._usable_screen_height()))
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_decorated(False)  # no title bar, so no close/minimize on top
        self.get_style_context().add_class("main")
        self.background = None
        self.set_app_paintable(True)  # we paint the background ourselves
        self.connect("draw", self._on_draw)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_background_pressed)
        self.connect("destroy", lambda _: self._stop_timer())

        self._apply_style()
        self._build_layout()
        self.hide_passwords()

    @staticmethod
    def _usable_screen_height():
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        return int(monitor.get_workarea().height * 0.9)

    def _apply_style(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(self.CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _on_draw(self, _widget, context):
        """Paint the CSS gradient from a cached picture.

        GTK can draw a gradient wrongly when repainting only part of a window.
        """
        size = (self.get_allocated_width(), self.get_allocated_height())
        if self.background is None or self.background[0] != size:
            scale = self.get_scale_factor()
            picture = cairo.ImageSurface(
                cairo.FORMAT_RGB24, size[0] * scale, size[1] * scale
            )
            picture.set_device_scale(scale, scale)  # stay sharp on HiDPI screens
            Gtk.render_background(
                self.get_style_context(), cairo.Context(picture), 0, 0, *size
            )
            self.background = (size, picture)
        context.set_source_surface(self.background[1], 0, 0)
        context.paint()
        return False  # let GTK draw the buttons, boxes and list on top

    # --- layout ---

    def _build_layout(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=20)
        box.pack_start(self._create_title_row(), False, False, 0)
        box.pack_start(self._create_add_row(), False, False, 0)
        self.status = Gtk.Label(xalign=0)
        box.pack_start(self.status, False, False, 0)
        box.pack_start(self._create_list(), True, True, 0)
        box.pack_start(self._create_bottom_buttons(), False, False, 0)
        self.add(box)

    def _create_title_row(self):
        title = Gtk.Label(label="My Passwords", xalign=0)
        title.get_style_context().add_class("title")
        self.search_entry = Gtk.SearchEntry(
            placeholder_text="Search user ID or comment", width_chars=30
        )
        self.search_entry.connect("changed", lambda _: self._fill_list())
        self.search_entry.connect("stop-search", lambda entry: entry.set_text(""))
        row = Gtk.Box(spacing=10)
        row.pack_start(title, True, True, 0)
        row.pack_end(self.search_entry, False, False, 0)
        return row

    def _create_add_row(self):
        self.user_entry = Gtk.Entry(placeholder_text="User ID")
        self.password_entry = Gtk.Entry(placeholder_text="Password")
        self.password_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.comment_entry = Gtk.Entry(placeholder_text="Comment (optional)")
        for entry in (self.password_entry, self.comment_entry):
            entry.connect("activate", self._on_add_clicked)
        self.add_button = Gtk.Button(label="Add")
        self.add_button.connect("clicked", self._on_add_clicked)

        row = Gtk.Box(spacing=10)
        row.pack_start(self.user_entry, True, True, 0)
        row.pack_start(self.password_entry, True, True, 0)
        row.pack_start(self.comment_entry, True, True, 0)
        row.pack_start(self.add_button, False, False, 0)
        return row

    def _create_list(self):
        self.store = Gtk.ListStore(str, str, str, str, str)
        self.view = Gtk.TreeView(model=self.store, enable_search=False)
        for index, title in (
            (USER_ID, "User ID"),
            (PASSWORD, "Password"),
            (COMMENT, "Comment"),
            (LAST_USED, "Last used"),
        ):
            cell = Gtk.CellRendererText()
            if index == COMMENT:
                cell.set_property("editable", True)
                cell.connect("edited", self._on_comment_edited)
            column = Gtk.TreeViewColumn(title, cell, text=index)
            column.set_expand(index != LAST_USED)
            column.set_resizable(True)
            self.view.append_column(column)
        self.view.get_selection().connect("changed", self._update_row_buttons)
        scroller = Gtk.ScrolledWindow(overlay_scrolling=False)  # visible scrollbar
        scroller.add(self.view)
        return scroller

    def _create_bottom_buttons(self):
        self.show_button = Gtk.Button()
        self.show_button.connect("clicked", self._on_show_clicked)
        self.copy_button = Gtk.Button(label="Copy password", sensitive=False)
        self.copy_button.connect("clicked", self._on_copy_clicked)
        self.delete_button = Gtk.Button(label="Delete", sensitive=False)
        self.delete_button.connect("clicked", self._on_delete_clicked)
        self.change_master_button = Gtk.Button(label="Change master password")
        self.change_master_button.connect("clicked", self._on_change_master_clicked)
        self.close_button = Gtk.Button(label="Close")
        self.close_button.connect("clicked", lambda _: self.destroy())
        row = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        row.add(self.show_button)
        row.add(self.copy_button)
        row.add(self.delete_button)
        row.add(self.change_master_button)
        row.add(self.close_button)
        return row

    # --- actions ---

    def _on_background_pressed(self, _widget, event):
        """Drag the window by any empty area (buttons and boxes work as usual)."""
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button != 1:
            return False
        self.begin_move_drag(
            event.button, int(event.x_root), int(event.y_root), event.time
        )
        return True

    def _on_add_clicked(self, _widget):
        user_id = self.user_entry.get_text().strip()
        try:
            self.vault.add(
                user_id,
                self.password_entry.get_text(),
                self.comment_entry.get_text().strip(),
            )
        except (VaultError, OSError) as error:
            self.status.set_text(str(error))
            return
        self.user_entry.set_text("")
        self.password_entry.set_text("")
        self.comment_entry.set_text("")
        self.search_entry.set_text("")  # so the new entry is visible
        self.user_entry.grab_focus()
        self.hide_passwords()
        self.status.set_text(f"Saved {user_id}.")

    def _on_show_clicked(self, _widget):
        if self.revealed:
            self.hide_passwords()
            return
        self._ask_master_password("Unlock", ENTER_MESSAGE, self._unlock)

    def _unlock(self, master_password):
        self.show_passwords(self.vault.decrypt_all(master_password))

    def _on_change_master_clicked(self, _widget):
        old_password = self._ask_master_password(
            "Change master password", ENTER_MESSAGE, self.vault.check_master_password
        )
        if old_password is None:
            return
        new_password = self._ask_master_password(
            "Change master password",
            f"{CHOOSE_MESSAGE} If you forget it, your saved passwords "
            "can't be recovered.",
            lambda new_password, hint: self.vault.change_master_password(
                old_password, new_password, hint
            ),
            confirm=True,
        )
        if new_password is not None:
            self.status.set_text("Master password changed.")

    def _ask_master_password(self, title, message, action, confirm=False):
        """Ask until action succeeds. With confirm, it also gets the hint. Returns it, or None if cancelled."""
        dialog = PasswordDialog(self, title, message, confirm)
        try:
            while True:
                master_password = dialog.ask()
                if master_password is None:
                    return None
                try:
                    if confirm:
                        action(master_password, dialog.get_hint())
                    else:
                        action(master_password)
                        self.wrong_tries = 0
                    return master_password
                except WrongPasswordError as error:
                    self.wrong_tries += 1
                    dialog.clear()
                    dialog.show_error(f"{error}{self._hint_text()}")
                except (VaultError, OSError) as error:
                    dialog.clear()
                    dialog.show_error(str(error))
        finally:
            dialog.destroy()

    def _hint_text(self):
        if self.wrong_tries < WRONG_TRIES_BEFORE_HINT:
            return ""
        return f"\nHint: {self.vault.hint() or '(none was saved)'}"

    def _on_copy_clicked(self, _widget):
        _model, row = self.view.get_selection().get_selected()
        if row is None or not self.revealed:
            return
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(self.store[row][PASSWORD], -1)
        try:
            self.store[row][LAST_USED] = self.vault.mark_used(self.store[row][KEY])
        except (VaultError, OSError) as error:
            self.status.set_text(f"Copied, but the date wasn't saved: {error}")
            return
        self.status.set_text(f"Copied the password for {self.store[row][USER_ID]}.")

    def _on_delete_clicked(self, _widget):
        _model, row = self.view.get_selection().get_selected()
        if row is None or not self.revealed:
            return
        key, user_id = self.store[row][KEY], self.store[row][USER_ID]
        if not self._confirm_delete(user_id):
            return
        if not self.revealed:  # auto-hide ran while the question was open
            self.status.set_text("Not deleted: the passwords were hidden again.")
            return
        try:
            self.vault.delete(key)
        except (VaultError, OSError) as error:
            self.status.set_text(str(error))
            return
        for item in self.store:
            if item[KEY] == key:
                self.store.remove(item.iter)
                break
        self.status.set_text(f"Deleted {user_id}.")

    def _confirm_delete(self, user_id):
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            text=f"Delete {user_id} and its password?",
            secondary_text="This can't be undone.",
        )
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Delete", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        response = dialog.run()
        dialog.destroy()
        return response == Gtk.ResponseType.OK

    def _on_comment_edited(self, _cell, path, text):
        text = text.strip()
        try:
            self.vault.set_comment(self.store[path][KEY], text)
        except (VaultError, OSError) as error:
            self.status.set_text(str(error))
            return
        self.store[path][COMMENT] = text
        self.status.set_text("Comment saved.")

    def _update_row_buttons(self, *_args):
        _model, row = self.view.get_selection().get_selected()
        enabled = self.revealed and row is not None
        self.copy_button.set_sensitive(enabled)
        self.delete_button.set_sensitive(enabled)

    def show_passwords(self, passwords):
        self.revealed = True
        self.passwords = passwords
        self._fill_list()
        self.show_button.set_label("Hide passwords")
        self.status.set_text(f"Hiding again in {AUTO_HIDE_SECONDS} seconds.")
        self._stop_timer()
        self.hide_timer = GLib.timeout_add_seconds(AUTO_HIDE_SECONDS, self._on_timeout)

    def hide_passwords(self):
        self._stop_timer()
        self.revealed = False
        self.passwords = {}
        self._fill_list()
        self.show_button.set_label("Show all passwords")
        self.status.set_text("")

    def _fill_list(self):
        self.store.clear()
        for entry in self.vault.entries():
            if not self._matches_search(entry):
                continue
            self.store.append((
                entry["key"],
                entry["user_id"],
                self.passwords.get(entry["key"], HIDDEN),
                entry["comment"],
                entry["last_used"],
            ))
        self._update_row_buttons()

    def _matches_search(self, entry):
        """Every typed word must be in the user ID or comment, in any case."""
        text = f"{entry['user_id']}\n{entry['comment']}".casefold()
        return all(word in text for word in self.search_entry.get_text().casefold().split())

    def _on_timeout(self):
        self.hide_timer = None
        self.hide_passwords()
        return False

    def _stop_timer(self):
        if self.hide_timer is not None:
            GLib.source_remove(self.hide_timer)
            self.hide_timer = None
