from __future__ import annotations

import argparse
from pathlib import Path

from app.config import get_settings
from app.csv_parser import parse_csv
from app.neo4j_store import Neo4jStore
from app.openai_client import OpenAIClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Carga farmacos_aprobados.csv en Neo4j.")
    parser.add_argument("--csv-path", default=None, help="Ruta opcional al CSV.")
    parser.add_argument(
        "--skip-if-loaded",
        action="store_true",
        help="No ingiere ni recalcula embeddings si Neo4j ya contiene documentos.",
    )
    args = parser.parse_args()

    settings = get_settings()
    csv_path = Path(args.csv_path or settings.csv_path)
    store = Neo4jStore(
        uri=settings.neo4j_uri,
        user=settings.neo4j_user,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )
    try:
        if args.skip_if_loaded:
            loaded_documents = store.count_search_documents()
            if loaded_documents > 0:
                print({"status": "skipped", "search_documents": loaded_documents})
                return

        rows = parse_csv(csv_path)
        openai_client = OpenAIClient(
            api_key=settings.openai_api_key,
            chat_model=settings.openai_chat_model,
            embedding_model=settings.openai_embedding_model,
        )
        result = store.ingest_rows(
            rows,
            embedder=openai_client.embed_many,
            source_file=csv_path.name,
        )
        print(result)
    finally:
        store.close()


if __name__ == "__main__":
    main()
