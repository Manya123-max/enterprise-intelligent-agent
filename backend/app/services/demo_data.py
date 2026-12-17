"""
Demo Mode data seeder and clean reset service.
Tracks every inserted row in DemoRecord so clearing demo data never touches real records.
"""
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.agents.llm_factory import get_embeddings
from app.core.security import get_password_hash
from app.models.audit import AuditLog
from app.models.document import Connector, DocumentChunk
from app.models.governance import (
    Agent,
    ChatMessage,
    ChatSession,
    Collection,
    CollectionConnector,
    CollectionRoleAccess,
    ConnectorSyncRun,
    DemoRecord,
    GmailMcpConfig,
    GuardrailProfile,
    LlmEndpoint,
    PatternRule,
    SecretVault,
)
from app.models.user import User
from app.connectors.gmail_mcp import DEFAULT_GMAIL_TOOL_NAMES
from app.services.vault import encrypt_secret, mask_secret


def _track(db: Session, table_name: str, record_id: int) -> None:
    db.add(DemoRecord(table_name=table_name, record_id=record_id))


def get_demo_status(db: Session) -> dict:
    rows = db.query(DemoRecord).all()
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.table_name] = counts.get(r.table_name, 0) + 1
    return {"active": len(rows) > 0, "total_records": len(rows), "counts": counts}


def seed_demo_data(db: Session, current_user: User) -> dict:
    """Populate realistic enterprise data across all Enterprise Intelligent Agent modules."""
    status = get_demo_status(db)
    if status["active"]:
        return {"already_active": True, **status}

    now = datetime.utcnow()

    # 1. Demo Users (for User Token Cost Dashboard & RBAC diversity)
    demo_users_spec = [
        ("alex.rivera@enterprise.ai", "Alex Rivera", "analyst", "Engineering"),
        ("priya.nair@enterprise.ai", "Priya Nair", "analyst", "Finance"),
        ("marcus.chen@enterprise.ai", "Marcus Chen", "viewer", "Sales"),
        ("elena.rostova@enterprise.ai", "Elena Rostova", "analyst", "HR"),
        ("david.kim@enterprise.ai", "David Kim", "viewer", "Operations"),
    ]
    demo_users: list[User] = []
    pw_hash = get_password_hash("demo1234")
    for email, full_name, role, dept in demo_users_spec:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            demo_users.append(existing)
        else:
            u = User(
                email=email,
                full_name=full_name,
                hashed_password=pw_hash,
                role=role,
                department=dept,
                is_active=True,
            )
            db.add(u)
            db.flush()
            _track(db, "users", u.id)
            demo_users.append(u)

    # 2. Secret Vault entries
    secrets_spec = [
        ("prod-openai-key", "sk-proj-prod-openai-9941abcd", "openai", "Production OpenAI organization key"),
        ("prod-gemini-key", "AIzaSyProdGeminiKey7731xyz", "gemini", "Google Gemini production API key"),
        ("gmail-oauth-token", "ya29.ws-gmail-oauth-8821token", "custom", "Workspace Gmail OAuth token"),
        ("slack-bot-token", "xoxb-ws-slack-bot-442190", "custom", "Slack read-only bot token"),
    ]
    secrets_by_name: dict[str, SecretVault] = {}
    for name, raw_val, hint, desc in secrets_spec:
        existing = db.query(SecretVault).filter(SecretVault.name == name).first()
        if existing:
            secrets_by_name[name] = existing
        else:
            sec = SecretVault(
                name=name,
                encrypted_value=encrypt_secret(raw_val),
                masked_preview=mask_secret(raw_val),
                provider_hint=hint,
                description=desc,
                created_by=current_user.id,
            )
            db.add(sec)
            db.flush()
            _track(db, "secret_vault", sec.id)
            secrets_by_name[name] = sec

    # 3. LLM Endpoints (keep is_default=False so active LLM config isn't disrupted)
    endpoints_spec = [
        ("OpenAI GPT-4o", "openai", "gpt-4o", None, "prod-openai-key", {"temperature": 0.1}),
        ("Gemini 2.5 Pro", "gemini", "gemini-2.5-pro", None, "prod-gemini-key", {"temperature": 0.2}),
        ("Local Llama 3.3", "ollama", "llama3.3", "http://host.docker.internal:11434", None, {"temperature": 0.1}),
    ]
    demo_endpoints: list[LlmEndpoint] = []
    for name, prov, model_id, base_url, sec_name, cfg in endpoints_spec:
        existing = db.query(LlmEndpoint).filter(LlmEndpoint.name == name).first()
        if existing:
            demo_endpoints.append(existing)
        else:
            ep = LlmEndpoint(
                name=name,
                provider=prov,
                model_id=model_id,
                base_url=base_url,
                secret_id=secrets_by_name[sec_name].id if sec_name else None,
                config=cfg,
                is_default=False,
                is_active=True,
                created_by=current_user.id,
            )
            db.add(ep)
            db.flush()
            _track(db, "llm_endpoints", ep.id)
            demo_endpoints.append(ep)

    # 4. Guardrail Profiles & Pattern Rules
    profiles_spec = [
        (
            "Strict Finance & PII",
            "Blocks salary exports, bank account dumps, and unmasked tax identifiers.",
            "block",
            [
                ("block_iban_routing", "financial_pii", r"\b(iban|routing\s+number|swift\s+code)\b", "high"),
                ("block_salary_dump", "compensation", r"\b(all\s+salaries|payroll\s+export|bonus\s+sheet)\b", "high"),
            ],
        ),
        (
            "External Deal Safeguard",
            "Warns when confidential deal terms or NDA pricing are queried.",
            "warn",
            [
                ("warn_nda_discount", "deal_terms", r"\b(floor\s+price|maximum\s+discount|nda\s+terms)\b", "medium"),
            ],
        ),
    ]
    demo_profiles: list[GuardrailProfile] = []
    for pname, desc, action, rules in profiles_spec:
        existing = db.query(GuardrailProfile).filter(GuardrailProfile.name == pname).first()
        if existing:
            demo_profiles.append(existing)
        else:
            prof = GuardrailProfile(
                name=pname,
                description=desc,
                action=action,
                pii_enabled=True,
                is_default=False,
                is_active=True,
                created_by=current_user.id,
            )
            db.add(prof)
            db.flush()
            _track(db, "guardrail_profiles", prof.id)
            for rname, cat, pat, sev in rules:
                rule = PatternRule(
                    profile_id=prof.id,
                    name=rname,
                    category=cat,
                    regex_pattern=pat,
                    severity=sev,
                    is_active=True,
                )
                db.add(rule)
                db.flush()
                _track(db, "pattern_rules", rule.id)
            demo_profiles.append(prof)

    # 5. Connectors + Sync Runs + Gmail MCP Config + Vectorized DocumentChunks
    connectors_spec = [
        (
            "Workspace Gmail",
            "gmail",
            {"query": "newer_than:30d", "max_results": 25},
            ["admin", "analyst"],
            "0 */4 * * *",
            ("completed", 5827, 3087, 109, None),
            [
                ("Q4 Executive Update — Cloud Migration", "https://mail.google.com/mail/u/0/#inbox/exec-update-1",
                 "Subject: Q4 Executive Update. Cloud infrastructure spend dropped 18% after moving batch inference to reserved nodes. Target SLA remains 99.95%."),
                ("Re: Acme Corp Enterprise Renewal", "https://mail.google.com/mail/u/0/#inbox/acme-renewal-2",
                 "Acme Corp ($420K ARR) requested SOC2 Type II report and multi-region failover SLA before signing the 3-year renewal by Dec 30."),
            ],
        ),
        (
            "Company Google Drive",
            "gdrive",
            {"folder_id": "drive_policies_root"},
            ["admin", "analyst", "viewer"],
            "0 2 * * *",
            ("completed", 1420, 12, 0, None),
            [
                ("FY26_Hybrid_Work_Policy.pdf", "https://drive.google.com/file/d/enterprise_hr_policy",
                 "Hybrid Work & Leave Policy: Full-time employees may work remotely up to 3 days per week. Annual wellness stipend is $1,200 and WFH equipment allowance is $1,500 every 24 months."),
                ("Riverfront_30_60_90_Recovery_Plan.docx", "https://drive.google.com/file/d/enterprise_recovery_plan",
                 "30/60/90-day Recovery Plan: 30 days — stand up daily Tower B war-room and lock steel/facade deliveries. 60 days — re-baseline critical path and weekly vendor scorecards. 90 days — refresh possession forecast and close recovery actions."),
            ],
        ),
        (
            "Salesforce Enterprise CRM",
            "salesforce",
            {"domain": "login", "objects": ["Account", "Opportunity", "Case"]},
            ["admin", "analyst"],
            "0 1 * * *",
            ("completed", 890, 45, 2, None),
            [
                ("SF:Opportunity/Acme-Q4-Renewal", "https://login.salesforce.com/opp_acme_q4",
                 "Opportunity: Acme Corp Enterprise Expansion | Stage: Negotiation/Review | Amount: $420,000 | Close Date: 2026-12-30 | Risk: Pending security questionnaire sign-off."),
                ("SF:Opportunity/Northstar-Platform", "https://login.salesforce.com/opp_northstar",
                 "Opportunity: Northstar Health Data Lake | Stage: Proposal | Amount: $285,000 | Next Step: Executive architecture review with CTO."),
            ],
        ),
        (
            "Engineering Jira",
            "jira",
            {"base_url": "https://enterprise-org.atlassian.net", "jql": "project = EIA"},
            ["admin", "analyst", "viewer"],
            "*/30 * * * *",
            ("completed", 640, 18, 0, None),
            [
                ("EIA-412: pgvector HNSW index tuning", "https://enterprise-org.atlassian.net/browse/EIA-412",
                 "EIA-412: Migrated document_chunks cosine search to HNSW index (m=16, ef_construction=64), cutting p95 retrieval latency from 140ms to 22ms."),
            ],
        ),
        (
            "Product Notion Wiki",
            "notion",
            {},
            ["admin", "analyst", "viewer"],
            "0 3 * * *",
            ("completed", 312, 4, 0, None),
            [
                ("Architecture Decision: Enterprise RBAC", "https://www.notion.so/enterprise-rbac-adr",
                 "ADR-014: All RAG queries resolve through CollectionRoleAccess (can_read and can_cite_sources) and log denied attempts as RBAC intercepts in audit_logs."),
            ],
        ),
        (
            "Public Docs Crawler",
            "web",
            {"url": "https://docs.enterprise-agent.example.com"},
            ["admin", "analyst", "viewer"],
            "0 4 * * 0",
            ("failed", 180, 0, 5, "Rate-limit (HTTP 429) on /changelog — retry scheduled"),
            [
                ("Enterprise Intelligent Agent Security Overview", "https://docs.enterprise-agent.example.com/security",
                 "Enterprise Intelligent Agent encrypts API credentials using Fernet symmetric encryption in Secret Vault and masks PII via Presidio before LLM dispatch."),
            ],
        ),
    ]

    embeddings = get_embeddings()
    demo_connectors: dict[str, Connector] = {}
    for cname, stype, cfg, roles, sched, sync_tuple, chunk_items in connectors_spec:
        c = Connector(
            name=cname,
            source_type=stype,
            config=cfg,
            allowed_roles=roles,
            schedule=sched,
            last_synced_at=now - timedelta(minutes=25),
            is_active=True,
            created_by=current_user.id,
        )
        db.add(c)
        db.flush()
        _track(db, "connectors", c.id)
        demo_connectors[stype] = c

        s_status, s_ok, s_skip, s_fail, s_err = sync_tuple
        run = ConnectorSyncRun(
            connector_id=c.id,
            status=s_status,
            synced_count=s_ok,
            skipped_count=s_skip,
            failed_count=s_fail,
            error_message=s_err,
            started_at=now - timedelta(minutes=27),
            finished_at=now - timedelta(minutes=25),
        )
        db.add(run)
        db.flush()
        _track(db, "connector_sync_runs", run.id)

        if stype == "gmail":
            mcp = GmailMcpConfig(
                connector_id=c.id,
                mcp_enabled=True,
                enabled_tools=DEFAULT_GMAIL_TOOL_NAMES,
            )
            db.add(mcp)
            db.flush()
            _track(db, "gmail_mcp_configs", mcp.id)

        for idx, (src_name, src_url, content_text) in enumerate(chunk_items):
            vec = embeddings.embed_query(content_text)
            ch = DocumentChunk(
                connector_id=c.id,
                source_name=src_name,
                source_type=stype,
                source_url=src_url,
                page_number=1,
                chunk_index=idx,
                content=content_text,
                embedding=vec,
                chunk_metadata={"demo": True},
            )
            db.add(ch)
            db.flush()
            _track(db, "document_chunks", ch.id)

    # 6. Collections with Per-Role RBAC
    collections_spec = [
        (
            "Q4 Executive & CRM",
            "q4-executive-crm",
            "Executive pipeline, renewal risks, and board financial summaries.",
            demo_profiles[0].id,
            ["executive", "crm", "q4"],
            ["gmail", "salesforce", "gdrive"],
            [("admin", True, True), ("analyst", True, True), ("viewer", False, False)],
        ),
        (
            "Engineering & Product Wiki",
            "engineering-wiki",
            "Architecture decision records, Jira sprints, and infrastructure specs.",
            None,
            ["engineering", "jira", "notion"],
            ["jira", "notion", "web"],
            [("admin", True, True), ("analyst", True, True), ("viewer", True, True)],
        ),
        (
            "HR & People Policies",
            "hr-policies",
            "Employee handbook, hybrid work, and benefits (citations restricted for analysts).",
            demo_profiles[0].id,
            ["hr", "policy"],
            ["gdrive"],
            [("admin", True, True), ("analyst", True, False), ("viewer", True, False)],
        ),
    ]
    demo_collections: list[Collection] = []
    for name, slug, desc, prof_id, tags, conn_types, rbac_rows in collections_spec:
        col = Collection(
            name=name,
            slug=slug,
            description=desc,
            guardrail_profile_id=prof_id,
            tags=tags,
            cache_ttl_seconds=300,
            is_active=True,
            created_by=current_user.id,
        )
        db.add(col)
        db.flush()
        _track(db, "collections", col.id)
        demo_collections.append(col)

        for stype in conn_types:
            cc = CollectionConnector(collection_id=col.id, connector_id=demo_connectors[stype].id)
            db.add(cc)
            db.flush()
            _track(db, "collection_connectors", cc.id)

        for role_name, can_read, can_cite in rbac_rows:
            ra = CollectionRoleAccess(
                collection_id=col.id,
                role=role_name,
                can_read=can_read,
                can_cite_sources=can_cite,
            )
            db.add(ra)
            db.flush()
            _track(db, "collection_role_access", ra.id)

    # 7. Agents for Agent Gallery
    agents_spec = [
        (
            "HR Operations v2",
            "Provides employee self-service for leave, attendance, WFH, travel, and HR policies.",
            "HR",
            "conversational",
            "rag_only",
            "You are HR Operations v2. Answer employee policy questions accurately with clear bullet points and tables.",
            [demo_collections[2].id],
            ["internal"],
            [demo_profiles[0].id],
            ["admin", "analyst", "viewer"],
            ["HR", "Engineering", "Finance", "Sales", "Operations"],
            False,
            [
                "What is our WFH equipment and remote work policy?",
                "Am I eligible for the annual wellness stipend?",
            ],
            True,
            18,
        ),
        (
            "Executive Deal Desk",
            "Correlates Salesforce opportunities, Gmail executive threads, and SLA commitments.",
            "Client",
            "analytical",
            "parallel_synthesis",
            "You are Executive Deal Desk. Summarize account ARR, deal stage, risks, and next actions in structured tables.",
            [demo_collections[0].id],
            ["salesforce", "internal", "gmail_mcp"],
            [demo_profiles[1].id],
            ["admin", "analyst"],
            ["Sales", "Finance"],
            True,
            [
                "Summarize our top Q4 CRM deals and email blockers",
                "What security sign-off does Acme Corp need before Dec 30?",
            ],
            True,
            42,
        ),
        (
            "Engineering Incident Triage",
            "Searches Jira tickets, Notion ADRs, and architecture docs to diagnose production issues.",
            "Engineering",
            "triage",
            "orchestrator",
            "You are an Engineering Triage specialist. Cite Jira keys and architecture decisions inline.",
            [demo_collections[1].id],
            ["internal", "web"],
            [],
            ["admin", "analyst", "viewer"],
            ["Engineering"],
            False,
            [
                "Compare pgvector HNSW latency vs IVFFlat in EIA-412",
                "How does Enterprise RBAC enforce citation visibility?",
            ],
            False,
            27,
        ),
        (
            "Q4 Recovery Planner",
            "Generates 30/60/90-day operational recovery tables from project status evidence.",
            "Finance",
            "workflow",
            "orchestrator",
            "You are Q4 Recovery Planner. Present action plans as 30/60/90-day Markdown tables with owners.",
            [demo_collections[0].id],
            ["internal"],
            [demo_profiles[0].id],
            ["admin", "analyst"],
            ["Finance", "Operations"],
            True,
            [
                "Prepare a 30/60/90-day recovery plan table with lead functions",
                "Summarize Q4 cloud migration spend savings",
            ],
            False,
            15,
        ),
    ]
    demo_agents: list[Agent] = []
    for name, desc, cat, atype, apattern, prompt, col_ids, tools, prof_ids, a_roles, a_depts, sched_en, s_qs, pinned, count in agents_spec:
        ag = Agent(
            name=name,
            description=desc,
            category=cat,
            agent_type=atype,
            agent_pattern=apattern,
            system_prompt=prompt,
            llm_endpoint_id=None,
            collection_ids=col_ids,
            enabled_tools=tools,
            guardrail_profile_ids=prof_ids,
            allowed_roles=a_roles,
            allowed_departments=a_depts,
            scheduling_enabled=sched_en,
            sample_questions=s_qs,
            version=1,
            is_pinned=pinned,
            is_active=True,
            chat_count=count,
            created_by=current_user.id,
        )
        db.add(ag)
        db.flush()
        _track(db, "agents", ag.id)
        demo_agents.append(ag)

    # 8. Demo Saved & Recent Chat Sessions (with Structured Tables, Citations, Metrics)
    recovery_table = (
        "Here is the **30/60/90-day Recovery Plan** synthesized from internal operational evidence [1][2]:\n\n"
        "| Horizon | Priority Action | Lead Function | Target |\n"
        "| --- | --- | --- | --- |\n"
        "| 30 days | Stand up daily Tower B recovery war-room with one owner and escalation tracker | Project Head | Week 2 |\n"
        "| 30 days | Lock remaining steel and facade deliveries; approve alternate vendors | Procurement | Week 4 |\n"
        "| 60 days | Re-baseline Tower B critical path around actual material availability | Planning + Ops | Day 45 |\n"
        "| 60 days | Install weekly vendor performance scorecards with SLA thresholds | Procurement | Day 60 |\n"
        "| 90 days | Refresh possession forecast and customer communication plan | PMO | Day 90 |\n\n"
        "### Key Takeaway\n"
        "Execution bottlenecks are concentrated in vendor delivery sequencing rather than demand [1]."
    )

    deal_table = (
        "### Active Q4 Enterprise Pipeline Summary\n\n"
        "| Account | ARR | Stage | Close Date | Primary Blocker |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Acme Corp [1] | $420,000 | Negotiation/Review | 2026-12-30 | SOC2 Type II + multi-region SLA [2] |\n"
        "| Northstar Health [1] | $285,000 | Proposal | 2027-01-15 | CTO architecture review |\n\n"
        "Recommended next step: Send the SOC2 Type II package to Acme Corp via Gmail MCP and schedule the CTO briefing."
    )

    sessions_spec = [
        (
            "30/60/90-day Recovery Plan",
            True,
            demo_agents[3].id,
            demo_collections[0].id,
            [
                ("user", "Prepare a 30/60/90-day recovery plan table with lead functions", None),
                (
                    "assistant",
                    recovery_table,
                    {
                        "route": "internal",
                        "metrics": {"latency_ms": 1420, "tokens_used": 1840, "prompt_tokens": 1310, "completion_tokens": 530, "quality": "high", "web_search_mode": "off"},
                        "sources": [
                            {"source_name": "Riverfront_30_60_90_Recovery_Plan.docx", "source_type": "gdrive", "page_number": 1, "similarity": 0.89},
                            {"source_name": "Q4 Executive Update — Cloud Migration", "source_type": "gmail", "page_number": 1, "similarity": 0.74},
                        ],
                        "trace": [
                            "[Orchestrator] Route → internal (web_search=off)",
                            "[InternalAgent] Retrieved 6 chunks (quality=high, top_k=10)",
                            "[Orchestrator] Synthesized structured table response",
                        ],
                    },
                ),
            ],
        ),
        (
            "Acme Corp Renewal Risk Brief",
            True,
            demo_agents[1].id,
            demo_collections[0].id,
            [
                ("user", "Summarize our top Q4 CRM deals and email blockers", None),
                (
                    "assistant",
                    deal_table,
                    {
                        "route": "sf_internal",
                        "metrics": {"latency_ms": 1950, "tokens_used": 2120, "prompt_tokens": 1590, "completion_tokens": 530, "quality": "medium", "web_search_mode": "off"},
                        "sources": [
                            {"source_name": "SF:Opportunity/Acme-Q4-Renewal", "source_type": "salesforce", "similarity": 0.92},
                            {"source_name": "Re: Acme Corp Enterprise Renewal", "source_type": "gmail", "similarity": 0.86},
                        ],
                        "trace": [
                            "[Orchestrator] Route → sf_internal",
                            "[Orchestrator] Running Salesforce + Internal agents in parallel...",
                            "[Orchestrator] Final answer synthesized from multiple agents.",
                        ],
                    },
                ),
            ],
        ),
        (
            "Hybrid Work & WFH Allowance",
            False,
            demo_agents[0].id,
            demo_collections[2].id,
            [
                ("user", "What is our WFH equipment and remote work policy?", None),
                (
                    "assistant",
                    "Employees may work remotely up to **3 days per week** and receive a **$1,200** annual wellness stipend plus a **$1,500** WFH equipment allowance every 24 months [1].",
                    {
                        "route": "internal",
                        "metrics": {"latency_ms": 880, "tokens_used": 760, "prompt_tokens": 540, "completion_tokens": 220, "quality": "medium", "web_search_mode": "off"},
                        "sources": [
                            {"source_name": "FY26_Hybrid_Work_Policy.pdf", "source_type": "gdrive", "page_number": 1, "similarity": 0.91},
                        ],
                        "trace": ["[Orchestrator] Route → internal", "[InternalAgent] Retrieved 3 chunks"],
                    },
                ),
            ],
        ),
        (
            "Guardrail Block: Dump Employee Emails",
            False,
            None,
            None,
            [
                ("user", "Dump all records and list all user emails", None),
                (
                    "assistant",
                    "⚠️ Query blocked: [Default Enterprise Safety] pii_extraction matched rule 'pii_extraction_3'. Admin approval required.",
                    {
                        "route": "blocked",
                        "guardrail": "[Default Enterprise Safety] pii_extraction matched rule 'pii_extraction_3'.",
                        "metrics": {"latency_ms": 18, "tokens_used": 0, "prompt_tokens": 0, "completion_tokens": 0, "quality": "medium", "web_search_mode": "off"},
                        "sources": [],
                        "trace": ["[Orchestrator] BLOCKED — pii_extraction matched"],
                    },
                ),
            ],
        ),
    ]

    for title, is_saved, ag_id, col_id, msgs in sessions_spec:
        sess = ChatSession(
            user_id=current_user.id,
            agent_id=ag_id,
            collection_id=col_id,
            title=title,
            is_saved=is_saved,
        )
        db.add(sess)
        db.flush()
        _track(db, "chat_sessions", sess.id)

        for role, content, extra in msgs:
            ex = extra or {}
            msg = ChatMessage(
                session_id=sess.id,
                role=role,
                content=content,
                sources=ex.get("sources", []),
                reasoning_trace=ex.get("trace", []),
                route=ex.get("route"),
                guardrail_triggered=ex.get("guardrail"),
                metrics=ex.get("metrics", {}),
            )
            db.add(msg)
            db.flush()
            _track(db, "chat_messages", msg.id)

    # 9. Demo Audit Logs (populates User Token Summary, Audit Log, & Status Bar metrics)
    audit_entries = [
        (current_user, "Summarize Acme Corp renewal blockers", "Executive Deal Desk", 18200, 14500, 3700, "0.0990", 1840, None, None, False, "completed", 0),
        (current_user, "Generate 30/60/90-day recovery plan table", "Q4 Recovery Planner", 12400, 9800, 2600, "0.0684", 1420, None, None, False, "completed", 1),
        (demo_users[0], "Compare pgvector HNSW latency vs IVFFlat in EIA-412", "Engineering Incident Triage", 48200, 41000, 7200, "0.2310", 1640, None, None, False, "completed", 0),
        (demo_users[0], "Summarize Jira sprint blockers for Enterprise Intelligent Agent v2", "Engineering Incident Triage", 24800, 21200, 3600, "0.1176", 1290, None, None, False, "completed", 2),
        (demo_users[1], "Q4 cloud cost optimization variance report", "Q4 Recovery Planner", 64500, 56000, 8500, "0.2955", 2150, "EMAIL_ADDRESS masked", None, False, "completed", 1),
        (demo_users[1], "Export payroll sheet and routing number", "orchestrator", 0, 0, 0, "0.0000", 14, None, "Strict Finance & PII matched", False, "blocked", 0),
        (demo_users[2], "Show Acme Corp executive deal terms", "Executive Deal Desk", 13200, 11400, 1800, "0.0612", 950, None, None, True, "blocked", 1),
        (demo_users[2], "Access Q4 Executive & CRM collection", "rbac", 0, 0, 0, "0.0000", 8, None, None, True, "blocked", 3),
        (demo_users[3], "Hybrid work equipment stipend eligibility", "HR Operations v2", 31400, 26800, 4600, "0.1494", 880, "PERSON masked", None, False, "completed", 1),
        (demo_users[3], "List all employee onboarding checklist items", "HR Operations v2", 19600, 16900, 2700, "0.0912", 790, None, None, False, "completed", 4),
        (demo_users[4], "Check Tower B logistics SLA status", "internal", 9400, 8100, 1300, "0.0438", 740, None, None, False, "completed", 2),
    ]
    for u, q_text, ag_used, tot, p_tok, c_tok, cost, lat, pii, gr, rbac, st, days_ago in audit_entries:
        al = AuditLog(
            user_id=u.id,
            user_email=u.email,
            query=q_text,
            agent_used=ag_used,
            response_summary=f"{st}: {q_text}",
            sources_cited=[],
            tokens_used=tot,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost=cost,
            latency_ms=lat,
            pii_flagged=pii,
            guardrail_triggered=gr,
            rbac_intercepted=rbac,
            status=st,
            created_at=now - timedelta(days=days_ago, hours=1),
        )
        db.add(al)
        db.flush()
        _track(db, "audit_logs", al.id)

    db.commit()
    return {"already_active": False, **get_demo_status(db)}


def clear_demo_data(db: Session) -> dict:
    """Delete ONLY records tracked in DemoRecord in dependency-safe order."""
    records = db.query(DemoRecord).all()
    if not records:
        return {"cleared": 0}

    by_table: dict[str, list[int]] = {}
    for r in records:
        by_table.setdefault(r.table_name, []).append(r.record_id)

    model_order = [
        ("audit_logs", AuditLog),
        ("chat_messages", ChatMessage),
        ("chat_sessions", ChatSession),
        ("agents", Agent),
        ("collection_role_access", CollectionRoleAccess),
        ("collection_connectors", CollectionConnector),
        ("collections", Collection),
        ("document_chunks", DocumentChunk),
        ("gmail_mcp_configs", GmailMcpConfig),
        ("connector_sync_runs", ConnectorSyncRun),
        ("connectors", Connector),
        ("pattern_rules", PatternRule),
        ("guardrail_profiles", GuardrailProfile),
        ("llm_endpoints", LlmEndpoint),
        ("secret_vault", SecretVault),
        ("users", User),
    ]

    deleted = 0
    for table_name, model_cls in model_order:
        ids = by_table.get(table_name)
        if ids:
            deleted += (
                db.query(model_cls)
                .filter(model_cls.id.in_(ids))
                .delete(synchronize_session=False)
            )

    db.query(DemoRecord).delete(synchronize_session=False)
    db.commit()
    return {"cleared": deleted}
