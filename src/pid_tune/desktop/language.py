"""Desktop language selection. Panel labels are initialized on first import."""

from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QSettings, QTranslator
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QPushButton

from .. import i18n
from ..i18n import LANGUAGES


def system_language(locale: QLocale) -> str:
    language = locale.name().split("_")[0]
    if language == "pt":
        return "pt-BR"
    if language == "zh":
        return "zh-CN"
    return language if language in LANGUAGES else "en"


def preferences(cache: Path) -> QSettings:
    return QSettings(str(cache / "language.ini"), QSettings.Format.IniFormat)


def preferred(cache: Path) -> str:
    code = preferences(cache).value("language")
    if code in LANGUAGES:
        return code
    return system_language(QLocale.system())


def configure(app: QApplication, cache: Path, override: str | None) -> None:
    code = override or preferred(cache)
    i18n.select(code)
    locale = QLocale(code.replace("-", "_"))
    QLocale.setDefault(locale)
    if code != "en":
        translator = QTranslator(app)
        directory = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if translator.load(locale, "qtbase", "_", directory):
            app.installTranslator(translator)


class LanguageButton(QPushButton):
    def __init__(self, cache: Path):
        current = i18n.code
        super().__init__(current.upper())
        self.cache = cache
        self.setAccessibleName(i18n.text("Language"))
        self.setToolTip(i18n.text("Language"))
        menu = QMenu(self)
        self.setMenu(menu)
        for code, name in LANGUAGES.items():
            action = menu.addAction(name)
            action.setData(code)
            action.setCheckable(True)
        menu.aboutToShow.connect(self.refresh)
        menu.triggered.connect(lambda action: self.save(action.data()))

    def refresh(self):
        code = preferred(self.cache)
        for action in self.menu().actions():
            action.setChecked(action.data() == code)

    def save(self, code: str):
        settings = preferences(self.cache)
        settings.setValue("language", code)
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            QMessageBox.warning(
                self,
                "PID Tune",
                i18n.text("Could not save your language preference."),
            )
        elif code != i18n.code:
            QMessageBox.information(
                self,
                "PID Tune",
                i18n.text(
                    "English will be used the next time you start PID Tune.",
                    language=code,
                ),
            )
