"""Decode PC-relative J and B offsets without the optional emulator."""


def signed(v,width):
    return v-(1<<width) if v>>(width-1) else v


def decoded(word):
    op=word&127
    if op==111:
        return signed((word>>31<<20)|(word&0xff000)|((word>>20&1)<<11)|((word>>21&1023)<<1),21)
    if op==99:
        return signed((word>>31<<12)|((word>>7&1)<<11)|((word>>25&63)<<5)|((word>>8&15)<<1),13)
    return None
