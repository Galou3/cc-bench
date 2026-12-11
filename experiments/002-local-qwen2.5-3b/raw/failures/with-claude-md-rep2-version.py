def parse_version(s):
    parts = s.split(".")
    # Pad missing minor and patch with zeros by ensuring every part is at least 1 character long.
    padded_parts = [(int(part) if len(part) > 0 else 0) for part in parts]
    return tuple(padded_parts)
