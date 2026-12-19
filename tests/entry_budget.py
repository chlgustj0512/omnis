"""Independent budget-field checks for the fixed cross-generation fixtures.

The bootstrap still emits precharged OBC1 and board images. Check its exact
historical debit as well as the current zero debit. Compare every other byte.
These helpers transform only in-memory test expectations, never a build input.
"""
from hashlib import sha256
import struct


def obc_entry(data, debit, target=0):
    assert data[:8] == b"OBC1\r\n\x1a\n" and sha256(data[:-64]).hexdigest().encode() == data[-64:]
    # Small unlocked programs. Refuse a new profile or a wider integer
    # instead of silently guessing which byte to inspect.
    if data[8] in (1, 2, 4):
        offset = 9
    else:
        assert data[8:11] in (bytes([8, 1, 0]), bytes([7, 2, 2]), bytes([15, 1, 0]))
        offset = 11
    assert data[offset] == debit and 0 <= debit < 128 and 0 <= target < 128
    payload = data[:offset] + bytes([target]) + data[offset+1:-64]
    return payload + sha256(payload).hexdigest().encode()


def obc_hash(path, debit):
    return sha256(obc_entry(path.read_bytes(), debit)).hexdigest()


def board_hash(path, debit):
    data = path.read_bytes()
    if data.startswith(b"\x7fELF"):
        start = int.from_bytes(data[72:80], "little")
    else:
        start = 0

    # The boot stub loads x18 with ADDI, SLLI 11, ADDI. Prove all
    # three words, including register and immediate, before comparison.
    def budget(n):
        hi, lo = divmod(1_000_000 - n, 2048)
        assert hi and lo
        return struct.pack("<III", (hi << 20) | (18 << 7) | 0x13,
                           (11 << 20) | (18 << 15) | (1 << 12) | (18 << 7) | 0x13,
                           (lo << 20) | (18 << 15) | (18 << 7) | 0x13)

    # Programs with a ROM text segment start with its five-word seal.
    if struct.unpack_from("<I", data, start)[0] == (0x4F4 << 20) | 0x13:
        start += 5 * 4
    pos = start + 8  # two words establish the stack pointer
    assert data[pos:pos+12] == budget(debit), path
    return sha256(data[:pos] + budget(0) + data[pos+12:]).hexdigest()
