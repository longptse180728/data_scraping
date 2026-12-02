from trinhsat.entities.canonical import alias_norm


def test_alias_norm():
    assert alias_norm("TP.HCM") == alias_norm("tphcm") == "tphcm"
    assert alias_norm("  Thành   phố Hồ Chí Minh ") == "thành phố hồ chí minh"
