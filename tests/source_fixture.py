"""Reproducible package and node IDs for source-based test fixtures."""
import hashlib
import re
import uuid


def fixed_id(key):
    return str(uuid.UUID(bytes=hashlib.sha256(key.encode()).digest()[:16],version=4))


def pin(text, case, file_no, header):
    lines = [f'@package "{fixed_id(case)}" {{}}'] if header else []
    for line in text.splitlines():
        if re.match(r"^[0-9]",line) and '@id:"' not in line:
            path = line.split()[0]
            line += f' @id:"{fixed_id(f"{case}/{file_no}/{path}")}"'
        lines.append(line)
    return "\n".join(lines)+"\n"
