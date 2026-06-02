from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


EXPECTED_COLUMNS = [
    "prefName",
    "tradeNames",
    "drugType",
    "label",
    "targetName",
    "approvedSymbol",
    "targetClass",
    "mechanismOfAction",
]


@dataclass(frozen=True)
class NormalizedDrugRow:
    source_row: int
    pref_name: str
    pref_name_key: str
    trade_names: list[str]
    drug_type: str
    indications: list[str]
    target_names: list[str]
    approved_symbols: list[str]
    target_classes: list[str]
    mechanisms: list[str]
    raw: dict[str, str]


def normalize_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.strip())
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_value).casefold()


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def parse_trade_names(value: str) -> list[str]:
    value = value.strip()
    quoted = re.findall(r"'([^']+)'", value)
    if quoted:
        return _unique_clean(quoted)
    return split_multivalue(value.strip("[]"))


def split_multivalue(value: str) -> list[str]:
    if not value:
        return []
    return _unique_clean(part for part in value.split(","))


def _unique_clean(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = clean_text(value)
        if not cleaned:
            continue
        key = normalize_key(cleaned)
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def parse_csv(path: str | Path) -> list[NormalizedDrugRow]:
    csv_path = Path(path)
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != EXPECTED_COLUMNS:
            raise ValueError(
                f"Unexpected CSV columns. Expected {EXPECTED_COLUMNS}, got {reader.fieldnames}"
            )

        rows: list[NormalizedDrugRow] = []
        for source_row, raw in enumerate(reader, start=2):
            pref_name = clean_text(raw["prefName"])
            rows.append(
                NormalizedDrugRow(
                    source_row=source_row,
                    pref_name=pref_name,
                    pref_name_key=normalize_key(pref_name),
                    trade_names=parse_trade_names(raw["tradeNames"]),
                    drug_type=clean_text(raw["drugType"]),
                    indications=split_multivalue(raw["label"]),
                    target_names=split_multivalue(raw["targetName"]),
                    approved_symbols=split_multivalue(raw["approvedSymbol"]),
                    target_classes=split_multivalue(raw["targetClass"]),
                    mechanisms=split_multivalue(raw["mechanismOfAction"]),
                    raw={column: raw[column] for column in EXPECTED_COLUMNS},
                )
            )
    return rows


def build_search_text(row: NormalizedDrugRow) -> str:
    parts = [
        f"Farmaco: {row.pref_name}",
        f"Marcas: {', '.join(row.trade_names)}",
        f"Tipo: {row.drug_type}",
        f"Indicaciones: {', '.join(row.indications)}",
        f"Dianas: {', '.join(row.target_names)}",
        f"Simbolos aprobados: {', '.join(row.approved_symbols)}",
        f"Clases de diana: {', '.join(row.target_classes)}",
        f"Mecanismos: {', '.join(row.mechanisms)}",
    ]
    return "\n".join(part for part in parts if not part.endswith(": "))
