def parse_version(s):
    # Pads missing minor and patch versions with zeros.
    parts = s.split(".")
    major, minor, patch = [int(part) if part.isdigit() else 0 for part in parts]
    return (major, minor, patch)
