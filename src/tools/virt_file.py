"""Pack a data file for an OMNIS --rv64-virt --file-in program."""
import argparse
import struct
import zlib
from pathlib import Path

BASE = 0x81000000
LIMIT = 1 << 24
HEADER = struct.Struct("<8sII")


def pack(source, target):
    # Bound the read even if the input changes size after the user selects it.
    with source.open("rb") as stream:
        payload = stream.read(LIMIT + 1)
    if len(payload) > LIMIT:
        raise ValueError("이 기기의 파일 입력은 16 MiB까지입니다.")
    with target.open("xb") as stream:
        stream.write(HEADER.pack(b"OMFILE1\0", len(payload), zlib.adler32(payload)))
        stream.write(payload)
        stream.write(b"\xa5")
    return len(payload)


def loader(name):
    # A literal comma in a QEMU option value needs a second comma.
    return f"loader,file={str(name).replace(',', ',,')},addr={BASE:#x},force-raw=on"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="기기의 별도 읽기 전용 입력을 만듭니다.")
    cli.add_argument("source", type=Path)
    cli.add_argument("target", type=Path)
    args = cli.parse_args()
    try:
        size = pack(args.source, args.target)
    except (OSError, ValueError) as error:
        cli.error(str(error))
    print(f'{size}바이트\n-device "{loader(args.target)}"')
