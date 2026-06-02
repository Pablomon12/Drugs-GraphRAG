import json

from app.csv_parser import parse_csv
from app.neo4j_store import Neo4jStore, _batched


def test_ingest_payload_serializes_raw_csv_for_neo4j_properties():
    row = parse_csv("farmacos_aprobados.csv")[0]
    store = Neo4jStore.__new__(Neo4jStore)

    payload = store._row_payload(
        row=row,
        source_file="farmacos_aprobados.csv",
        search_text="text",
        embedding=[0.1, 0.2],
    )

    raw = json.loads(payload["evidence"]["raw_json"])
    assert raw["prefName"] == ".ALPHA.1-PROTEINASE INHIBITOR HUMAN"
    assert "raw" not in payload["evidence"]


def test_batched_preserves_rows_and_batch_size():
    rows = parse_csv("farmacos_aprobados.csv")[:5]

    batches = list(_batched(rows, 2))

    assert [len(batch) for batch in batches] == [2, 2, 1]
    assert [row.pref_name for batch in batches for row in batch] == [
        row.pref_name for row in rows
    ]
