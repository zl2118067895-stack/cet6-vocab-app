"""Minimalist light and dark theme tokens and QSS stylesheets."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ThemeColors:
    bg: str
    sidebar_bg: str
    card_bg: str
    subcard_bg: str
    border: str
    divider: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_soft: str
    accent_hover: str
    speaking_bg: str
    speaking_border: str
    visual_bg: str
    visual_fg: str
    phonetic_bg: str
    phonetic_fg: str
    both_bg: str
    both_fg: str
    forget_bg: str
    forget_fg: str
    fuzzy_bg: str
    fuzzy_fg: str
    know_bg: str
    know_fg: str
    input_bg: str


LIGHT_COLORS = ThemeColors(
    bg="#F8F9FA",
    sidebar_bg="#F2F4F7",
    card_bg="#FFFFFF",
    subcard_bg="#FAFBFD",
    border="#E6E8EC",
    divider="#EEF0F3",
    text_primary="#1F2937",
    text_secondary="#5B6472",
    text_muted="#94A3B8",
    accent="#2563EB",
    accent_soft="#EFF6FF",
    accent_hover="#1D4ED8",
    speaking_bg="#EFF6FF",
    speaking_border="#3B82F6",
    visual_bg="#FFF1E6",
    visual_fg="#C2410C",
    phonetic_bg="#EEF2FF",
    phonetic_fg="#3730A3",
    both_bg="#F3E8FF",
    both_fg="#6B21A8",
    forget_bg="#FEF2F2",
    forget_fg="#DC2626",
    fuzzy_bg="#FFFBEB",
    fuzzy_fg="#D97706",
    know_bg="#ECFDF5",
    know_fg="#059669",
    input_bg="#FFFFFF",
)

DARK_COLORS = ThemeColors(
    bg="#1E1E1E",
    sidebar_bg="#181818",
    card_bg="#2A2A2A",
    subcard_bg="#242424",
    border="#383838",
    divider="#333333",
    text_primary="#ECECEC",
    text_secondary="#A1A8B3",
    text_muted="#6E7681",
    accent="#60A5FA",
    accent_soft="#1E2C42",
    accent_hover="#93C5FD",
    speaking_bg="#1E2D42",
    speaking_border="#60A5FA",
    visual_bg="#422618",
    visual_fg="#FDBA74",
    phonetic_bg="#1E2D4A",
    phonetic_fg="#93C5FD",
    both_bg="#341F45",
    both_fg="#D8B4FE",
    forget_bg="#3B1E20",
    forget_fg="#F87171",
    fuzzy_bg="#3A2E17",
    fuzzy_fg="#FBBF24",
    know_bg="#173328",
    know_fg="#34D399",
    input_bg="#222222",
)


def get_theme_colors(theme: str) -> ThemeColors:
    return DARK_COLORS if theme == "dark" else LIGHT_COLORS


def badge_colors_for_type(confusion_type_value: str, theme: str) -> tuple[str, str]:
    c = get_theme_colors(theme)
    if confusion_type_value == "phonetic":
        return c.phonetic_bg, c.phonetic_fg
    if confusion_type_value == "both":
        return c.both_bg, c.both_fg
    return c.visual_bg, c.visual_fg


def build_stylesheet(theme: str) -> str:
    """Build the complete minimalist QSS stylesheet for light or dark mode."""
    c = get_theme_colors(theme)
    return f"""
    QMainWindow, QDialog {{
        background-color: {c.bg};
        color: {c.text_primary};
        font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
    }}

    QWidget {{
        color: {c.text_primary};
        font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
    }}

    /* Left narrow icon navigation bar */
    QFrame#Sidebar {{
        background-color: {c.sidebar_bg};
        border-right: 1px solid {c.border};
    }}

    QToolButton#NavButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 5px 2px;
        color: {c.text_secondary};
        font-size: 11px;
    }}
    QToolButton#NavButton:hover {{
        background-color: {c.card_bg};
        color: {c.text_primary};
    }}
    QToolButton#NavButton[active="true"] {{
        background-color: {c.card_bg};
        color: {c.accent};
        font-weight: 600;
        border: 1px solid {c.border};
    }}

    /* Cards & containers */
    QFrame#MainCard, QFrame#SectionCard {{
        background-color: {c.card_bg};
        border: 1px solid {c.border};
        border-radius: 16px;
    }}

    QFrame#ConfusableCard {{
        background-color: {c.subcard_bg};
        border: 1px solid {c.border};
        border-radius: 12px;
    }}
    QFrame#ConfusableCard[anchor="true"] {{
        background-color: {c.card_bg};
        border: 1px solid {c.border};
    }}
    QFrame#ConfusableCard[speaking="true"] {{
        background-color: {c.speaking_bg};
        border: 2px solid {c.speaking_border};
    }}

    QFrame#GroupListCard {{
        background-color: {c.card_bg};
        border: 1px solid {c.border};
        border-radius: 14px;
    }}
    QFrame#GroupListCard:hover {{
        border: 1px solid {c.accent};
    }}

    /* Slim top progress bar */
    QProgressBar#ThinProgress {{
        background-color: {c.divider};
        border: none;
        border-radius: 2px;
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar#ThinProgress::chunk {{
        background-color: {c.accent};
        border-radius: 2px;
    }}

    /* Typography helpers */
    QLabel#WordTitle {{
        font-size: 34px;
        font-weight: 600;
        color: {c.text_primary};
        letter-spacing: 0.4px;
    }}
    QLabel#IpaLabel {{
        font-size: 15px;
        color: {c.text_secondary};
    }}
    QLabel#MeaningLabel {{
        font-size: 16px;
        font-weight: 500;
        color: {c.text_primary};
    }}
    QLabel#PosTag {{
        font-size: 12px;
        font-weight: 600;
        color: {c.accent};
        background-color: {c.accent_soft};
        border-radius: 5px;
        padding: 1px 7px;
    }}
    QLabel#PageTitle {{
        font-size: 20px;
        font-weight: 600;
        color: {c.text_primary};
    }}
    QLabel#SectionTitle {{
        font-size: 14px;
        font-weight: 600;
        color: {c.text_primary};
    }}
    QLabel#MutedText {{
        color: {c.text_secondary};
        font-size: 12px;
    }}
    QLabel#SubtleHint {{
        color: {c.text_muted};
        font-size: 11.5px;
    }}
    QLabel#StatNumber {{
        font-size: 24px;
        font-weight: 600;
        color: {c.text_primary};
    }}

    /* Flat minimalist buttons */
    QPushButton {{
        background-color: {c.card_bg};
        color: {c.text_primary};
        border: 1px solid {c.border};
        border-radius: 9px;
        padding: 6px 14px;
        font-size: 12.5px;
    }}
    QPushButton:hover {{
        background-color: {c.subcard_bg};
        border-color: {c.accent};
    }}
    QPushButton:pressed {{
        background-color: {c.accent_soft};
    }}
    QPushButton:disabled {{
        color: {c.text_muted};
        border-color: {c.divider};
    }}

    QPushButton#PrimaryButton {{
        background-color: {c.accent};
        color: #FFFFFF;
        border: none;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {c.accent_hover};
    }}

    QPushButton#GhostButton {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {c.text_secondary};
        padding: 6px 12px;
        border-radius: 8px;
    }}
    QPushButton#GhostButton:hover {{
        background-color: {c.subcard_bg};
        border-color: {c.border};
        color: {c.text_primary};
    }}

    /* Filter capsule pills */
    QPushButton#FilterPill {{
        background-color: transparent;
        border: 1px solid {c.border};
        border-radius: 15px;
        padding: 5px 14px;
        font-size: 13px;
        color: {c.text_secondary};
    }}
    QPushButton#FilterPill:hover {{
        border-color: {c.accent};
        color: {c.text_primary};
    }}
    QPushButton#FilterPill[selected="true"] {{
        background-color: {c.accent_soft};
        border-color: {c.accent};
        color: {c.accent};
        font-weight: 600;
    }}

    /* Bottom 3 recall rating buttons */
    QPushButton#RateForget {{
        background-color: {c.card_bg};
        border: 1px solid {c.border};
        border-radius: 10px;
        padding: 9px 16px;
        font-size: 13px;
        font-weight: 600;
        color: {c.forget_fg};
    }}
    QPushButton#RateForget:hover {{
        background-color: {c.forget_bg};
        border-color: {c.forget_fg};
    }}

    QPushButton#RateFuzzy {{
        background-color: {c.card_bg};
        border: 1px solid {c.border};
        border-radius: 10px;
        padding: 9px 16px;
        font-size: 13px;
        font-weight: 600;
        color: {c.fuzzy_fg};
    }}
    QPushButton#RateFuzzy:hover {{
        background-color: {c.fuzzy_bg};
        border-color: {c.fuzzy_fg};
    }}

    QPushButton#RateKnow {{
        background-color: {c.card_bg};
        border: 1px solid {c.border};
        border-radius: 10px;
        padding: 9px 16px;
        font-size: 13px;
        font-weight: 600;
        color: {c.know_fg};
    }}
    QPushButton#RateKnow:hover {{
        background-color: {c.know_bg};
        border-color: {c.know_fg};
    }}

    /* Quiz option buttons */
    QPushButton#QuizOption {{
        background-color: {c.subcard_bg};
        border: 1px solid {c.border};
        border-radius: 12px;
        padding: 14px 18px;
        font-size: 15px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton#QuizOption:hover {{
        border-color: {c.accent};
        background-color: {c.accent_soft};
    }}
    QPushButton#QuizOption[state="correct"] {{
        background-color: {c.know_bg};
        border: 1px solid {c.know_fg};
        color: {c.know_fg};
        font-weight: 600;
    }}
    QPushButton#QuizOption[state="wrong"] {{
        background-color: {c.forget_bg};
        border: 1px solid {c.forget_fg};
        color: {c.forget_fg};
    }}

    /* Inputs */
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {c.input_bg};
        color: {c.text_primary};
        border: 1px solid {c.border};
        border-radius: 9px;
        padding: 7px 12px;
        font-size: 13px;
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
        border-color: {c.accent};
    }}

    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}

    /* Subtle minimalist scrollbars */
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {c.border};
        border-radius: 3px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {c.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 7px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {c.border};
        border-radius: 3px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """
