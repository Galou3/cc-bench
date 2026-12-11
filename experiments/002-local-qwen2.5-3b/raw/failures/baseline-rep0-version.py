def parse_version(s):
    parts = s.split('.')
    
    # Pad missing minor and patch with zeros
    version_parts = [int(part) if part.isdigit() else 0 for part in parts]
    
    return tuple(version_parts[:3])  # Ensure the result is always a 3-tuple.
