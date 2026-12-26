"""Palette for the Qt desktop application."""

STYLE = """
QWidget { background: #101724; color: #e8eef8; font-size: 14px; }
QFrame#welcome { border: 2px dashed #354964; background: #141f31; border-radius: 16px; }
QLabel { background: transparent; }
QLabel#brand { font-size: 23px; font-weight: 700; }
QLabel#title { font-size: 24px; font-weight: 600; }
QLabel#muted { color: #a7b6ca; font-size: 13px; }
QLabel#eyebrow { color: #60d9c7; font-weight: 600; font-size: 12px; }
QPushButton, QLineEdit { background: #1c283b; border: 1px solid #334259;
    border-radius: 6px; padding: 9px 16px; }
QPushButton:hover { background: #293951; }
QPushButton#primary { background: #5de0cb; color: #0c2025; font-weight: 700; border: 0; }
QPushButton#primary:hover { background: #85eedc; }
QPushButton:disabled { color: #a7b6ca; background: #192334; }
QPushButton:focus, QLineEdit:focus { border: 1px solid #69b5ff; }
QListWidget, QTableWidget, QFrame#card { background: #172234; border: 1px solid #27354b;
    border-radius: 8px; outline: none; }
QListWidget::item { padding: 14px 10px; border-bottom: 1px solid #28354a; }
QListWidget::item:selected { background: #203d47; color: #8bf3df; border-left: 3px solid #5de0cb; }
QTableWidget { gridline-color: #26354c; selection-background-color: #23465a; selection-color: #ffffff; }
QHeaderView::section { color: #a7b6ca; background: #1e2c42; border: 0; padding: 8px; }
QTabWidget::pane { border: 0; }
QTabBar::tab { border: 0; padding: 12px 14px; color: #a7b6ca; }
QTabBar::tab:selected { border-bottom: 2px solid #5de0cb; color: #5de0cb; }
QListWidget:focus, QTableWidget:focus, QComboBox:focus, QAbstractSpinBox:focus,
QPushButton#primary:focus { border: 2px solid #69b5ff; }
QTabBar:focus::tab:selected { background: #203d47; }
QProgressBar { background: #25334b; border: 0; }
QProgressBar::chunk { background: #5de0cb; }
"""
