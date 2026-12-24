"""
Modal dialogs for the G502 Profile Manager GUI.
"""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from domain import Action
from i18n import _


class ActionPickerDialog(Adw.Window):
    """
    Modal dialog to pick a catalog action or assign a custom key
    to a specific Logitech G502 mouse button.
    """

    def __init__(
        self,
        parent_window: Gtk.Window,
        button_id: str,
        button_name: str,
        app_id: str,
        app_name: str,
        categories: dict[str, list[Action]],
        current_action: Action | None,
        on_action_selected: Callable[[Action | None], None],
    ) -> None:
        super().__init__(
            title=f"{_('Assign')} {_(button_name)}",
            transient_for=parent_window,
            modal=True,
            default_width=460,
            default_height=560,
        )

        self._button_id = button_id
        self._button_name = button_name
        self._app_id = app_id
        self._categories = categories
        self._on_action_selected = on_action_selected

        # Main container
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(main_box)

        # HeaderBar
        header = Adw.HeaderBar()
        title_widget = Adw.WindowTitle(
            title=_(button_name),
            subtitle=f"{_('Catalog for')} {app_name}",
        )
        header.set_title_widget(title_widget)

        # Clear assignment button in header
        clear_btn = Gtk.Button(label=_('Remove Assignment'))
        clear_btn.add_css_class("destructive-action")
        clear_btn.connect("clicked", self._on_clear_clicked)
        header.pack_start(clear_btn)

        main_box.append(header)

        # Action search bar
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        search_box.set_margin_start(16)
        search_box.set_margin_end(16)
        search_box.set_margin_top(12)
        search_box.set_margin_bottom(8)

        self._search_entry = Gtk.SearchEntry(placeholder_text=_('Search action or ability...'))
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", self._on_search_changed)
        search_box.append(self._search_entry)
        main_box.append(search_box)

        # ScrolledWindow holding actions
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        main_box.append(scrolled)

        # Preferences page grouped by category
        self._pref_page = Adw.PreferencesPage()
        scrolled.set_child(self._pref_page)

        self._rows: list[tuple[Adw.ActionRow, Action]] = []
        self._build_action_categories()

        # Bottom group: Custom key assignment
        custom_group = Adw.PreferencesGroup(
            title=_('Custom Assignment'),
            description=_('Directly assign any keyboard key'),
        )
        custom_row = Adw.ActionRow(title=_('Key or shortcut'))
        self._custom_key_entry = Gtk.Entry(placeholder_text=_('e.g.: e, 1, space, leftctrl'))
        self._custom_key_entry.set_valign(Gtk.Align.CENTER)
        self._custom_key_entry.connect("activate", self._on_custom_key_applied)

        apply_custom_btn = Gtk.Button(label=_('Assign'))
        apply_custom_btn.set_valign(Gtk.Align.CENTER)
        apply_custom_btn.add_css_class("suggested-action")
        apply_custom_btn.connect("clicked", self._on_custom_key_applied)

        custom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        custom_box.append(self._custom_key_entry)
        custom_box.append(apply_custom_btn)
        custom_row.add_suffix(custom_box)
        custom_group.add(custom_row)
        self._pref_page.add(custom_group)

    def _build_action_categories(self):
        icon_map = {
            "Combate": "⚔️",
            "Combat": "⚔️",
            "Armas": "🗡️",
            "Weapons": "🗡️",
            "Habilidades": "⚡",
            "Abilities": "⚡",
            "Profesión": "🔮",
            "Profession": "🔮",
            "Apoyo y Élite": "🛡️",
            "Support & Elite": "🛡️",
            "Movimiento": "🏃",
            "Movement": "🏃",
            "Interacción": "🖐️",
            "Interaction": "🖐️",
            "Navegación": "🌐",
            "Navigation": "🌐",
            "Edición": "✏️",
            "Editing": "✏️",
            "Multimedia": "🔊",
        }

        for cat_name, actions in self._categories.items():
            if not actions:
                continue

            icon = icon_map.get(cat_name, "📁")
            group = Adw.PreferencesGroup(title=f"{icon} {_(cat_name)}")
            self._pref_page.add(group)

            for action in actions:
                sub_text = _(action.description) if action.description else f"{_('Command:')} {action.binding_type} [{action.binding_value}]"
                row = Adw.ActionRow(
                    title=_(action.name),
                    subtitle=sub_text,
                )
                row.set_activatable(True)

                # Chip displaying the key/command
                badge = Gtk.Label(label=f"[{action.binding_value}]")
                badge.add_css_class("action-chip")
                badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(badge)

                # Direct assign button
                select_btn = Gtk.Button(label=_('Assign'))
                select_btn.set_valign(Gtk.Align.CENTER)
                select_btn.add_css_class("suggested-action")
                select_btn.connect("clicked", self._make_select_handler(action))
                row.add_suffix(select_btn)

                # Allow clicking the entire row to assign
                row.connect("activated", self._make_select_handler(action))

                group.add(row)
                self._rows.append((row, action))

    def _make_select_handler(self, action: Action):
        def handler(*_args):
            self._on_action_selected(action)
            self.close()

        return handler

    def _on_clear_clicked(self, _btn):
        self._on_action_selected(None)
        self.close()

    def _on_custom_key_applied(self, _widget):
        text = self._custom_key_entry.get_text().strip()
        if not text:
            return

        action = Action(
            action_id=f"custom_{text.casefold()}",
            name=f"{_('Key')} {text.upper()}",
            application_id=self._app_id,
            description=_('Manually assigned key'),
            binding_type="key",
            binding_value=text,
            category="Custom",
        )
        self._on_action_selected(action)
        self.close()

    def _on_search_changed(self, entry: Gtk.SearchEntry):
        query = entry.get_text().strip().casefold()
        for row, action in self._rows:
            if not query:
                row.set_visible(True)
            else:
                matches = (
                    query in action.name.casefold()
                    or query in _(action.name).casefold()
                    or query in action.binding_value.casefold()
                    or query in (action.description or "").casefold()
                    or query in _(action.description or "").casefold()
                )
                row.set_visible(matches)


class NewProfileDialog(Adw.Window):
    """
    Modal dialog to create a new profile with a custom name.
    """

    def __init__(
        self,
        parent_window: Gtk.Window,
        app_name: str,
        on_profile_created: Callable[[str], None],
    ) -> None:
        super().__init__(
            title=_('New Profile'),
            transient_for=parent_window,
            modal=True,
            default_width=380,
            default_height=200,
        )
        self._on_profile_created = on_profile_created

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(main_box)

        header = Adw.HeaderBar()
        title_widget = Adw.WindowTitle(title=_('Create New Profile'), subtitle=app_name)
        header.set_title_widget(title_widget)

        cancel_btn = Gtk.Button(label=_('Cancel'))
        cancel_btn.connect("clicked", lambda _: self.close())
        header.pack_start(cancel_btn)

        create_btn = Gtk.Button(label=_('Create'))
        create_btn.add_css_class("suggested-action")
        create_btn.connect("clicked", self._on_create_clicked)
        header.pack_end(create_btn)

        main_box.append(header)

        # Form
        pref_page = Adw.PreferencesPage()
        pref_group = Adw.PreferencesGroup(
            title=_('Profile Details'),
            description=_('Enter a descriptive name for this configuration.'),
        )
        pref_page.add(pref_group)

        self._entry_row = Adw.EntryRow(title=_('Profile Name'))
        self._entry_row.set_text(f"{app_name} {_('Alternative')}")
        self._entry_row.connect("entry-activated", lambda _: self._on_create_clicked(None))
        pref_group.add(self._entry_row)

        main_box.append(pref_page)

    def _on_create_clicked(self, _btn):
        name = self._entry_row.get_text().strip()
        if not name:
            return
        self.close()
        self._on_profile_created(name)
