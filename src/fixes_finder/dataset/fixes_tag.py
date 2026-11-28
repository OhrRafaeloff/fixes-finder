"""Find `Fixes:` tags in a commit message."""

from pydantic import BaseModel


class FixesTag(BaseModel):
    """One `Fixes:` line, e.g. Fixes: 9d608a40c2d4 ("net/mlx5e: TC, track peer flows")."""

    sha: str  # abbreviated commit id, lowercase hex, 7 to 40 characters
    subject: str | None  # text inside the quotes/parentheses; None if there is none


def parse_fixes_tags(message: str) -> list[FixesTag]:
    """Return every `Fixes:` tag in `message`, in order. [] if there are none.

    Only lines that START with `Fixes:` count, so prose like "this fixes the bug" is ignored.
    """
    tags: list[FixesTag] = []  # Empty list for FixesTag objects

    for line in message.splitlines():
        if line.startswith("Fixes:"):
            sha = line.split()[1]  # get the second word, which is the SHA
            tags.append(FixesTag(sha=sha.lower(), subject=subject_of(line)))
    return tags


def subject_of(line: str) -> str | None:
    """Text between the first "(" and the last ")", without quotes. None if there's no "("."""
    start = line.find("(")
    if start == -1:  # find() returns -1 when it finds nothing
        return None
    end = line.rfind(")")  # rfind searches from the right, so this is the LAST ")"
    if end < start:  # no ")" because the subject wrapped onto the next line
        end = len(line)  # so take everything to the end of this line
    subject = line[start + 1 : end].strip().strip("'\"")  # drop spaces, then ' and " quotes
    return subject or None  # an empty string counts as "no subject"
