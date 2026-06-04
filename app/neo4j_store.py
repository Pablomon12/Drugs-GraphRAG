from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from neo4j import GraphDatabase

from app.csv_parser import NormalizedDrugRow, build_search_text, normalize_key


class Neo4jStore:
    def __init__(self, uri: str, user: str, password: str, database: str = "neo4j"):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self.database = database

    def close(self) -> None:
        self.driver.close()

    def verify(self) -> None:
        with self.driver.session(database=self.database) as session:
            session.run("RETURN 1").consume()

    def count_search_documents(self) -> int:
        with self.driver.session(database=self.database) as session:
            record = session.run("MATCH (n:SearchDocument) RETURN count(n) AS count").single()
        return int(record["count"]) if record else 0

    def setup_schema(self) -> None:
        statements = [
            "CREATE CONSTRAINT drug_key IF NOT EXISTS FOR (n:Drug) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT trade_name_key IF NOT EXISTS FOR (n:TradeName) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT drug_type_key IF NOT EXISTS FOR (n:DrugType) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT indication_key IF NOT EXISTS FOR (n:Indication) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT target_key IF NOT EXISTS FOR (n:Target) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT target_class_key IF NOT EXISTS FOR (n:TargetClass) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT mechanism_key IF NOT EXISTS FOR (n:Mechanism) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT evidence_row_key IF NOT EXISTS FOR (n:EvidenceRow) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT search_document_key IF NOT EXISTS FOR (n:SearchDocument) REQUIRE n.key IS UNIQUE",
        ]
        with self.driver.session(database=self.database) as session:
            for statement in statements:
                session.run(statement).consume()

    def setup_vector_index(self, dimensions: int) -> None:
        query = """
        CREATE VECTOR INDEX search_document_embedding IF NOT EXISTS
        FOR (n:SearchDocument) ON (n.embedding)
        OPTIONS {indexConfig: {
          `vector.dimensions`: $dimensions,
          `vector.similarity_function`: 'cosine'
        }}
        """
        with self.driver.session(database=self.database) as session:
            session.run(query, dimensions=dimensions).consume()

    def ingest_rows(
        self,
        rows: Iterable[NormalizedDrugRow],
        embedder,
        source_file: str = "farmacos_aprobados.csv",
        batch_size: int = 64,
    ) -> dict[str, int]:
        self.setup_schema()
        count = 0
        embedding_dimensions: int | None = None
        rows_list = list(rows)
        with self.driver.session(database=self.database) as session:
            for batch in _batched(rows_list, batch_size):
                search_texts = [build_search_text(row) for row in batch]
                embeddings = embedder(search_texts)
                if len(embeddings) != len(batch):
                    raise ValueError("Embedding batch size does not match CSV row batch size")

                if embedding_dimensions is None:
                    embedding_dimensions = len(embeddings[0]) if embeddings else 0
                    self.setup_vector_index(embedding_dimensions)

                for row, search_text, embedding in zip(batch, search_texts, embeddings, strict=True):
                    payload = self._row_payload(row, source_file, search_text, embedding)
                    session.execute_write(self._merge_row, payload)
                    count += 1
        return {"rows_ingested": count, "embedding_dimensions": embedding_dimensions or 0}

    def vector_search(self, embedding: list[float], top_k: int) -> list[dict[str, Any]]:
        query = """
        CALL db.index.vector.queryNodes('search_document_embedding', $top_k, $embedding)
        YIELD node, score
        MATCH (drug:Drug)-[:HAS_SEARCH_DOCUMENT]->(node)
        OPTIONAL MATCH (drug)-[:HAS_TRADE_NAME]->(trade:TradeName)
        OPTIONAL MATCH (drug)-[:HAS_TYPE]->(drug_type:DrugType)
        OPTIONAL MATCH (drug)-[:APPROVED_FOR]->(indication:Indication)
        OPTIONAL MATCH (drug)-[:TARGETS]->(target:Target)
        OPTIONAL MATCH (target)-[:HAS_TARGET_CLASS]->(target_class:TargetClass)
        OPTIONAL MATCH (drug)-[:HAS_MECHANISM]->(mechanism:Mechanism)
        OPTIONAL MATCH (drug)-[:SUPPORTED_BY]->(evidence:EvidenceRow)
        RETURN
          score,
          drug.name AS drug,
          collect(DISTINCT trade.name) AS trade_names,
          collect(DISTINCT drug_type.name) AS drug_types,
          collect(DISTINCT indication.name) AS indications,
          collect(DISTINCT target { .name, .symbol }) AS targets,
          collect(DISTINCT target_class.name) AS target_classes,
          collect(DISTINCT mechanism.name) AS mechanisms,
          collect(DISTINCT evidence { .source_file, .source_row, .raw_json }) AS evidence_rows
        ORDER BY score DESC
        """
        with self.driver.session(database=self.database) as session:
            return [record.data() for record in session.run(query, embedding=embedding, top_k=top_k)]

    def schema_summary(self) -> dict[str, list[str]]:
        return {
            "nodes": [
                "Drug",
                "TradeName",
                "DrugType",
                "Indication",
                "Target",
                "TargetClass",
                "Mechanism",
                "EvidenceRow",
                "SearchDocument",
            ],
            "relationships": [
                "HAS_TRADE_NAME",
                "HAS_TYPE",
                "APPROVED_FOR",
                "TARGETS",
                "HAS_TARGET_CLASS",
                "HAS_MECHANISM",
                "SUPPORTED_BY",
                "HAS_SEARCH_DOCUMENT",
            ],
            "example_questions": [
                "Que farmacos estan aprobados para osteoporosis?",
                "Que dianas tiene ABATACEPT?",
                "Cual es el mecanismo de accion de ABIRATERONE?",
            ],
        }

    def _row_payload(
        self,
        row: NormalizedDrugRow,
        source_file: str,
        search_text: str,
        embedding: list[float],
    ) -> dict[str, Any]:
        target_payloads = self._target_payloads(row)
        return {
            "drug": {"name": row.pref_name, "key": row.pref_name_key},
            "trade_names": [{"name": value, "key": normalize_key(value)} for value in row.trade_names],
            "drug_type": {"name": row.drug_type, "key": normalize_key(row.drug_type)},
            "indications": [{"name": value, "key": normalize_key(value)} for value in row.indications],
            "targets": target_payloads,
            "target_classes": [
                {"name": value, "key": normalize_key(value)} for value in row.target_classes
            ],
            "mechanisms": [{"name": value, "key": normalize_key(value)} for value in row.mechanisms],
            "evidence": {
                "key": f"{source_file}:{row.source_row}",
                "source_file": source_file,
                "source_row": row.source_row,
                "raw_json": json.dumps(row.raw, ensure_ascii=True, sort_keys=True),
            },
            "search_document": {
                "key": row.pref_name_key,
                "text": search_text,
                "embedding": embedding,
            },
        }

    def _target_payloads(self, row: NormalizedDrugRow) -> list[dict[str, str]]:
        symbols = row.approved_symbols
        names = row.target_names
        if symbols:
            targets = []
            for index, symbol in enumerate(symbols):
                name = names[index] if index < len(names) else symbol
                targets.append({"name": name, "symbol": symbol, "key": normalize_key(symbol)})
            return targets
        return [{"name": name, "symbol": "", "key": normalize_key(name)} for name in names]

    @staticmethod
    def _merge_row(tx, payload: dict[str, Any]) -> None:
        query = """
        MERGE (drug:Drug {key: $drug.key})
        SET drug.name = $drug.name

        MERGE (evidence:EvidenceRow {key: $evidence.key})
        SET evidence.source_file = $evidence.source_file,
            evidence.source_row = $evidence.source_row,
            evidence.raw_json = $evidence.raw_json
        MERGE (drug)-[:SUPPORTED_BY]->(evidence)

        MERGE (doc:SearchDocument {key: $search_document.key})
        SET doc.text = $search_document.text,
            doc.embedding = $search_document.embedding
        MERGE (drug)-[:HAS_SEARCH_DOCUMENT]->(doc)

        WITH drug, $trade_names AS trade_names, $drug_type AS drug_type,
             $indications AS indications, $targets AS targets,
             $target_classes AS target_classes, $mechanisms AS mechanisms
        FOREACH (item IN trade_names |
          MERGE (trade:TradeName {key: item.key})
          SET trade.name = item.name
          MERGE (drug)-[:HAS_TRADE_NAME]->(trade)
        )
        FOREACH (_ IN CASE WHEN drug_type.key = '' THEN [] ELSE [1] END |
          MERGE (type:DrugType {key: drug_type.key})
          SET type.name = drug_type.name
          MERGE (drug)-[:HAS_TYPE]->(type)
        )
        FOREACH (item IN indications |
          MERGE (indication:Indication {key: item.key})
          SET indication.name = item.name
          MERGE (drug)-[:APPROVED_FOR]->(indication)
        )
        FOREACH (item IN targets |
          MERGE (target:Target {key: item.key})
          SET target.name = item.name,
              target.symbol = item.symbol
          MERGE (drug)-[:TARGETS]->(target)
        )
        FOREACH (item IN target_classes |
          MERGE (target_class:TargetClass {key: item.key})
          SET target_class.name = item.name
          FOREACH (target_item IN targets |
            MERGE (target:Target {key: target_item.key})
            MERGE (target)-[:HAS_TARGET_CLASS]->(target_class)
          )
        )
        FOREACH (item IN mechanisms |
          MERGE (mechanism:Mechanism {key: item.key})
          SET mechanism.name = item.name
          MERGE (drug)-[:HAS_MECHANISM]->(mechanism)
        )
        """
        tx.run(query, **payload).consume()


def _batched(values: list[NormalizedDrugRow], batch_size: int) -> Iterable[list[NormalizedDrugRow]]:
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")
    for index in range(0, len(values), batch_size):
        yield values[index : index + batch_size]
