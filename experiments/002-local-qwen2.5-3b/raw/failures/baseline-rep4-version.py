def parse_version(s):
    # Pads missing minor and patch versions with zeros
    parts = s.split(".")
    parts.extend([0, 0])  # Ensure at least a trailing (major, minor) pair is present
    return tuple(int(p) for p in parts)
