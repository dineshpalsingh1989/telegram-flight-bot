import itertools, string
def gen_words(n):
    """letters-only distinct words; every 2nd is non-ASCII (CJK pair or accented)."""
    out = []
    asc = ("".join(p) for p in itertools.product(string.ascii_lowercase, repeat=5))
    cjk = ("".join(p) for p in itertools.product([chr(c) for c in range(0x4E00, 0x4E00 + 400)], repeat=2))
    for i in range(n):
        out.append("zq" + next(asc) if i % 2 == 0 else next(cjk))
    return out
