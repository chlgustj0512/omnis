"""Emit the numeric Unicode 16.0.0 tables used by the Omnis bootstrap normalizer.

The executable reads Omnis constants. Python is used only to regenerate them.
The implementation of the normalization algorithm lives in 이름정규화.omni.
"""
from pathlib import Path
import re
import unicodedata as ucd


HERE = Path(__file__).resolve().parent
BASE = 0x110000


def render():
    if ucd.unidata_version != "16.0.0":
        raise RuntimeError("Regeneration needs Unicode 16.0.0.")
    decomposition, classes, composition = {}, {}, {}
    for key in range(BASE):
        char = chr(key)
        combining = ucd.combining(char)
        if combining:
            classes[key] = [combining]
        if 0xAC00 <= key <= 0xD7A3:
            continue  # The Omnis code handles all modern Hangul syllables algorithmically.
        mapping = ucd.decomposition(char)
        if not mapping or mapping.startswith("<"):
            continue
        decomposition[key] = list(map(ord, ucd.normalize("NFD", char)))
        pair = [int(s, 16) for s in mapping.split()]
        if len(pair) == 2 and ucd.normalize("NFC", "".join(map(chr, pair))) == char:
            composition[pair[0] * BASE + pair[1]] = [key]

    lines = []
    serial = 100
    for name, table in (("분해표", decomposition), ("순서표", classes), ("합성표", composition)):
        def branch(label, rows):
            nonlocal serial
            n = serial
            serial += 1
            lines.extend((f"{n} 함수 {label} 모듈:글자분석", f"{n}-1 입력 key 종류:정수",
                          f"{n}-2 출력 목록<정수>"))
            if label == name or len(rows) <= 128:
                lines.extend((f"{n}-3 조건 값:key<{rows[0][0]} 또는 key>{rows[-1][0]}",
                              f"{n}-3-1 참일때", f"{n}-3-1-1 반환 []", f"{n}-3-2 거짓일때"))
            if len(rows) <= 128:
                keys = [k for k, _ in rows]
                values = [cp for _, entry in rows for cp in entry]
                offsets = []
                if len(values) != len(keys):
                    offsets = [1]
                    for _, entry in rows:
                        offsets.append(offsets[-1] + len(entry))
                columns = [",".join(map(str, column)) for column in (keys,values,offsets)]
                lines.extend((f"{n}-4 반환 표읽기(key:key,keys:[{columns[0]}],values:[{columns[1]}],offsets:[{columns[2]}])",""))
                return
            mid = len(rows) // 2
            lines.extend((f"{n}-4 조건 값:key<={rows[mid-1][0]}",
                          f"{n}-4-1 참일때", f"{n}-4-1-1 반환 {label}좌(key)",
                          f"{n}-4-2 거짓일때", f"{n}-4-2-1 반환 {label}우(key)", ""))
            branch(label + "좌", rows[:mid])
            branch(label + "우", rows[mid:])
        branch(name, sorted(table.items()))
    return "\n".join(lines) + "\n"


def render_keywords():
    seed = (HERE.parents[1] / "seed/words.inc").read_text(encoding="utf8")
    names = re.search(r'kind_names\[\]=\{([^}]+)\}', seed)[1]
    aliases = seed.split("static const Alias aliases[]={", 1)[1].split("};", 1)[0]
    pairs = dict(re.findall(r'\{"([a-z_]+)","([^"]+)"\}', aliases))
    lines = ["90 함수 문장종류 모듈:글자분석", "90-1 입력 data 종류:목록<정수>", "90-2 출력 선택<글자>"]
    for i, word in enumerate(re.findall(r'"(\w+)"', names), 3):
        forms = [",".join(map(str, map(ord, text))) for text in (word, pairs[word])]
        lines.extend((f"90-{i} 조건 값:data=[{forms[0]}] 또는 data=[{forms[1]}]",
                      f"90-{i}-1 참일때", f'90-{i}-1-1 반환 있음("{word}")', f"90-{i}-2 거짓일때"))
    lines.append(f"90-{i + 1} 반환 없음")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    (HERE / "유니코드표.omni").write_bytes(render().encode())
    (HERE / "문장종류.omni").write_bytes(render_keywords().encode())
