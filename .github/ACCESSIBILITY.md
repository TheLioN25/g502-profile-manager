# Accessibility Statement

**G502 Profile Manager** is built with **GTK4** and **Libadwaita**, leveraging native platform accessibility (AT-SPI2) for standard controls, dialogs, preferences rows, and keyboard navigation.

## Current Support & Practices

- **Keyboard Navigation:** Standard GTK4/Libadwaita focus order, `Tab` navigation, and dialog shortcuts (`Esc` to close, `Enter` to confirm) are supported across the main window and action/profile dialogs.
- **Descriptive Labels & Tooltips:** Interactive buttons, hardware status indicators, and color swatches include descriptive labels or `tooltip_text`.
- **Visual Contrast:** Both Stark Tech accent themes (Crimson and Cyan) are designed over high-contrast dark surfaces (`Adwaita` dark).

## Known Limitations

- The interactive 3D-style mouse diagram (`src/gui/mouse_diagram.py`) is rendered on a custom `Gtk.DrawingArea` using Cairo Canvas. All button assignments remain accessible via standard `Adw.ActionRow` controls in the configuration views.

## Reporting Accessibility Issues

If you encounter an accessibility barrier (screen reader labels, keyboard focus traps, or contrast issues), please open an issue at:
https://github.com/TheLioN25/g502-profile-manager/issues
