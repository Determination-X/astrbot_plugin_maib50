"""Parse /mai alias arguments without treating song apostrophes as shell quotes."""

import re

if __package__:
    from .alias_manager import strip_title_input
else:
    from alias_manager import strip_title_input


def parse_alias_command(arguments: str) -> tuple[str, str, str]:
    """Return action, alias/keyword/ID, and song title.

    Only a double-quoted alias is special; the song title stays literal.
    """
    parts = arguments.lstrip().split(maxsplit=1)
    if not parts:
        return "", "", ""

    action = parts[0].casefold()
    remainder = parts[1].lstrip() if len(parts) > 1 else ""
    if not remainder:
        return action, "", ""

    if remainder.startswith('"'):
        closing = remainder.find('"', 1)
        if closing < 0 or (
            closing + 1 < len(remainder) and not remainder[closing + 1].isspace()
        ):
            raise ValueError("别名双引号未正确闭合；多词别名请用成对双引号括起来。")
        alias = remainder[1:closing]
        title = strip_title_input(remainder[closing + 1 :])
    else:
        match = re.match(r"(\S+)(.*)", remainder, re.DOTALL)
        alias = match[1]
        title = strip_title_input(match[2])

    if action == "list" and title:
        alias = f"{alias} {title}"
        title = ""

    return action, alias, title


def song_title_candidates(title: str) -> tuple[str, ...]:
    """Try a literal title first, then optionally remove paired input quotes."""
    if len(title) >= 2 and title[0] == title[-1] and title[0] in ("'", '"'):
        return title, title[1:-1]
    return (title,)
