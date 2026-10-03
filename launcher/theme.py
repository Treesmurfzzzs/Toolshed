"""Modern theme system for Toolshed Launcher - supports light/dark mode."""
import os
import json
from pathlib import Path
from typing import Dict, Any, Literal

ThemeMode = Literal["light", "dark", "system"]


class ThemeManager:
    """Manages application theming with light/dark mode support."""

    def __init__(self, root_path: Path):
        self.root_path = root_path
        self.config_path = root_path / "launcher" / "theme_config.json"
        self._mode: ThemeMode = "system"
        self._current_mode = "light"
        self._load_config()

    def _load_config(self):
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self._mode = data.get("mode", "system")
            except Exception:
                pass
        self._update_current_mode()

    def _save_config(self):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"mode": self._mode}, f, indent=2)

    def _update_current_mode(self):
        if self._mode == "system":
            # Detect system theme on Windows
            if os.name == "nt":
                try:
                    import winreg
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                        r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                        self._current_mode = "light" if value else "dark"
                except Exception:
                    self._current_mode = "light"
            else:
                self._current_mode = "light"
        else:
            self._current_mode = self._mode

    @property
    def mode(self) -> ThemeMode:
        return self._mode

    @mode.setter
    def mode(self, value: ThemeMode):
        if value in ("light", "dark", "system"):
            self._mode = value
            self._update_current_mode()
            self._save_config()

    @property
    def current_mode(self) -> Literal["light", "dark"]:
        return self._current_mode

    def get_colors(self) -> Dict[str, str]:
        """Get color palette for current mode."""
        if self._current_mode == "dark":
            return self._dark_colors()
        return self._light_colors()

    def _light_colors(self) -> Dict[str, str]:
        return {
            # Base
            "bg": "#f4f5f7",
            "bg_secondary": "#eef0f3",
            "bg_tertiary": "#e2e5ea",
            "surface": "#ffffff",
            "surface_hover": "#f8f9fc",
            "surface_border": "#dfe3ea",
            "surface_strong_border": "#c9d1dc",

            # Text
            "text": "#1f2430",
            "text_secondary": "#4b5563",
            "text_muted": "#6b7280",
            "text_disabled": "#9ca3af",
            "text_on_primary": "#ffffff",
            "text_on_surface": "#1f2430",

            # Primary / Accent
            "primary": "#2563eb",
            "primary_hover": "#1d4ed8",
            "primary_light": "#dbeafe",
            "primary_subtle": "#eff6ff",

            # Semantic
            "success": "#15803d",
            "success_light": "#dcfce7",
            "warning": "#b45309",
            "warning_light": "#fef3c7",
            "error": "#b91c1c",
            "error_light": "#fee2e2",
            "info": "#0891b2",
            "info_light": "#cffafe",

            # Sidebar
            "sidebar_bg": "#1f2430",
            "sidebar_fg": "#e5e7eb",
            "sidebar_muted": "#9ca3af",
            "sidebar_hover": "#374151",
            "sidebar_selected": "#3b82f6",
            "sidebar_selected_fg": "#ffffff",

            # Code
            "code_bg": "#f8fafc",
            "code_border": "#e2e5ea",

            # Shadows / overlays
            "shadow": "rgba(0, 0, 0, 0.1)",
            "overlay": "rgba(31, 36, 48, 0.5)",

            # Status
            "running": "#2563eb",
            "completed": "#15803d",
            "failed": "#b91c1c",
            "pending": "#b45309",
            "idle": "#6b7280",
        }

    def _dark_colors(self) -> Dict[str, str]:
        return {
            # Base
            "bg": "#0f1419",
            "bg_secondary": "#1a1f26",
            "bg_tertiary": "#242a32",
            "surface": "#161b22",
            "surface_hover": "#1c2128",
            "surface_border": "#30363d",
            "surface_strong_border": "#484f58",

            # Text
            "text": "#e6edf3",
            "text_secondary": "#b1bac4",
            "text_muted": "#8b949e",
            "text_disabled": "#6e7681",
            "text_on_primary": "#ffffff",
            "text_on_surface": "#e6edf3",

            # Primary / Accent
            "primary": "#58a6ff",
            "primary_hover": "#79b8ff",
            "primary_light": "#1f3a5f",
            "primary_subtle": "#1f3a5f",

            # Semantic
            "success": "#3fb950",
            "success_light": "#193d24",
            "warning": "#d29922",
            "warning_light": "#3d2e0f",
            "error": "#f85149",
            "error_light": "#491f1c",
            "info": "#39c5cf",
            "info_light": "#11373d",

            # Sidebar
            "sidebar_bg": "#0d1117",
            "sidebar_fg": "#e6edf3",
            "sidebar_muted": "#8b949e",
            "sidebar_hover": "#161b22",
            "sidebar_selected": "#388bfd",
            "sidebar_selected_fg": "#ffffff",

            # Code
            "code_bg": "#0d1117",
            "code_border": "#30363d",

            # Shadows / overlays
            "shadow": "rgba(0, 0, 0, 0.3)",
            "overlay": "rgba(13, 17, 23, 0.8)",

            # Status
            "running": "#58a6ff",
            "completed": "#3fb950",
            "failed": "#f85149",
            "pending": "#d29922",
            "idle": "#8b949e",
        }

    def get_fonts(self, is_windows: bool) -> Dict[str, tuple]:
        """Get font definitions."""
        ui_font = "Segoe UI" if is_windows else "Inter, DejaVu Sans"
        mono_font = "Cascadia Code" if is_windows else "JetBrains Mono, DejaVu Sans Mono"
        return {
            "ui": (ui_font, 10),
            "ui_bold": (ui_font, 10, "bold"),
            "ui_large": (ui_font, 12),
            "ui_large_bold": (ui_font, 12, "bold"),
            "title": (ui_font, 18, "bold"),
            "subtitle": (ui_font, 11),
            "mono": (mono_font, 10),
            "mono_small": (mono_font, 9),
            "caption": (ui_font, 8),
        }

    def get_spacing(self) -> Dict[str, int]:
        """Get spacing scale."""
        return {
            "xs": 2,
            "sm": 4,
            "md": 8,
            "lg": 12,
            "xl": 16,
            "xxl": 24,
            "xxxl": 32,
        }

    def get_border_radius(self) -> Dict[str, int]:
        return {
            "sm": 4,
            "md": 8,
            "lg": 12,
            "full": 9999,
        }


# Global theme instance (initialized by launcher)
_theme_manager: ThemeManager = None


def init_theme(root_path: Path) -> ThemeManager:
    global _theme_manager
    _theme_manager = ThemeManager(root_path)
    return _theme_manager


def get_theme() -> ThemeManager:
    return _theme_manager


def get_colors() -> Dict[str, str]:
    return _theme_manager.get_colors()


def get_fonts(is_windows: bool) -> Dict[str, tuple]:
    return _theme_manager.get_fonts(is_windows)


def get_spacing() -> Dict[str, int]:
    return _theme_manager.get_spacing()


def get_border_radius() -> Dict[str, int]:
    return _theme_manager.get_border_radius()