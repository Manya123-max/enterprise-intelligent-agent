"""
Salesforce Connector — two modes:
  1. Ingest: bulk-fetch standard objects → chunk → embed → store in pgvector
  2. Real-time NL→SOQL: answer structured questions on demand without storing
"""
from typing import Optional
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.agents.llm_factory import get_llm, get_embeddings
from app.core.database import SessionLocal
from app.models.document import DocumentChunk
import logging

logger = logging.getLogger(__name__)

# Objects to ingest for RAG (unstructured notes, descriptions, emails)
INGEST_OBJECTS = {
    "Account": ["Name", "Description", "Industry", "BillingCity", "AnnualRevenue"],
    "Opportunity": ["Name", "Description", "StageName", "Amount", "CloseDate", "AccountId"],
    "Case": ["Subject", "Description", "Status", "Priority", "AccountId"],
    "Contact": ["FirstName", "LastName", "Title", "Department", "AccountId"],
    "Task": ["Subject", "Description", "Status", "ActivityDate", "WhoId", "WhatId"],
}

# Objects queried in real-time (structured, no vectorization needed)
REALTIME_OBJECTS = ["Opportunity", "Account", "Case", "Lead", "Campaign", "Report"]

NL_TO_SOQL_PROMPT = """You are a Salesforce SOQL expert.
Convert the user question to a valid, read-only SOQL query.

Available Salesforce objects: {objects}

Rules:
- Use SELECT only. No DML (INSERT, UPDATE, DELETE, UPSERT, MERGE).
- Always include LIMIT 50 unless the user asks for more (max 200).
- Use WHERE, ORDER BY, GROUP BY where appropriate.
- Return ONLY the SOQL query, nothing else.
- Use correct Salesforce field API names (e.g. StageName not Stage).

Question: {question}
SOQL:"""


def get_sf_client(config: dict):
    """Create authenticated Salesforce client from connector config."""
    from simple_salesforce import Salesforce
    auth_method = config.get("auth_method", "password")

    if auth_method == "password":
        return Salesforce(
            username=config["username"],
            password=config["password"],
            security_token=config.get("security_token", ""),
            domain=config.get("domain", "login"),  # "test" for sandbox
        )
    elif auth_method == "connected_app":
        return Salesforce(
            consumer_key=config["consumer_key"],
            consumer_secret=config["consumer_secret"],
            username=config["username"],
            password=config["password"],
            domain=config.get("domain", "login"),
        )
    else:
        raise ValueError(f"Unsupported Salesforce auth method: {auth_method}")


def record_to_text(obj_name: str, record: dict, fields: list[str]) -> str:
    """Convert a Salesforce record dict to readable text for embedding."""
    parts = [f"Salesforce {obj_name}:"]
    for field in fields:
        val = record.get(field)
        if val and str(val).strip():
            parts.append(f"  {field}: {val}")
    return "\n".join(parts)


async def ingest_salesforce(
    connector_id: int,
    config: dict,
    objects: Optional[list[str]] = None,
    max_records_per_object: int = 500,
) -> dict:
    """
    Bulk-fetch Salesforce records → text → chunk → embed → store in pgvector.
    Use for: Account descriptions, Case notes, Opportunity details, Task logs.
    """
    sf = get_sf_client(config)
    objects_to_ingest = {
        k: v for k, v in INGEST_OBJECTS.items()
        if objects is None or k in objects
    }

    embeddings = get_embeddings()
    splitter = RecursiveCharacterTextSplitter(chunk_size=512, chunk_overlap=64)
    db = SessionLocal()

    total_ingested = 0
    summary = {}

    try:
        for obj_name, fields in objects_to_ingest.items():
            fields_str = ", ".join(fields)
            soql = f"SELECT Id, {fields_str} FROM {obj_name} WHERE IsDeleted = false LIMIT {max_records_per_object}"

            try:
                result = sf.query_all(soql)
                records = result.get("records", [])
                logger.info(f"[SF Ingest] {obj_name}: {len(records)} records fetched.")
            except Exception as e:
                logger.warning(f"[SF Ingest] Skipping {obj_name}: {e}")
                continue

            obj_count = 0
            for record in records:
                text = record_to_text(obj_name, record, fields)
                if len(text.strip()) < 20:
                    continue

                chunks = splitter.split_text(text)
                for i, chunk in enumerate(chunks):
                    vector = embeddings.embed_query(chunk)
                    db_chunk = DocumentChunk(
                        connector_id=connector_id,
                        source_name=f"SF:{obj_name}/{record.get('Id', 'unknown')}",
                        source_type="salesforce",
                        source_url=f"https://{config.get('domain','login')}.salesforce.com/{record.get('Id','')}",
                        page_number=None,
                        chunk_index=i,
                        content=chunk,
                        embedding=vector,
                        chunk_metadata={
                            "sf_object": obj_name,
                            "sf_id": record.get("Id"),
                            "fields": fields,
                        },
                    )
                    db.add(db_chunk)
                    obj_count += 1
                    total_ingested += 1

            db.commit()
            summary[obj_name] = obj_count
            logger.info(f"[SF Ingest] {obj_name}: {obj_count} chunks stored.")

    finally:
        db.close()

    return {
        "status": "success",
        "total_chunks": total_ingested,
        "by_object": summary,
    }


async def nl_to_soql_query(question: str, config: dict) -> dict:
    """
    Real-time NL → SOQL → execute → return results.
    Use for: pipeline queries, deal counts, revenue figures, case stats.
    """
    sf = get_sf_client(config)

    llm = get_llm(temperature=0)
    prompt = ChatPromptTemplate.from_messages([("human", NL_TO_SOQL_PROMPT)])
    chain = prompt | llm | StrOutputParser()

    soql = await chain.ainvoke({
        "objects": ", ".join(REALTIME_OBJECTS),
        "question": question,
    })
    soql = soql.strip().rstrip(";")

    # Safety: block non-SELECT
    if not soql.upper().lstrip().startswith("SELECT"):
        return {"error": "Only SELECT queries are allowed.", "soql": soql}

    try:
        result = sf.query_all(soql)
        records = result.get("records", [])
        # Strip Salesforce metadata fields
        clean_records = [
            {k: v for k, v in r.items() if k not in ("attributes",)}
            for r in records
        ]
        return {
            "soql": soql,
            "records": clean_records,
            "total_size": result.get("totalSize", len(records)),
            "source_type": "salesforce",
        }
    except Exception as e:
        return {"error": str(e), "soql": soql}


class SalesforceConnector:
    """Stateful connector instance for use in agents."""

    def __init__(self, config: dict):
        self.config = config
        self._sf = None

    @property
    def sf(self):
        if not self._sf:
            self._sf = get_sf_client(self.config)
        return self._sf

    async def query(self, question: str) -> dict:
        return await nl_to_soql_query(question, self.config)

    def get_pipeline_summary(self) -> dict:
        """Pre-built: total open pipeline by stage."""
        soql = """
            SELECT StageName, COUNT(Id) cnt, SUM(Amount) total
            FROM Opportunity
            WHERE IsClosed = false
            GROUP BY StageName
            ORDER BY SUM(Amount) DESC
            LIMIT 20
        """
        result = self.sf.query(soql)
        return {
            "pipeline_by_stage": result.get("records", []),
            "source": "salesforce",
        }

    def get_account_health(self, account_name: str) -> dict:
        """Pre-built: full account snapshot — opps, cases, contacts."""
        acc = self.sf.query(
            f"SELECT Id, Name, Industry, AnnualRevenue FROM Account WHERE Name LIKE '%{account_name}%' LIMIT 1"
        )
        if not acc["records"]:
            return {"error": f"Account '{account_name}' not found"}

        acc_id = acc["records"][0]["Id"]
        acc_data = acc["records"][0]

        opps = self.sf.query(
            f"SELECT Name, StageName, Amount, CloseDate FROM Opportunity WHERE AccountId = '{acc_id}' ORDER BY CloseDate DESC LIMIT 10"
        )
        cases = self.sf.query(
            f"SELECT Subject, Status, Priority FROM Case WHERE AccountId = '{acc_id}' ORDER BY CreatedDate DESC LIMIT 5"
        )

        return {
            "account": acc_data,
            "opportunities": opps.get("records", []),
            "open_cases": cases.get("records", []),
            "source": "salesforce",
        }
