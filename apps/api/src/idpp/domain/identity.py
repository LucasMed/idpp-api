"""Pure identity rules that do not depend on frameworks or persistence."""

from __future__ import annotations


def normalize_username(username: str) -> tuple[str, str]:
    display_name = username.strip()
    normalized = display_name.casefold()
    if "\x00" in normalized:
        raise ValueError("Username cannot contain NUL.")
    if not normalized or len(normalized) > 120:
        raise ValueError("Username must contain between 1 and 120 characters.")
    if any(character.isspace() for character in normalized):
        raise ValueError("Username cannot contain whitespace.")
    return display_name, normalized
