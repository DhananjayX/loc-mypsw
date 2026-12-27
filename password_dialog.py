import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

CHOOSE_MESSAGE = (
    "Choose a master password of at least 8 characters. Letters, digits, "
    "symbols and spaces are allowed. Avoid names, dates and common words."
)


class PasswordDialog(Gtk.Dialog):
    """Asks for the master password, or for a new one (typed twice) and a hint."""

    def __init__(self, parent, title, message, confirm=False):
        super().__init__(title=title, transient_for=parent, modal=True)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)

        area = self.get_content_area()
        area.set_property("margin", 15)
        area.set_spacing(10)
        area.add(Gtk.Label(label=message, wrap=True, max_width_chars=50, xalign=0))
        self.first = self._add_entry(area, "Master password")
        self.second = self._add_entry(area, "Type it again") if confirm else None
        self.hint = None
        if confirm:
            self.hint = self._add_entry(area, "Hint (optional, anyone can see it)")
            self.hint.set_visibility(True)
            self.hint.set_input_purpose(Gtk.InputPurpose.FREE_FORM)
        self.error = Gtk.Label(xalign=0, wrap=True, max_width_chars=50)
        area.add(self.error)

    @staticmethod
    def _add_entry(area, placeholder):
        entry = Gtk.Entry(
            visibility=False, placeholder_text=placeholder, activates_default=True
        )
        entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        area.add(entry)
        return entry

    def ask(self):
        """Return the typed password, or None if cancelled."""
        self.show_all()
        while self.run() == Gtk.ResponseType.OK:
            password = self.first.get_text()
            if self.second is None or password == self.second.get_text():
                return password
            self.show_error("The two passwords don't match.")
        return None

    def get_hint(self):
        return self.hint.get_text().strip()

    def clear(self):
        self.first.set_text("")
        if self.second is not None:
            self.second.set_text("")

    def show_error(self, message):
        self.error.set_text(message)
        self.first.grab_focus()
