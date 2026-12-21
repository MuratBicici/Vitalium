"""List model that applies only the difference, so rows slide to their place instead of being rebuilt."""

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt


class Rows(QAbstractListModel):
    FIELDS = ("id", "name", "icon", "count", "cpu", "ram", "share", "closable", "note", "busy")

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []
        self._roles = {Qt.ItemDataRole.UserRole + 1 + i: name for i, name in enumerate(self.FIELDS)}

    def roleNames(self):
        return {role: name.encode() for role, name in self._roles.items()}

    def rowCount(self, parent=QModelIndex()):  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=0):
        name = self._roles.get(role)
        return self.rows[index.row()].get(name, "") if name and 0 <= index.row() < len(self.rows) else None

    def apply(self, new: list[dict]) -> None:
        none, stay = QModelIndex(), {row["id"] for row in new}
        for i in range(len(self.rows) - 1, -1, -1):
            if self.rows[i]["id"] not in stay:
                self.beginRemoveRows(none, i, i)
                del self.rows[i]
                self.endRemoveRows()
        for i, row in enumerate(new):
            at = next((n for n in range(i, len(self.rows)) if self.rows[n]["id"] == row["id"]), -1)
            if at < 0:
                self.beginInsertRows(none, i, i)
                self.rows.insert(i, row)
                self.endInsertRows()
                continue
            if at != i:
                self.beginMoveRows(none, at, at, none, i)
                self.rows.insert(i, self.rows.pop(at))
                self.endMoveRows()
            if self.rows[i] != row:
                self.rows[i] = row
                self.dataChanged.emit(self.index(i), self.index(i))
