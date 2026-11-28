"""Bounded thread-safe in-memory store for entries awaiting human confirmation."""

from __future__ import annotations

from collections import OrderedDict
from threading import RLock
from uuid import UUID

from .models import ApprovalStatus, NormalisedEntry, PendingPatchRequest


class PendingEntryNotFoundError(KeyError):
    """Raised when a pending entry ID does not exist."""


class PendingEntryStateError(ValueError):
    """Raised when attempting an invalid transition on a non-pending entry."""


class BoundedPendingStore:
    """In-memory FIFO-bounded store for fetched RSS entries prior to approval.

    Never writes to PostgreSQL.
    """

    def __init__(self, max_entries: int = 500) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._entries: OrderedDict[UUID, NormalisedEntry] = OrderedDict()
        self._lock = RLock()

    @property
    def max_capacity(self) -> int:
        return self._max_entries

    def count(self, status: ApprovalStatus | None = None) -> int:
        with self._lock:
            if status is None:
                return len(self._entries)
            return sum(1 for item in self._entries.values() if item.approval_status == status)

    def add_many(self, entries: list[NormalisedEntry]) -> list[NormalisedEntry]:
        with self._lock:
            stored: list[NormalisedEntry] = []
            for entry in entries:
                copy = entry.model_copy(deep=True)
                self._entries[copy.id] = copy
                self._entries.move_to_end(copy.id)
                stored.append(copy.model_copy(deep=True))
                while len(self._entries) > self._max_entries:
                    self._entries.popitem(last=False)
            return stored

    def list_entries(self, status: ApprovalStatus | None = "pending") -> list[NormalisedEntry]:
        with self._lock:
            items = list(self._entries.values())
            if status is not None:
                items = [item for item in items if item.approval_status == status]
            return [item.model_copy(deep=True) for item in reversed(items)]

    def get(self, entry_id: UUID) -> NormalisedEntry | None:
        with self._lock:
            entry = self._entries.get(entry_id)
            return entry.model_copy(deep=True) if entry is not None else None

    def patch(self, entry_id: UUID, patch_req: PendingPatchRequest) -> NormalisedEntry:
        with self._lock:
            entry = self._entries.get(entry_id)
            if entry is None:
                raise PendingEntryNotFoundError(f"Pending entry {entry_id} not found")
            if entry.approval_status != "pending":
                raise PendingEntryStateError(
                    f"Entry {entry_id} cannot be amended because status is {entry.approval_status!r}"
                )

            updates: dict[str, object] = {}
            for field_name in patch_req.model_fields_set:
                if field_name == "metadata":
                    new_meta = dict(entry.metadata)
                    if patch_req.metadata is not None:
                        new_meta.update(patch_req.metadata)
                    updates["metadata"] = new_meta
                else:
                    updates[field_name] = getattr(patch_req, field_name)

            updated = entry.model_copy(update=updates, deep=True)
            self._entries[entry_id] = updated
            return updated.model_copy(deep=True)

    def mark_approved(self, entry_id: UUID) -> NormalisedEntry:
        with self._lock:
            entry = self._entries.get(entry_id)
            if entry is None:
                raise PendingEntryNotFoundError(f"Pending entry {entry_id} not found")
            if entry.approval_status != "pending":
                raise PendingEntryStateError(
                    f"Entry {entry_id} has already been {entry.approval_status}"
                )
            updated = entry.model_copy(update={"approval_status": "approved"}, deep=True)
            self._entries[entry_id] = updated
            return updated.model_copy(deep=True)

    def mark_rejected(self, entry_id: UUID) -> NormalisedEntry:
        with self._lock:
            entry = self._entries.get(entry_id)
            if entry is None:
                raise PendingEntryNotFoundError(f"Pending entry {entry_id} not found")
            if entry.approval_status != "pending":
                raise PendingEntryStateError(
                    f"Entry {entry_id} has already been {entry.approval_status}"
                )
            updated = entry.model_copy(update={"approval_status": "rejected"}, deep=True)
            self._entries[entry_id] = updated
            return updated.model_copy(deep=True)
