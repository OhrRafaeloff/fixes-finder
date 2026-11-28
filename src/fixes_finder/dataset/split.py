"""Decide whether a fix goes in the dev set, the test set, or neither.

Why split by date: a model may have memorized fixes that existed before its
training cutoff. Test fixes are all written after the newest model's cutoff
(June 2026) plus a margin, so the model cannot have seen them.
"""

from datetime import UTC, date, datetime

from fixes_finder.dataset.models import Split

DEV_START = date(2025, 1, 1)  # dev: 2025-01-01 up to (not including) DEV_END
DEV_END = date(2026, 6, 1)
TEST_START = date(2026, 8, 1)  # test: on or after this day
# June and July 2026 are a buffer, in neither set: patches are public on
# mailing lists weeks before they are merged.


def assign_split(author_date: datetime) -> Split | None:
    """Return "dev", "test", or None if the date falls outside both windows."""
    day = author_date.astimezone(UTC).date()  # compare in UTC, not the author's timezone
    if day >= TEST_START:
        return "test"
    if DEV_START <= day < DEV_END:
        return "dev"
    return None
