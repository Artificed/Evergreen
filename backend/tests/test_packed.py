from evergreen.adapters.packed import pack, unpack


def test_a_packed_text_is_smaller_and_comes_back_the_same() -> None:
    text = '{"name": "Zo\u00eb"}' * 100

    assert unpack(pack(text)) == text
    assert len(pack(text)) < len(text) / 10


def test_the_same_text_is_always_packed_the_same_way() -> None:
    assert pack("a") == pack("a")
