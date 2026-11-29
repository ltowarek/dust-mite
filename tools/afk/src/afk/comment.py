"""Build the text of an AFK App comment in its fixed format."""


def end_with_run_line(text: str, url: str) -> str:
    """Return `text` with `**Run:** <url>` as its last line."""
    return f"{text.rstrip()}\n\n**Run:** {url}"
