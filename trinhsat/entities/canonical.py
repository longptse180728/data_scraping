from trinhsat.textnorm import norm_term


def alias_norm(name: str) -> str:
    """Khóa so khớp bí danh: NFC, chữ thường, gộp khoảng trắng, bỏ dấu chấm."""
    return norm_term(name.replace(".", ""))
