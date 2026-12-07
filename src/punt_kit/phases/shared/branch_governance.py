"""Whether rules govern a branch, and the status checks they require."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

if TYPE_CHECKING:
    from collections.abc import Iterable


@final
class BranchGovernance:
    """The governance of one branch: governed or not, and its required checks.

    The release reads it for the base branch of the release pull request.

    Branch protection names required checks in ``required_status_checks``
    (``contexts``, and ``checks[].context``); a ruleset names them in each
    ``required_status_checks`` rule's ``parameters``. A field this class
    cannot read contributes no names, so the wait falls back to the checks GitHub
    marks required on the pull request.
    """

    __slots__ = ("_governed", "_required")

    _governed: bool
    _required: frozenset[str]

    def __new__(cls, *, governed: bool, required: Iterable[str] = ()) -> Self:
        """Record whether the branch is governed and the check names it requires."""
        self = super().__new__(cls)
        self._governed = governed
        self._required = frozenset(required)
        return self

    @classmethod
    def from_protection(cls, protection: object) -> Self:
        """Read the required checks from a decoded branch-protection response."""
        checks = cls._field(protection, "required_status_checks")
        names = [
            *cls._strings(checks.get("contexts")),
            *cls._contexts(checks.get("checks")),
        ]
        return cls(governed=True, required=names)

    @classmethod
    def from_rules(cls, rules: list[object]) -> Self:
        """Read the required checks from the active rules of a branch."""
        names: list[str] = []
        for rule in rules:
            fields = cls._as_object(rule)
            if fields.get("type") == "required_status_checks":
                parameters = cls._field(fields, "parameters")
                names.extend(cls._contexts(parameters.get("required_status_checks")))
        return cls(governed=bool(rules), required=names)

    @property
    def governed(self) -> bool:
        """Whether branch protection or a ruleset governs the branch."""
        return self._governed

    def merged(self, other: BranchGovernance) -> BranchGovernance:
        """Combine two sources of governance for the same branch."""
        return BranchGovernance(
            governed=self._governed or other._governed,
            required=self._required | other._required,
        )

    def missing_from(self, listed: Iterable[str]) -> str:
        """Join, sorted, the required check names absent from ``listed``.

        Args:
            listed: The names of the checks GitHub lists as required on the
                pull request; a same-name check it does not mark required
                belongs to another app and does not count.
        """
        return ", ".join(sorted(self._required.difference(listed)))

    @staticmethod
    def _as_object(raw: object) -> dict[str, object]:
        """Return ``raw`` as a JSON object, or an empty one if it is not."""
        return cast("dict[str, object]", raw) if isinstance(raw, dict) else {}

    @classmethod
    def _field(cls, raw: object, key: str) -> dict[str, object]:
        """Return the object at ``raw[key]``, or an empty one."""
        return cls._as_object(cls._as_object(raw).get(key))

    @staticmethod
    def _strings(raw: object) -> list[str]:
        """Return the strings of a JSON array, or none if it is not one."""
        items = cast("list[object]", raw) if isinstance(raw, list) else []
        return [item for item in items if isinstance(item, str)]

    @classmethod
    def _contexts(cls, raw: object) -> list[str]:
        """Return the ``context`` names of a JSON array of check objects."""
        items = cast("list[object]", raw) if isinstance(raw, list) else []
        return cls._strings([cls._as_object(item).get("context") for item in items])
