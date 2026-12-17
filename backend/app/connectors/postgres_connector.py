"""
PostgreSQL connector — fetches structured data on demand (no vectorization).
Supports natural language → SQL via LLM for dynamic queries.
"""
from sqlalchemy import create_engine, text
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.agents.llm_factory import get_llm


NL_TO_SQL_PROMPT = """You are a PostgreSQL expert. Convert the user question to a safe, read-only SQL query.
Database schema:
{schema}

Rules:
- Use SELECT only. No INSERT, UPDATE, DELETE, DROP, or DDL.
- Always add LIMIT 100 unless user asks for more.
- Return ONLY the SQL query, nothing else.

Question: {question}
SQL:"""


class PostgresConnector:
    def __init__(self, connection_url: str):
        self.engine = create_engine(connection_url, pool_pre_ping=True)

    def get_schema(self) -> str:
        """Fetch table names and columns for prompt context."""
        with self.engine.connect() as conn:
            tables = conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public'"
            )).fetchall()

            schema_parts = []
            for (table,) in tables:
                cols = conn.execute(text(
                    f"SELECT column_name, data_type FROM information_schema.columns "
                    f"WHERE table_name = '{table}'"
                )).fetchall()
                col_str = ", ".join([f"{c} ({t})" for c, t in cols])
                schema_parts.append(f"{table}: {col_str}")
            return "\n".join(schema_parts)

    async def natural_language_query(self, question: str) -> dict:
        """NL → SQL → execute → return results + generated SQL."""
        schema = self.get_schema()
        llm = get_llm(temperature=0)
        prompt = ChatPromptTemplate.from_messages([("human", NL_TO_SQL_PROMPT)])
        chain = prompt | llm | StrOutputParser()
        sql = await chain.ainvoke({"schema": schema, "question": question})
        sql = sql.strip().rstrip(";")

        # Safety check: block non-SELECT
        if not sql.upper().lstrip().startswith("SELECT"):
            return {"error": "Only SELECT queries are allowed.", "sql": sql}

        with self.engine.connect() as conn:
            result = conn.execute(text(sql))
            rows = [dict(row._mapping) for row in result]

        return {
            "sql": sql,
            "rows": rows,
            "row_count": len(rows),
            "source_type": "postgres",
        }

    def raw_query(self, sql: str) -> list[dict]:
        """Execute a pre-defined safe query."""
        with self.engine.connect() as conn:
            result = conn.execute(text(sql))
            return [dict(row._mapping) for row in result]
