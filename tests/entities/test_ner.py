import pytest

from trinhsat.entities.ner import extract_entities, spans_from_tags

# Định dạng thật của underthesea 9.5: (từ, POS, chunk, NER)
SENT = [("Ông", "Nc", "B-NP", "O"), ("Nguyễn Văn An", "Np", "B-NP", "B-PER"), (",", "CH", "O", "O"),
        ("Công ty", "N", "B-NP", "B-ORG"), ("VinFast", "Np", "I-NP", "I-ORG"), ("đến", "V", "B-VP", "O"),
        ("Thành phố", "N", "B-NP", "B-LOC"), ("Hồ Chí Minh", "Np", "B-NP", "I-LOC"), (".", "CH", "O", "O")]


def test_spans_from_tags():
    assert spans_from_tags(SENT) == [("Nguyễn Văn An", "PERSON"), ("Công ty VinFast", "ORG"),
                                     ("Thành phố Hồ Chí Minh", "LOC")]


def test_spans_skip_misc_and_short():
    toks = [("X", "Np", "B-NP", "B-PER"), ("Euro", "Np", "B-NP", "B-MISC"), ("Hà_Nội", "Np", "B-NP", "B-LOC")]
    assert spans_from_tags(toks) == [("Hà Nội", "LOC")]


def test_junk_spans_are_dropped():
    # Rác thật gặp ở lượt chạy đầu: danh từ chung đứng một mình, mốc thời gian, dấu câu thừa.
    toks = [("Bộ", "N", "B-NP", "B-ORG"), (",", "CH", "O", "O"),
            ("năm", "N", "B-NP", "B-LOC"), ("2026", "M", "I-NP", "I-LOC"), (",", "CH", "O", "O"),
            ("Tháng 11", "N", "B-NP", "B-LOC"), (",", "CH", "O", "O"),
            ("TP.HCM.", "Np", "B-NP", "B-LOC"), (",", "CH", "O", "O"),
            ("Bộ Y tế", "Np", "B-NP", "B-ORG"), (",", "CH", "O", "O"),
            ("2026", "M", "B-NP", "B-ORG")]
    assert spans_from_tags(toks) == [("TP.HCM", "LOC"), ("Bộ Y tế", "ORG")]


def test_extract_entities_counts_across_sentences():
    c = extract_entities("câu 1. câu 2.", ner_fn=lambda s: SENT, sent_fn=lambda t: ["câu 1.", "câu 2."])
    assert c[("Nguyễn Văn An", "PERSON")] == 2
    assert len(c) == 3


@pytest.mark.slow
def test_extract_entities_real_underthesea():
    c = extract_entities("Ông Nguyễn Văn An đã đến Thành phố Hồ Chí Minh hôm qua.")
    assert ("Nguyễn Văn An", "PERSON") in c


def test_clean_entity_name_for_ai_output():
    from trinhsat.entities.ner import clean_entity_name

    assert clean_entity_name("Công ty Cổ phần") is None
    assert clean_entity_name("Chính phủ") is None
    assert clean_entity_name("  Bộ Tài chính. ") == "Bộ Tài chính"
    assert clean_entity_name("Công ty Cổ phần Vàng bạc Đá quý Phú Nhuận") == "Công ty Cổ phần Vàng bạc Đá quý Phú Nhuận"
