from typing import TypedDict, List, Optional, Annotated
from operator import add


class AgentState(TypedDict):
    """Shared state passed between all LangGraph nodes."""
    # Input
    query: str
    user_id: int
    user_role: str
    allowed_connector_ids: List[int]
    guardrail_profile_ids: Optional[List[int]]
    agent_system_prompt: Optional[str]
    llm_endpoint_id: Optional[int]
    web_search_mode: str         # "off" | "web" | "deep_research"
    quality: str                 # "low" | "medium" | "high"
    chat_history: List[dict]
    enabled_tools: Optional[List[str]]
    email_intent: bool

    # Routing
    route: str          # "internal" | "web" | "salesforce" | "sf_internal" |
                        # "sf_web" | "both" | "all" | "blocked"

    # Internal RAG agent outputs
    internal_docs: List[dict]
    internal_answer: Optional[str]

    # Web agent outputs
    web_results: List[dict]
    web_answer: Optional[str]

    # Salesforce agent outputs
    sf_answer: Optional[str]
    sf_sources: List[dict]

    # Final merged output
    final_answer: str
    pending_action: Optional[dict]
    sources: Annotated[List[dict], add]           # all citations merged
    tokens_used: int
    reasoning_trace: Annotated[List[str], add]    # step-by-step execution log
    pii_detected: Optional[str]
    guardrail_triggered: Optional[str]
