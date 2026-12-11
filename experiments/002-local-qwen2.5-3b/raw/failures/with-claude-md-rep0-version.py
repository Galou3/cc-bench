def parse_version(s):
    parts = s.split('.')
    version_tuple_length = 3
    padded_parts = []
    
    for index, part in enumerate(parts):
        if not part:
            padded_parts.append('0')
        else:
            padded_parts.append(part)
            
    # Pad missing minor/patch with zeros to ensure a 3-tuple
    while len(padded_parts) < version_tuple_length:
        padded_parts.insert(1, '0')  # Insert at index 1 for padding
    
    return tuple(int(part) for part in padded_parts)
