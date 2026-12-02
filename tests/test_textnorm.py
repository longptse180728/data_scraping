import unicodedata
from trinhsat.textnorm import nfc, norm_term


def test_nfc_composes_vietnamese():
    decomposed = unicodedata.normalize("NFD", "Hà Nội")
    assert decomposed != "Hà Nội"
    assert nfc(decomposed) == "Hà Nội"


def test_norm_term_lowercases_and_collapses_spaces():
    assert norm_term("  Bệnh   Viện\tĐa Khoa ") == "bệnh viện đa khoa"


def test_norm_term_nfc():
    assert norm_term(unicodedata.normalize("NFD", "Đấu Giá")) == "đấu giá"
