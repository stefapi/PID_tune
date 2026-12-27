"""Palette for the Qt desktop application."""

STYLE = """
QWidget { background: #0b1019; color: #e8eef8; font-size: 14px; }
QLabel { background: transparent; }
QLabel#brand { font-size: 23px; font-weight: 700; }
QLabel#title { font-size: 24px; font-weight: 600; }
QLabel#muted { color: #a7b6ca; font-size: 13px; }
QLabel#eyebrow { color: #60d9c7; font-weight: 600; font-size: 12px; }
QPushButton, QLineEdit { background: #1c283b; border: 1px solid #334259;
    border-radius: 6px; padding: 9px 16px; }
QPushButton:hover { background: #293951; }
QPushButton#primary { background: #2663d6; color: white; font-weight: 700; border: 0; }
QPushButton#primary:hover { background: #2d68df; }
QPushButton:disabled { color: #a7b6ca; background: #192334; }
QPushButton:focus, QLineEdit:focus { border: 1px solid #69b5ff; }
QListWidget, QTableWidget, QFrame#card { background: #131c29; border: 1px solid #263142;
    border-radius: 8px; outline: none; }
QListWidget::item { padding: 14px 10px; border-bottom: 1px solid #28354a; }
QListWidget::item:selected { background: #1a3051; color: #8fbeff; border-left: 3px solid #77afff; }
QTableWidget { gridline-color: #26354c; selection-background-color: #23465a; selection-color: #ffffff; }
QHeaderView::section { color: #a7b6ca; background: #1e2c42; border: 0; padding: 8px; }
QTabWidget::pane { border: 0; }
QTabBar::tab { border: 0; padding: 12px 14px; color: #a7b6ca; }
QTabBar::tab:selected { border-bottom: 2px solid #77afff; color: #77afff; }
QListWidget:focus, QTableWidget:focus, QComboBox:focus, QAbstractSpinBox:focus,
QPushButton#primary:focus { border: 2px solid #69b5ff; }
QTabBar:focus::tab:selected { background: #1a3051; }
QProgressBar { background: #25334b; border: 0; }
QProgressBar::chunk { background: #77afff; }
"""

STYLE += """
QFrame#sidebar {background:#101722; border-right:1px solid #263142;}
QFrame#sidebar QPushButton {background:transparent; color:#b1bed2; border:1px solid transparent;
    text-align:left; padding: 10px 12px; border-radius:9px;}
QFrame#sidebar QPushButton:hover {background:#243148;}
QFrame#sidebar QPushButton:checked {background:#1a3051; color:#8fbeff; font-weight:600;}
QFrame#sidebar QPushButton:disabled {color:#8493aa;}
QFrame#sidebar QPushButton#importFlight {background:#192334; border-color:#35455c; color:#e3edff;}
QFrame#sidebar QPushButton:focus, QFrame#sidebar QPushButton#importFlight:focus {border-color:#77afff;}
QLabel#logo {background:#3279ff; border-radius:10px; padding:6px;}
QLabel#category {color:#96a6bf; font-size:11px; font-weight:700; letter-spacing:1px; padding:16px 10px 6px;}
QLabel#pageTitle {font-size:30px; font-weight:700;}
QPushButton#dronePicker {background:transparent; color:#e8eef8; font-weight:600; padding:7px 22px 7px 6px; border-color:transparent;}
QPushButton#dronePicker:hover {background:#1a3051;}
QPushButton#dronePicker:focus {border-color:#77afff;}
QLabel#cardTitle {font-size:18px; font-weight:600;}
QPushButton[toolbar="true"] {padding:9px 10px;}
QPushButton#mode {background:#1a3051; color:#8fbeff; font-weight:600;}
QMenu {background:#131c29; border:1px solid #35455c;}
QMenu::item {padding:8px 26px;}
QMenu::item:selected {background:#1a3051;}
"""

STYLE += """
QFrame#dropZone {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #16263e, stop:0.72 #183356, stop:1 #112036);
    border:2px dashed #436797; border-radius:16px;}
QFrame#dropZone[dragging="true"] {background:#214479; border:2px solid #8fc0ff;}
QFrame#stepCard {background:#131c29; border:1px solid #263142; border-radius:16px;}
QLabel#step {color:#8fbeff; font-size:12px; font-weight:700; letter-spacing:1px;}
QLabel#welcomeText {color:#bfcee2; font-size:15px;}
QPushButton#learn {color:#8fbeff; background:transparent; border-color:transparent;}
QPushButton#learn:hover {background:#1a3051;}
QPushButton#learn:focus {border-color:#77afff;}
"""

STYLE += """
QFrame#healthHero {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #16263e, stop:0.72 #183356, stop:1 #112036);
    border:1px solid #2b4668; border-radius:16px;}
QPushButton#healthEntry {text-align:left; background:transparent; padding:0;
    border:1px solid transparent; border-bottom-color:#263142;}
QPushButton#healthEntry:hover {background:#192941;}
QPushButton#healthEntry:focus {border:1px solid #77afff;}
QLabel#entryTitle {font-weight:600;}
QLabel#healthIcon {padding:8px; border-radius:10px;}
QLabel#healthTag {padding:5px 9px; font-size:12px; font-weight:600; border-radius:7px;}
QLabel[tone="blue"] {background:#21314b; color:#88baff;}
QLabel[tone="neutral"] {background:#222e40; color:#bdcde4;}
QLabel[tone="good"] {background:#153633; color:#4cdeba;}
QLabel[tone="warn"] {background:#392e25; color:#ffc174;}
"""

STYLE += """
QComboBox#checkPicker {padding:9px 14px; background:#192941; border:1px solid #375279;
    border-radius:9px; color:#d5e5ff; font-weight:600;}
QComboBox#checkPicker:focus {border-color:#77afff;}
QComboBox#checkPicker QAbstractItemView {background:#131c29; selection-background-color:#1a3051;}
"""
