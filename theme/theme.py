# -*- coding: utf-8 -*-
from dataclasses import dataclass, replace

from PyQt5.QtWidgets import QApplication

from theme.styleSheet import JwStyleSheetBuilder


@dataclass(frozen=True)
class JwTheme:
    """一套覆盖全局界面的设计令牌，不绑定具体页面。"""

    name: str
    display_name: str
    window_background: str = "#EEF2F7"
    window_gradient_start: str = ""
    window_gradient_end: str = ""
    accent_gradient_start: str = ""
    accent_gradient_end: str = ""
    nav_gradient_start: str = ""
    nav_gradient_end: str = ""
    card_gradient_start: str = ""
    card_gradient_end: str = ""
    surface: str = "#FFFFFF"
    surface_alt: str = "#F6F8FB"
    surface_hover: str = "#EDF2F8"
    surface_pressed: str = "#E2E9F2"
    border: str = "#D9E1EA"
    border_strong: str = "#C3CEDB"
    text_primary: str = "#1F2A37"
    text_secondary: str = "#5B6B7C"
    text_muted: str = "#8795A5"
    text_disabled: str = "#AFB9C5"
    accent: str = "#2C7BE5"
    accent_hover: str = "#3D8BF0"
    accent_pressed: str = "#1E63C2"
    accent_soft: str = "#E5EEFC"
    on_accent: str = "#FFFFFF"
    success: str = "#2E9E5B"
    warning: str = "#C98512"
    danger: str = "#D64545"
    selection_background: str = "#D8E6FA"
    selection_text: str = "#14202E"
    title_background: str = "#F6F9FC"
    title_background_end: str = "#E7EEF6"
    title_text: str = "#1A5276"
    nav_background: str = "#F6F8FB"
    nav_text: str = "#495968"
    nav_hover: str = "#EAF0F7"
    nav_selected_background: str = "#E1EAFF"
    nav_selected_text: str = "#245FC2"
    status_background: str = "#F6F9FC"
    status_background_end: str = "#E7EEF6"
    status_text: str = "#5B6B7C"
    menu_background: str = "#FFFFFF"
    menu_hover: str = "#E5EEFC"
    tooltip_background: str = "#FFFFFF"
    tooltip_text: str = "#1F2A37"
    tooltip_border: str = "#D9E1EA"
    scrollbar_background: str = "#F1F4F8"
    scrollbar_handle: str = "#C3CEDB"
    scrollbar_handle_hover: str = "#98A8BA"
    header_background: str = "#F0F4F8"

    def derive(self, name, display_name="", **tokens):
        return replace(
            self,
            name=name,
            display_name=display_name or self.display_name + " / " + name,
            **tokens,
        )


class JwThemeManager:
    """注册主题，并用一套全局 QSS 统一切换整个应用风格。"""

    def __init__(self):
        self._themes = {}
        self._application = None
        self.current_theme = "neutral"
        self._register_builtin_themes()

    def _register_builtin_themes(self):
        neutral = JwTheme(name="neutral", display_name="Neutral")

        purple = neutral.derive(
            "purple",
            "Soft Purple",
            window_background="#F2EEF8",
            surface="#FEFCFF",
            surface_alt="#F8F4FC",
            surface_hover="#F1EAF8",
            surface_pressed="#E8DEF3",
            border="#E0D5EC",
            border_strong="#CDBFE0",
            text_primary="#3E3449",
            text_secondary="#6E6280",
            text_muted="#93889F",
            text_disabled="#BEB4C8",
            accent="#8965A8",
            accent_hover="#9A77B8",
            accent_pressed="#704E92",
            accent_soft="#F0E7F8",
            on_accent="#FFFFFF",
            success="#4E8A6B",
            warning="#B07A28",
            danger="#C0505E",
            selection_background="#EADFF5",
            selection_text="#3E3449",
            title_background="#FAF7FE",
            title_background_end="#F0E9F8",
            title_text="#5C4676",
            nav_background="#F8F5FC",
            nav_text="#5F5470",
            nav_hover="#F2ECF8",
            nav_selected_background="#EDE3F8",
            nav_selected_text="#6B4A8C",
            status_background="#F8F5FC",
            status_background_end="#F1EAF8",
            status_text="#6E6280",
            menu_background="#FEFCFF",
            menu_hover="#F0E7F8",
            tooltip_background="#FEFCFF",
            tooltip_text="#3E3449",
            tooltip_border="#E0D5EC",
            scrollbar_background="#F6F1FA",
            scrollbar_handle="#CDBFE0",
            scrollbar_handle_hover="#A995BF",
            header_background="#F4EFF9",
        )

        rose = neutral.derive(
            "rose",
            "Rose Blush",
            window_background="#F8EEF1",
            surface="#FFFBFC",
            surface_alt="#FBF2F5",
            surface_hover="#F7E8ED",
            surface_pressed="#F0DCE3",
            border="#EBD5DD",
            border_strong="#D9BBC6",
            text_primary="#402F35",
            text_secondary="#6F5A62",
            text_muted="#96808A",
            text_disabled="#C2B1B8",
            accent="#B8577A",
            accent_hover="#C96B8C",
            accent_pressed="#984465",
            accent_soft="#F9E3EB",
            on_accent="#FFFFFF",
            success="#4E8A6B",
            warning="#B07A28",
            danger="#C24E5E",
            selection_background="#F5DCE6",
            selection_text="#402F35",
            title_background="#FDF4F7",
            title_background_end="#F6E6EC",
            title_text="#8A3F5C",
            nav_background="#FDF4F7",
            nav_text="#6F5A62",
            nav_hover="#F5E5EA",
            nav_selected_background="#F7E0E8",
            nav_selected_text="#96435F",
            status_background="#FDF4F7",
            status_background_end="#F6E6EC",
            status_text="#6F5A62",
            menu_background="#FFFBFC",
            menu_hover="#F9E3EB",
            tooltip_background="#FFFBFC",
            tooltip_text="#402F35",
            tooltip_border="#EBD5DD",
            scrollbar_background="#F8EDF1",
            scrollbar_handle="#D9BBC6",
            scrollbar_handle_hover="#B993A1",
            header_background="#FAF0F4",
        )

        aurora = neutral.derive(
            "aurora",
            "Aurora",
            window_background="#0B1020",
            window_gradient_start="#0B1020",
            window_gradient_end="#231A4D",
            surface="rgba(30, 36, 58, 0.86)",
            surface_alt="rgba(44, 52, 82, 0.72)",
            surface_hover="rgba(60, 70, 110, 0.85)",
            surface_pressed="rgba(74, 86, 132, 0.92)",
            border="rgba(140, 160, 255, 0.22)",
            border_strong="rgba(160, 180, 255, 0.38)",
            text_primary="#EAF0FF",
            text_secondary="#A9B6D6",
            text_muted="#7C89A8",
            text_disabled="#5A6480",
            accent="#7C6CFF",
            accent_hover="#9487FF",
            accent_pressed="#6554E8",
            accent_soft="rgba(124, 108, 255, 0.18)",
            on_accent="#0B1020",
            accent_gradient_start="#7C6CFF",
            accent_gradient_end="#39C6F5",
            success="#4CD08A",
            warning="#F0B45A",
            danger="#F26D6D",
            selection_background="rgba(124, 108, 255, 0.30)",
            selection_text="#F3F6FF",
            title_background="rgba(18, 24, 46, 0.92)",
            title_background_end="rgba(36, 28, 72, 0.92)",
            title_text="#C9D4FF",
            nav_background="rgba(16, 22, 42, 0.55)",
            nav_gradient_start="rgba(18, 24, 46, 0.72)",
            nav_gradient_end="rgba(26, 22, 58, 0.45)",
            nav_text="#A9B6D6",
            nav_hover="rgba(124, 108, 255, 0.16)",
            nav_selected_background="rgba(124, 108, 255, 0.24)",
            nav_selected_text="#DDE4FF",
            status_background="rgba(18, 24, 46, 0.92)",
            status_background_end="rgba(26, 22, 58, 0.92)",
            status_text="#A9B6D6",
            menu_background="#1A2138",
            menu_hover="rgba(124, 108, 255, 0.22)",
            tooltip_background="#1F2745",
            tooltip_text="#EAF0FF",
            tooltip_border="rgba(140, 160, 255, 0.30)",
            scrollbar_background="rgba(30, 36, 58, 0.40)",
            scrollbar_handle="rgba(160, 180, 255, 0.35)",
            scrollbar_handle_hover="rgba(160, 180, 255, 0.55)",
            header_background="#1F2745",
            card_gradient_start="rgba(36, 42, 70, 0.85)",
            card_gradient_end="rgba(28, 34, 58, 0.72)",
        )

        glass = neutral.derive(
            "glass",
            "Glass",
            window_background="#E9F2FF",
            window_gradient_start="#E4F0FF",
            window_gradient_end="#FCEFF6",
            surface="rgba(255, 255, 255, 0.72)",
            surface_alt="rgba(255, 255, 255, 0.55)",
            surface_hover="rgba(255, 255, 255, 0.85)",
            surface_pressed="rgba(235, 242, 252, 0.90)",
            border="rgba(120, 140, 180, 0.28)",
            border_strong="rgba(100, 120, 165, 0.42)",
            text_primary="#1E2A3A",
            text_secondary="#54637A",
            text_muted="#7C8AA0",
            text_disabled="#A9B4C4",
            accent="#5B8DEF",
            accent_hover="#73A0F5",
            accent_pressed="#4777D6",
            accent_soft="rgba(91, 141, 239, 0.14)",
            on_accent="#FFFFFF",
            accent_gradient_start="#5B8DEF",
            accent_gradient_end="#9B6BFF",
            success="#2E9E6B",
            warning="#C98512",
            danger="#D64545",
            selection_background="rgba(91, 141, 239, 0.22)",
            selection_text="#14202E",
            title_background="rgba(255, 255, 255, 0.72)",
            title_background_end="rgba(255, 255, 255, 0.42)",
            title_text="#2A4E8C",
            nav_background="rgba(255, 255, 255, 0.42)",
            nav_gradient_start="rgba(255, 255, 255, 0.62)",
            nav_gradient_end="rgba(255, 255, 255, 0.28)",
            nav_text="#4A5A72",
            nav_hover="rgba(255, 255, 255, 0.75)",
            nav_selected_background="rgba(91, 141, 239, 0.18)",
            nav_selected_text="#2A5BB8",
            status_background="rgba(255, 255, 255, 0.72)",
            status_background_end="rgba(255, 255, 255, 0.42)",
            status_text="#54637A",
            menu_background="#FFFFFF",
            menu_hover="rgba(91, 141, 239, 0.14)",
            tooltip_background="#FFFFFF",
            tooltip_text="#1E2A3A",
            tooltip_border="rgba(120, 140, 180, 0.35)",
            scrollbar_background="rgba(255, 255, 255, 0.40)",
            scrollbar_handle="rgba(120, 140, 180, 0.45)",
            scrollbar_handle_hover="rgba(100, 120, 165, 0.65)",
            header_background="rgba(255, 255, 255, 0.60)",
            card_gradient_start="rgba(255, 255, 255, 0.78)",
            card_gradient_end="rgba(255, 255, 255, 0.55)",
        )

        catppuccin = neutral.derive(
            "catppuccin",
            "Catppuccin Latte",
            window_background="#E6E9EF",
            window_gradient_start="#E6E9EF",
            window_gradient_end="#F2ECF8",
            surface="#FFFFFF",
            surface_alt="#F2F4F8",
            surface_hover="#E9EDF3",
            surface_pressed="#DCE0E8",
            border="#DCE0E8",
            border_strong="#BCC0CC",
            text_primary="#4C4F69",
            text_secondary="#5C5F77",
            text_muted="#8C8FA1",
            text_disabled="#ACB0BE",
            accent="#8839EF",
            accent_hover="#9A4DFF",
            accent_pressed="#7527D6",
            accent_soft="#EFE3FB",
            on_accent="#FFFFFF",
            accent_gradient_start="#8839EF",
            accent_gradient_end="#EA76CB",
            success="#40A02B",
            warning="#DF8E1D",
            danger="#D20F39",
            selection_background="#E6D9F7",
            selection_text="#4C4F69",
            title_background="#F8F3FD",
            title_background_end="#EADFF8",
            title_text="#6C3BAA",
            nav_background="#F8F3FD",
            nav_gradient_start="#FAF6FE",
            nav_gradient_end="#F0E8FA",
            nav_text="#5C5F77",
            nav_hover="#EDE5F8",
            nav_selected_background="#E7DBF8",
            nav_selected_text="#7A3FC9",
            status_background="#F8F3FD",
            status_background_end="#EDE5F8",
            status_text="#5C5F77",
            menu_background="#FFFFFF",
            menu_hover="#EFE3FB",
            tooltip_background="#FFFFFF",
            tooltip_text="#4C4F69",
            tooltip_border="#DCE0E8",
            scrollbar_background="#EFF1F5",
            scrollbar_handle="#BCC0CC",
            scrollbar_handle_hover="#9CA0B0",
            header_background="#F2F4F8",
            card_gradient_start="#FBF8FE",
            card_gradient_end="#F3EDFB",
        )

        nord = neutral.derive(
            "nord",
            "Nord",
            window_background="#ECEFF4",
            window_gradient_start="#E5E9F0",
            window_gradient_end="#EDF2F8",
            surface="#FFFFFF",
            surface_alt="#F4F6FA",
            surface_hover="#E9EDF4",
            surface_pressed="#DDE2EC",
            border="#D8DEE9",
            border_strong="#C0C8D6",
            text_primary="#2E3440",
            text_secondary="#4C566A",
            text_muted="#7B859A",
            text_disabled="#A7B0C0",
            accent="#5E81AC",
            accent_hover="#6F92BD",
            accent_pressed="#4C6D96",
            accent_soft="#E3EAF5",
            on_accent="#FFFFFF",
            accent_gradient_start="#5E81AC",
            accent_gradient_end="#88C0D0",
            success="#5E8C6A",
            warning="#D08770",
            danger="#BF616A",
            selection_background="#D8E4F2",
            selection_text="#2E3440",
            title_background="#F7F9FC",
            title_background_end="#E8EDF5",
            title_text="#3B5778",
            nav_background="#F7F9FC",
            nav_gradient_start="#FAFBFD",
            nav_gradient_end="#EDF1F7",
            nav_text="#4C566A",
            nav_hover="#E9EDF4",
            nav_selected_background="#DFE8F3",
            nav_selected_text="#3B5778",
            status_background="#F7F9FC",
            status_background_end="#E9EDF4",
            status_text="#4C566A",
            menu_background="#FFFFFF",
            menu_hover="#E3EAF5",
            tooltip_background="#FFFFFF",
            tooltip_text="#2E3440",
            tooltip_border="#D8DEE9",
            scrollbar_background="#EDF0F5",
            scrollbar_handle="#C0C8D6",
            scrollbar_handle_hover="#9AA6BA",
            header_background="#F1F4F9",
            card_gradient_start="#FFFFFF",
            card_gradient_end="#F2F6FB",
        )

        for theme in (
            neutral, purple, rose, aurora,
            glass, catppuccin, nord,
        ):
            self.register_theme(theme)

    def register_theme(self, theme):
        self._themes[theme.name] = theme

    def themes(self):
        return list(self._themes.values())

    def theme_names(self):
        return list(self._themes.keys())

    def get_theme(self, name):
        try:
            return self._themes[name]
        except KeyError:
            raise KeyError("Unknown Jw theme: %s" % name)

    def apply(self, theme_name=None, application=None):
        application = application or self._application or QApplication.instance()
        if application is None:
            raise RuntimeError("A QApplication is required before applying a theme")
        theme = self.get_theme(theme_name or self.current_theme)
        self._application = application
        self.current_theme = theme.name
        application.setStyleSheet(JwStyleSheetBuilder.application(theme))
        return theme
