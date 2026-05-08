import os
import time
from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import WebBaseLoader
from langchain_neo4j import Neo4jVector
from neo4j import GraphDatabase
from src.models.model import embed_model

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
INDEX_NAME = "rag_index"

_BATCH_SIZE = 20
_BATCH_DELAY_SECS = 2
_MAX_CONNECT_RETRIES = 10
_CONNECT_RETRY_DELAY = 15


def _wait_for_neo4j():
    """Block until Neo4j is reachable, retrying to handle AuraDB resume warmup."""
    for attempt in range(1, _MAX_CONNECT_RETRIES + 1):
        try:
            driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USERNAME, NEO4J_PASSWORD))
            driver.verify_connectivity()
            driver.close()
            print("Neo4j is ready.")
            return
        except Exception as e:
            if attempt == _MAX_CONNECT_RETRIES:
                raise RuntimeError(
                    f"Neo4j not reachable after {_MAX_CONNECT_RETRIES} attempts: {e}\n"
                    "Check NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD.\n"
                    "AuraDB Free instances pause after inactivity — resume at https://console.neo4j.io"
                ) from e
            print(f"Neo4j not ready yet (attempt {attempt}/{_MAX_CONNECT_RETRIES}): {e}")
            print(f"Retrying in {_CONNECT_RETRY_DELAY}s...")
            time.sleep(_CONNECT_RETRY_DELAY)


def _discover_database():
    """Auto-detect the user database name (AuraDB may not use the default 'neo4j' name)."""
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USERNAME, NEO4J_PASSWORD))
    try:
        with driver.session(database="system") as session:
            result = session.run(
                "SHOW DATABASES YIELD name WHERE name <> 'system' RETURN name LIMIT 1"
            )
            record = result.single()
            if record:
                name = record["name"]
                print(f"Discovered Neo4j database: '{name}'")
                return name
    except Exception as e:
        print(f"Could not auto-discover database name ({e}), defaulting to 'neo4j'")
    finally:
        driver.close()
    return "neo4j"


def _drop_index(database):
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USERNAME, NEO4J_PASSWORD))
    with driver.session(database=database) as session:
        session.run(f"DROP INDEX {INDEX_NAME} IF EXISTS")
    driver.close()
    print(f"Dropped existing '{INDEX_NAME}' index.")


def create_vectorstore():
    print("--- Connecting to Neo4j Vector Store ---")

    _wait_for_neo4j()
    database = _discover_database()

    neo4j_kwargs = dict(
        url=NEO4J_URI,
        username=NEO4J_USERNAME,
        password=NEO4J_PASSWORD,
        index_name=INDEX_NAME,
        database=database,
    )

    try:
        vectorstore = Neo4jVector.from_existing_index(
            embedding=embed_model, **neo4j_kwargs
        )
        print("Loaded existing Neo4j vector index.")
        return vectorstore.as_retriever()
    except Exception as e:
        print(f"Index not found ({e}). Dropping stale data and ingesting fresh...")
        try:
            _drop_index(database)
        except Exception:
            pass

    urls = [
        "https://lilianweng.github.io/posts/2023-06-23-agent/",
        "https://lilianweng.github.io/posts/2023-03-15-prompt-engineering/",
        "https://lilianweng.github.io/posts/2023-10-25-adv-attack-llm/",
    ]
    docs = [WebBaseLoader(url).load() for url in urls]
    docs_list = [item for sublist in docs for item in sublist]

    text_splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        chunk_size=250, chunk_overlap=0
    )
    doc_splits = text_splitter.split_documents(docs_list)
    total = len(doc_splits)
    print(f"Ingesting {total} chunks into Neo4j (database: '{database}')...")

    vectorstore = Neo4jVector.from_documents(
        documents=doc_splits[:_BATCH_SIZE],
        embedding=embed_model,
        **neo4j_kwargs,
    )

    for i in range(_BATCH_SIZE, total, _BATCH_SIZE):
        print(f"  {i}/{total} chunks ingested...")
        time.sleep(_BATCH_DELAY_SECS)
        vectorstore.add_documents(doc_splits[i : i + _BATCH_SIZE])

    print("Neo4j vector index created!")
    return vectorstore.as_retriever()


retriever = create_vectorstore()
