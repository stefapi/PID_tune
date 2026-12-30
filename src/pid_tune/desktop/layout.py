"""Size desktop controls using the active translation and Qt font metrics."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QSizePolicy,
    QWidget,
)


class ActionRow(QWidget):
    """Move a group of related controls to a second line when space runs out."""

    def __init__(self, left, right):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.groups = []
        for items in (left, right):
            group = QHBoxLayout()
            for item in items:
                if isinstance(item, QComboBox):
                    item.currentTextChanged.connect(item.setToolTip)
                    item.setToolTip(item.currentText())
                group.addWidget(item)
            self.groups.append(group)
            self.row.addLayout(group)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        needed = sum(group.sizeHint().width() for group in self.groups)
        self.row.setDirection(
            QBoxLayout.Direction.TopToBottom
            if event.size().width() < needed + self.row.spacing()
            else QBoxLayout.Direction.LeftToRight
        )


class TranslatedHeader(QHeaderView):
    """Share spare space while keeping headings readable on narrow tables."""

    def __init__(self, table):
        super().__init__(Qt.Orientation.Horizontal, table)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setMinimumSectionSize(50)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.fit()

    def fit(self):
        remaining = self.viewport().width()
        widths = {}
        for i in range(self.count()):
            if self.isSectionHidden(i):
                continue
            minimum = max(60, self.sectionSizeHint(i) + 10)
            if self.sectionResizeMode(i) != QHeaderView.ResizeMode.Fixed:
                if self.sectionSize(i) < minimum:
                    self.resizeSection(i, minimum)
                remaining -= self.sectionSize(i)
            else:
                widths[i] = minimum
        # Reserve the longest labels first. If even the minimums do not fit,
        # QTableView provides horizontal scrolling.
        for i in sorted(widths, key=widths.get, reverse=True):
            width = max(widths[i], remaining // len(widths))
            del widths[i]
            self.resizeSection(i, width)
            remaining -= width
