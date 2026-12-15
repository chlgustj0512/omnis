"""Stream a regular file into an OMNIS read-only virtio block image."""
import argparse
from pathlib import Path
import struct
import zlib

SECTOR = 512
PAGE = 4096
LIMIT = 1 << 51


def header(size):
    if not 0 <= size <= LIMIT:
        raise ValueError("이 기기용 파일은 2 PiB까지입니다.")
    return struct.pack("<8sQQ", b"OMDISK1\0", size, size ^ ((1 << 64) - 1)).ljust(SECTOR, b"\0")


def write_page(stream, number, data):
    if not 1 <= number <= LIMIT // PAGE or not 0 < len(data) <= PAGE:
        raise ValueError("블록 번호와 본문 크기를 확인하세요.")
    data = data.ljust(PAGE, b"\0")
    stream.write(struct.pack("<QQ", number, zlib.adler32(data)).ljust(SECTOR, b"\0"))
    stream.write(data)


def pack(source, target):
    if not source.is_file():
        raise ValueError("입력은 일반 파일이어야 합니다.")
    with source.open("rb") as raw:
        if source.stat().st_size > LIMIT:
            raise ValueError("이 기기용 파일은 2 PiB까지입니다.")
        with target.open("xb") as image:
            # Interrupted output must not carry a valid header.
            image.write(bytes(SECTOR))
            size = 0
            while data := raw.read(PAGE):
                write_page(image, size // PAGE + 1, data)
                size += len(data)
                if len(data) != PAGE:
                    if raw.read(1):
                        raise ValueError("입력 파일의 길이가 바뀌었습니다.")
                    break
            if size != source.stat().st_size:
                raise ValueError("입력 파일의 길이가 바뀌었습니다.")
            image.seek(0)
            image.write(header(size))
    return size


def device(name):
    path = str(name).replace(",", ",,")
    return ("-global", "virtio-mmio.force-legacy=false",
            "-drive", f"if=none,id=omdisk,format=raw,readonly=on,file={path}",
            "-device", "virtio-blk-device,drive=omdisk")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="읽기 전용 기기 디스크를 새 파일로 만듭니다.")
    cli.add_argument("source", type=Path)
    cli.add_argument("target", type=Path)
    args = cli.parse_args()
    try:
        size = pack(args.source, args.target)
    except (OSError, ValueError) as error:
        cli.error(str(error))
    print(f"{size}바이트")
    print(" ".join(value if i % 2 == 0 else f'"{value}"'
                   for i, value in enumerate(device(args.target))))
