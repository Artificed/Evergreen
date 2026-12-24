import gzip


def pack(text: str) -> bytes:
    return gzip.compress(text.encode(), mtime=0)


def unpack(packed: bytes) -> str:
    return gzip.decompress(packed).decode()
