from app.csv_parser import EXPECTED_COLUMNS, build_search_text, parse_csv


def test_csv_shape_and_row_count():
    rows = parse_csv("farmacos_aprobados.csv")

    assert len(rows) == 1786
    assert list(rows[0].raw) == EXPECTED_COLUMNS


def test_trade_names_are_parsed_from_numpy_like_list():
    rows = {row.pref_name: row for row in parse_csv("farmacos_aprobados.csv")}

    assert rows["ABALOPARATIDE"].trade_names == ["Eladynos", "Tymlos"]


def test_multivalue_fields_are_normalized():
    rows = {row.pref_name: row for row in parse_csv("farmacos_aprobados.csv")}
    abatacept = rows["ABATACEPT"]

    assert abatacept.indications == [
        "immune system disease",
        "juvenile idiopathic arthritis",
        "psoriatic arthritis",
        "rheumatoid arthritis",
    ]
    assert abatacept.approved_symbols == ["CD80", "CD86"]
    assert abatacept.target_classes == ["Surface antigen"]


def test_search_text_contains_traceable_facts():
    rows = {row.pref_name: row for row in parse_csv("farmacos_aprobados.csv")}
    text = build_search_text(rows["ABIRATERONE"])

    assert "Farmaco: ABIRATERONE" in text
    assert "Indicaciones: neoplasm" in text
    assert "AR" in text
    assert "Cytochrome P450 17A1 inhibitor" in text
