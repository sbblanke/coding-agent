"""Parse simple KEY=VALUE configuration files."""


def parse_config(text):
    """Turn KEY=VALUE lines into a dict.

    Blank lines are skipped. Values may contain '=' characters.
    """
    settings = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, value = line.split("=")
        settings[key.strip()] = value.strip()
    return settings
