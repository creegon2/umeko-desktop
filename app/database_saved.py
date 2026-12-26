"""Small, cold-readable storage for Database saved questions.

Saved questions are a Desktop concern.  They intentionally live next to the
private database profile instead of in the engine's SQLite store so a cold
Database pane can render them before the daemon starts.  The file format is a
versioned object containing an ``items`` list.  Unknown top-level fields and
unknown item fields are retained when possible so a newer Desktop does not
destroy data written by an older one.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from uuid import uuid4


class SavedQuestionStore:
    """Read and write ``saved-questions.json`` under a private profile."""

    filename = "saved-questions.json"
    scopes = frozenset(("project", "global"))

    def __init__(self, private_root):
        self.private_root = Path(private_root)

    @property
    def path(self):
        return self.private_root / self.filename

    @staticmethod
    def _scope(scope):
        scope = str(scope or "global")
        if scope not in SavedQuestionStore.scopes:
            raise ValueError("Unsupported saved question scope.")
        return scope

    @staticmethod
    def _key(scope, scope_id):
        scope = SavedQuestionStore._scope(scope)
        value = str(scope_id or ("global" if scope == "global" else ""))
        if not value or value in (".", "..") or "/" in value or "\\" in value:
            raise ValueError("Invalid saved question scope id.")
        return scope, value

    def _read(self):
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, TypeError):
            value = {}
        if isinstance(value, list):
            value = {"version": 1, "items": value}
        if not isinstance(value, dict):
            value = {}
        items = value.get("items")
        if not isinstance(items, list):
            items = []
        value["version"] = value.get("version") or 1
        value["items"] = [item for item in items if isinstance(item, dict)]
        return value

    def _write(self, value):
        self.private_root.mkdir(parents=True, exist_ok=True)
        # A same-directory replace keeps readers from observing a partial JSON
        # document while the Desktop is refreshing the library.
        fd, name = tempfile.mkstemp(prefix="saved-questions-", suffix=".tmp",
                                    dir=str(self.private_root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            Path(name).replace(self.path)
        finally:
            try:
                Path(name).unlink()
            except FileNotFoundError:
                pass

    def list(self, scope, scope_id):
        scope, scope_id = self._key(scope, scope_id)
        rows = []
        for item in self._read()["items"]:
            if item.get("scope") == scope and str(item.get("scope_id")) == scope_id:
                rows.append(dict(item))
        rows.sort(key=lambda row: (-(float(row.get("updated_at") or 0)),
                                  str(row.get("id") or "")))
        return rows

    def save(self, scope, scope_id, payload):
        scope, scope_id = self._key(scope, scope_id)
        if not isinstance(payload, dict):
            raise ValueError("Saved question payload must be an object.")
        question = str(payload.get("question") or payload.get("text") or "").strip()
        if not question:
            raise ValueError("Saved question cannot be empty.")
        now = time.time()
        item = dict(payload)
        item["question"] = question
        item["scope"] = scope
        item["scope_id"] = scope_id
        item["id"] = str(item.get("id") or ("saved-" + uuid4().hex))
        item["updated_at"] = now
        item.setdefault("created_at", now)
        value = self._read()
        items = value["items"]
        replaced = False
        for index, old in enumerate(items):
            if old.get("id") == item["id"] and old.get("scope") == scope and str(old.get("scope_id")) == scope_id:
                item["created_at"] = old.get("created_at", item["created_at"])
                items[index] = item
                replaced = True
                break
        if not replaced:
            items.append(item)
        value["items"] = items
        self._write(value)
        return dict(item)

    def delete(self, scope, scope_id, item_id):
        scope, scope_id = self._key(scope, scope_id)
        item_id = str(item_id or "")
        if not item_id or item_id in (".", "..") or "/" in item_id or "\\" in item_id:
            raise ValueError("Invalid saved question id.")
        value = self._read()
        old = len(value["items"])
        value["items"] = [item for item in value["items"] if not (
            item.get("id") == item_id and item.get("scope") == scope
            and str(item.get("scope_id")) == scope_id)]
        if len(value["items"]) == old:
            return False
        self._write(value)
        return True


__all__ = ["SavedQuestionStore"]
