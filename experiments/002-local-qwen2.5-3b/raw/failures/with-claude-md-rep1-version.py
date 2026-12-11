def parse_version(s):
    parts = s.split(".")
    version_tuple = tuple(int(part) if part.isdigit() else 0 for part in parts)
    # Padding missing minor/patch with zeros
    return version_tuple + (0, 0,)
