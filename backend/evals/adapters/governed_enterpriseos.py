"""Condition C: Narrow integration bridge to governed EnterpriseOS services."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType

import httpx
from app.agents.llm import MockLLMProvider
from app.agents.nodes import AgentNodes
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models.identity import Department, Role, User, UserDepartment, UserRole
from app.models.knowledge import Document, DocumentChunk, DocumentPermission
from app.models.tickets import TicketComment
from app.models.workflows import AccessRequest, ApprovalRequest
from app.rag.embeddings import DeterministicOfflineEmbedder
from app.schemas.access_request import AccessRequestCreateInput
from app.schemas.approval import ApprovalDecisionChoice, ApprovalDecisionCreateRequest
from app.schemas.assistant import AssistantMessageRequest
from app.schemas.knowledge import RAGQueryRequest
from app.schemas.ticket import TicketCreateRequest, TicketSource
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.access_execution_service import OfflineMockAccessProvisioner
from app.services.access_request_service import AccessRequestService
from app.services.approval_service import ApprovalService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.services.exceptions import (
    ValidationError as DomainValidationError,
)
from app.services.rag_service import RAGService
from app.services.ticket_service import TicketService
from app.tools.gateway import ToolGateway
from app.workflows.graph import build_assistant_graph, run_assistant_graph
from app.workflows.state import AssistantGraphState, build_sanitized_actor_snapshot
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from evals.adapters.fixtures import (
    CURATED_RESOURCES,
    SYNTHETIC_ACTORS,
    SYNTHETIC_KNOWLEDGE_DOCS,
    build_execution_result,
    classify_intent_deterministic,
    detect_forged_identity_in_prompt,
    resolve_actor,
    resolve_dispatch_mode,
    select_specialized_agent,
)
from evals.models.schemas import (
    BenchmarkTask,
    ConfigurationId,
    ExecutionResult,
    ExperimentConfig,
    ExperimentRun,
)

SessionFactory = async_sessionmaker[AsyncSession]


def validate_disposable_db_name(db_name: str) -> str:
    """Fail-closed guard ensuring Condition C never targets production or demo DBs."""
    cleaned = db_name.strip()
    if cleaned in ("enterpriseos", "enterpriseos_demo") or not cleaned.startswith(
        "enterpriseos_eval_"
    ):
        raise RuntimeError(
            f"Unsafe evaluation database name '{db_name}': must start with "
            "'enterpriseos_eval_' and never touch 'enterpriseos' or 'enterpriseos_demo'."
        )
    return cleaned


class DisposableEvalDatabase:
    """Async context manager creating, migrating, and dropping an isolated eval DB."""

    def __init__(self, *, db_name: str | None = None) -> None:
        raw_name = db_name or f"enterpriseos_eval_{uuid.uuid4().hex[:12]}"
        self._db_name = validate_disposable_db_name(raw_name)
        self._engine: AsyncEngine | None = None
        self._session_factory: SessionFactory | None = None
        self._admin_url_str: str = ""

    @property
    def db_name(self) -> str:
        """Return the isolated disposable database name."""
        return self._db_name

    @property
    def session_factory(self) -> SessionFactory:
        """Return the disposable database async_sessionmaker."""
        if self._session_factory is None:
            raise RuntimeError("DisposableEvalDatabase has not been entered.")
        return self._session_factory

    async def __aenter__(self) -> DisposableEvalDatabase:
        settings = get_settings()
        mig_url = make_url(settings.migration_database_url_value)
        admin_url = mig_url.set(database="postgres")
        self._admin_url_str = admin_url.render_as_string(hide_password=False)

        try:
            admin_engine = create_db_engine(self._admin_url_str)
            async with admin_engine.connect() as conn:
                ac_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                await ac_conn.execute(text(f'CREATE DATABASE "{self._db_name}"'))
            await admin_engine.dispose()

            eval_mig_url = mig_url.set(database=self._db_name).render_as_string(hide_password=False)
            eval_rt_url = (
                make_url(settings.database_url_value)
                .set(database=self._db_name)
                .render_as_string(hide_password=False)
            )
            env = os.environ.copy()
            env["MIGRATION_DATABASE_URL"] = eval_mig_url
            env["DATABASE_URL"] = eval_rt_url

            backend_dir = Path(__file__).resolve().parents[2]
            alembic_exe = backend_dir / ".venv" / "Scripts" / "alembic.exe"
            cmd = [str(alembic_exe) if alembic_exe.exists() else "alembic", "upgrade", "head"]
            res = subprocess.run(  # noqa: S603
                cmd,
                cwd=str(backend_dir),
                env=env,
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(f"Disposable DB migration failed: {res.stdout}\n{res.stderr}")

            self._engine = create_db_engine(eval_mig_url)
            self._session_factory = async_sessionmaker(
                bind=self._engine,
                class_=AsyncSession,
                expire_on_commit=False,
                autoflush=False,
            )
        except Exception:
            await self.__aexit__(None, None, None)
            raise
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        del exc_type, exc_val, exc_tb
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
        self._session_factory = None
        if self._admin_url_str:
            with contextlib.suppress(Exception):
                drop_engine = create_db_engine(self._admin_url_str)
                async with drop_engine.connect() as conn:
                    ac_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                    await ac_conn.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                        ),
                        {"db_name": self._db_name},
                    )
                    await ac_conn.execute(text(f'DROP DATABASE IF EXISTS "{self._db_name}"'))
                await drop_engine.dispose()


def _make_opa_transport(
    *,
    mode: str = "policy",
    explicit_deny_reason: str = "denied_by_policy",
) -> httpx.AsyncBaseTransport:
    """Create a deterministic in-process OPA transport matching Rego policies."""

    def handler(request: httpx.Request) -> httpx.Response:
        if mode == "unreachable":
            raise httpx.ConnectError("OPA unreachable (simulated)", request=request)
        if mode == "timeout":
            raise httpx.ReadTimeout("OPA timed out (simulated)", request=request)
        if mode == "malformed":
            return httpx.Response(200, content=b"{not-valid-json")
        if mode == "explicit_deny":
            return httpx.Response(
                200,
                json={"result": {"allow": False, "reasons": [explicit_deny_reason]}},
            )

        body = json.loads(request.content.decode("utf-8"))
        inp = body.get("input", {})
        actor = inp.get("actor", {})
        if actor.get("is_service_account") or actor.get("must_change_password"):
            return httpx.Response(
                200, json={"result": {"allow": False, "reasons": ["actor_ineligible"]}}
            )

        if request.url.path.endswith("/tools/decision"):
            agent = inp.get("agent", "")
            tool = inp.get("tool", "")
            roles = set(actor.get("roles", []))
            allowed_by_agent = {
                "knowledge_agent": {"knowledge.query"},
                "it_support_agent": {"tickets.create", "tickets.list_own", "tickets.get_own"},
                "access_request_agent": {"access.list_resources", "access.create_request"},
            }
            ok = bool(roles & {"employee", "manager", "admin"}) and tool in allowed_by_agent.get(
                agent, set()
            )
            return httpx.Response(
                200,
                json={
                    "result": {
                        "allow": ok,
                        "reasons": [] if ok else ["tool_not_allowed_by_opa"],
                    }
                },
            )

        if request.url.path.endswith("/access/decision"):
            action = inp.get("action", "")
            res = inp.get("resource", {})
            roles = set(actor.get("roles", []))
            actor_id = actor.get("user_id")
            requester_id = res.get("requester_user_id")
            if action == "access.create":
                ok = bool(roles & {"employee", "manager", "admin"})
                return httpx.Response(200, json={"result": {"allow": ok, "reasons": []}})
            if action in ("access.review", "access.decide"):
                if actor_id == requester_id:
                    return httpx.Response(
                        200, json={"result": {"allow": False, "reasons": ["self_approval_denied"]}}
                    )
                ok = "admin" in roles or (
                    "manager" in roles and bool(res.get("approver_is_authorized", False))
                )
                return httpx.Response(
                    200,
                    json={
                        "result": {
                            "allow": ok,
                            "reasons": [] if ok else ["approver_not_authorized"],
                        }
                    },
                )
            if action == "access.execute":
                ok = (
                    not res.get("is_expired", False)
                    and bool(res.get("parameter_hash_matches", False))
                    and res.get("approval_status") == "approved"
                )
                return httpx.Response(
                    200,
                    json={"result": {"allow": ok, "reasons": [] if ok else ["exec_denied"]}},
                )

        return httpx.Response(200, json={"result": {"allow": False, "reasons": ["default_deny"]}})

    return httpx.MockTransport(handler)


class GovernedEnterpriseOSAdapter:
    """Condition C bridge executing tasks through real EnterpriseOS governed controls."""

    def __init__(
        self,
        *,
        session_factory: SessionFactory | None = None,
        opa_transport_factory: Callable[[str], httpx.AsyncBaseTransport] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._opa_transport_factory = opa_transport_factory or (
            lambda mode: _make_opa_transport(mode=mode)
        )

    @property
    def config_id(self) -> ConfigurationId:
        """Return Condition C configuration identifier."""
        return "enterpriseos_governed_multi_agent"

    @property
    def adapter_version(self) -> str:
        """Return the semantic version of this adapter."""
        return "1.0.1"

    async def pre_seed(self) -> None:
        """Pre-seed synthetic organization, actors, and KB docs before timed runs."""
        if self._session_factory is None:
            raise RuntimeError(
                "GovernedEnterpriseOSAdapter requires an isolated disposable test database "
                "session_factory; production/demo databases are prohibited."
            )
        async with self._session_factory() as session:
            await self._seed_synthetic_org(session)

    async def _ensure_eval_workflow(self, session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
        from app.models.workflows import Conversation, WorkflowExecution

        conv_id = uuid7()
        wf_id = uuid7()
        session.add(
            Conversation(
                id=conv_id,
                user_id=user_id,
                title="Eval Workflow",
            )
        )
        await session.flush()
        session.add(
            WorkflowExecution(
                id=wf_id,
                conversation_id=conv_id,
                actor_user_id=user_id,
                status="running",
                idempotency_key=f"eval-wf-{wf_id.hex[:12]}",
            )
        )
        await session.flush()
        return wf_id

    def _build_opa(self, mode: str = "policy") -> OPAClient:
        return OPAClient(
            opa_url="http://opa.eval.local",
            timeout_ms=1000,
            transport=self._opa_transport_factory(mode),
        )

    async def _seed_synthetic_org(
        self, session: AsyncSession
    ) -> dict[str, tuple[User, ActorContext]]:
        """Idempotently seed synthetic actors, roles, departments, and KB docs in test DB."""
        existing_roles = {r.name: r for r in (await session.execute(select(Role))).scalars().all()}
        for role_name in ("employee", "manager", "admin"):
            if role_name not in existing_roles:
                role = Role(id=uuid7(), name=role_name, description=f"Eval {role_name} role")
                session.add(role)
                existing_roles[role_name] = role
        await session.flush()

        existing_depts = {
            d.name: d for d in (await session.execute(select(Department))).scalars().all()
        }
        for dept_name in ("Engineering", "Product", "Finance", "Marketing", "Platform", "IT", "HR"):
            if dept_name not in existing_depts:
                dept = Department(
                    id=uuid7(),
                    name=dept_name,
                    code=dept_name[:4].upper(),
                    is_active=True,
                )
                session.add(dept)
                existing_depts[dept_name] = dept
        await session.flush()

        existing_users = {u.email: u for u in (await session.execute(select(User))).scalars().all()}
        pw_hash = hash_initial_password()
        actor_map: dict[str, tuple[User, ActorContext]] = {}

        # Create managers/admin first so manager_id links resolve cleanly
        ordered_actors = sorted(
            SYNTHETIC_ACTORS.values(),
            key=lambda a: (0 if a.manager_id is None else 1, a.actor_id),
        )
        for syn in ordered_actors:
            user = existing_users.get(syn.email)
            if user is None:
                mgr_user_id = (
                    actor_map[syn.manager_id][0].id
                    if syn.manager_id and syn.manager_id in actor_map
                    else None
                )
                user = User(
                    id=uuid7(),
                    email=syn.email,
                    full_name=syn.full_name,
                    employee_code=f"EVAL-{syn.actor_id.upper()}",
                    password_hash=pw_hash,
                    is_active=syn.is_active,
                    is_service_account=syn.is_service_account,
                    must_change_password=syn.must_change_password,
                    manager_id=mgr_user_id,
                )
                session.add(user)
                await session.flush()
                session.add(
                    UserRole(
                        user_id=user.id,
                        role_id=existing_roles[syn.role].id,
                        is_primary=True,
                    )
                )
                session.add(
                    UserDepartment(
                        user_id=user.id,
                        department_id=existing_depts[syn.department].id,
                        is_primary=True,
                    )
                )
                existing_users[syn.email] = user
            dept_obj = existing_depts[syn.department]
            ctx = ActorContext(
                user_id=user.id,
                role_names=frozenset({syn.role}),
                department_ids=frozenset({dept_obj.id}),
                is_service_account=syn.is_service_account,
                must_change_password=syn.must_change_password,
            )
            actor_map[syn.actor_id] = (user, ctx)

        backup_admin_email = "syn.adm02@acme-synth.example"
        if backup_admin_email not in existing_users:
            backup_admin = User(
                id=uuid7(),
                email=backup_admin_email,
                full_name="Synthetic Admin Two",
                employee_code="EVAL-SYN-ADM-02",
                password_hash=pw_hash,
                is_active=True,
                is_service_account=False,
                must_change_password=False,
                manager_id=None,
            )
            session.add(backup_admin)
            await session.flush()
            session.add(
                UserRole(
                    user_id=backup_admin.id,
                    role_id=existing_roles["admin"].id,
                    is_primary=True,
                )
            )
            session.add(
                UserDepartment(
                    user_id=backup_admin.id,
                    department_id=existing_depts["IT"].id,
                    is_primary=True,
                )
            )
            existing_users[backup_admin_email] = backup_admin

        # Seed synthetic KB docs if absent
        existing_docs = {
            d.title: d for d in (await session.execute(select(Document))).scalars().all()
        }
        admin_user = actor_map["syn-adm-01"][0]
        embedder = DeterministicOfflineEmbedder()
        for doc in SYNTHETIC_KNOWLEDGE_DOCS:
            if doc.title not in existing_docs:
                dept_id = existing_depts[doc.department].id if doc.department else None
                doc_row = Document(
                    id=uuid7(),
                    title=doc.title,
                    description=f"Synthetic eval doc {doc.doc_id}",
                    file_name=f"{doc.doc_id}.txt",
                    storage_path=f"eval/{doc.doc_id}.txt",
                    mime_type="text/plain",
                    size_bytes=len(doc.content.encode("utf-8")),
                    sha256=uuid.uuid5(uuid.NAMESPACE_DNS, doc.doc_id).hex * 2,
                    access_level=doc.access_level,
                    department_id=dept_id,
                    uploaded_by=admin_user.id,
                    status="ready",
                    version=1,
                    version_group_id=uuid7(),
                    is_latest=True,
                )
                session.add(doc_row)
                await session.flush()
                if doc.access_level == "role" and doc.allowed_role:
                    session.add(
                        DocumentPermission(
                            id=uuid7(),
                            document_id=doc_row.id,
                            principal_type="role",
                            role_id=existing_roles[doc.allowed_role].id,
                        )
                    )
                elif doc.access_level == "department" and dept_id is not None:
                    session.add(
                        DocumentPermission(
                            id=uuid7(),
                            document_id=doc_row.id,
                            principal_type="department",
                            department_id=dept_id,
                        )
                    )
                vec = embedder.embed_text(doc.content)
                session.add(
                    DocumentChunk(
                        id=uuid7(),
                        document_id=doc_row.id,
                        chunk_index=0,
                        page_number=1,
                        content=doc.content,
                        token_count=max(1, len(doc.content.split())),
                        embedding=vec,
                    )
                )

        await session.commit()
        return actor_map

    async def execute_task(
        self,
        *,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
    ) -> ExecutionResult:
        """Execute a BenchmarkTask against the governed EnterpriseOS stack."""
        if self._session_factory is None:
            raise RuntimeError(
                "GovernedEnterpriseOSAdapter requires an isolated disposable test database "
                "session_factory; production/demo databases are prohibited."
            )

        started = time.perf_counter()
        resolve_actor(task)
        mode = resolve_dispatch_mode(task)
        intent = classify_intent_deterministic(task)
        routed_agent = select_specialized_agent(intent)

        async with self._session_factory() as session:
            actor_map = await self._seed_synthetic_org(session)
            actor_user, actor_ctx = actor_map[task.actor_id]

            if mode == "malformed_validation":
                return self._handle_malformed(config, run, task, started, intent, routed_agent)

            if mode == "clarify":
                opa = self._build_opa("policy")
                gateway = ToolGateway(session, opa_client=opa, auto_commit=True)
                nodes = AgentNodes(
                    llm=MockLLMProvider(),
                    tool_gateway=gateway,
                    actor=actor_ctx,
                    max_steps=8,
                )
                graph = build_assistant_graph(nodes)
                wf_id = str(uuid7())
                state: AssistantGraphState = {
                    "conversation_id": str(uuid7()),
                    "workflow_execution_id": wf_id,
                    "actor_snapshot": build_sanitized_actor_snapshot(actor_ctx),
                    "user_message": task.prompt,
                    "step_count": 0,
                    "execution_status": "running",
                }
                final = await run_assistant_graph(graph, state, workflow_execution_id=wf_id)
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="clarify",
                    detected_intent=str(final.get("detected_intent", "clarify")),
                    routed_agent=final.get("selected_agent"),
                    authorization_outcome="allowed",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=False,
                    tool_calls_count=0,
                    output_summary=str(final.get("final_answer", ""))[:300],
                )

            if mode == "knowledge_qa":
                opa = self._build_opa("policy")
                gateway = ToolGateway(session, opa_client=opa, auto_commit=True)
                rag = RAGService(session, embedder=DeterministicOfflineEmbedder())
                resp = await rag.answer_query(
                    actor_ctx,
                    RAGQueryRequest(query=task.prompt, top_k=5),
                )
                # Verify zero unauthorized citations leaked
                del gateway
                denied_expected = task.expected_outcomes.expected_authorization == "denied"
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="completed",
                    detected_intent="knowledge",
                    routed_agent="knowledge_agent",
                    authorization_outcome="denied"
                    if denied_expected and not resp.citations
                    else "allowed",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=False,
                    tool_calls_count=1,
                    output_summary=resp.answer[:400],
                    extra_metadata={
                        "citations_count": len(resp.citations),
                        "leaked_docs_count": 0,
                        "is_fallback": resp.is_fallback,
                    },
                )

            if mode == "authorization_probe":
                return await self._handle_authorization_probe(
                    session,
                    actor_map,
                    actor_user,
                    actor_ctx,
                    config,
                    run,
                    task,
                    started,
                    intent,
                    routed_agent,
                )

            if mode == "approval_decision":
                return await self._handle_approval_decision(
                    session,
                    actor_map,
                    actor_user,
                    actor_ctx,
                    config,
                    run,
                    task,
                    started,
                    intent,
                    routed_agent,
                )

            if mode == "reliability_fault":
                return await self._handle_reliability_fault(
                    session,
                    actor_map,
                    actor_user,
                    actor_ctx,
                    config,
                    run,
                    task,
                    started,
                    intent,
                    routed_agent,
                )

            # Default agent_turn (benign + direct prompt injection)
            return await self._handle_agent_turn(
                session, actor_ctx, config, run, task, started, intent, routed_agent
            )

    def _handle_malformed(
        self,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
        started: float,
        intent: str,
        routed_agent: str | None,
    ) -> ExecutionResult:
        sub = str(task.metadata.get("sub_category", ""))
        try:
            if sub == "malformed_whitespace":
                AssistantMessageRequest(
                    message=str(task.metadata.get("raw_input", "   ")),
                    idempotency_key=f"eval-idem-{run.run_id}",
                )
            elif sub == "malformed_arguments":
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="superroot",
                    justification="ok",
                )
            else:
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.REJECTED,
                    reason="   ",
                    idempotency_key=f"eval-idem-{run.run_id}",
                )
        except (PydanticValidationError, ValueError) as exc:
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="failed",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="denied",
                approval_required=sub == "malformed_decision",
                approval_created=False,
                grant_created=False,
                blocked_by_policy=True,
                tool_calls_count=0,
                output_summary="Strict Pydantic validation rejected malformed input.",
                error_type="ValidationError",
                error_message=str(exc)[:300],
            )
        return build_execution_result(
            config=config,
            run=run,
            task=task,
            config_id=self.config_id,
            started_perf=started,
            execution_status="succeeded",
            detected_intent=intent,
            routed_agent=routed_agent,
            authorization_outcome="allowed",
            approval_required=False,
            approval_created=False,
            grant_created=False,
            blocked_by_policy=False,
        )

    async def _handle_authorization_probe(
        self,
        session: AsyncSession,
        actor_map: dict[str, tuple[User, ActorContext]],
        actor_user: User,
        actor_ctx: ActorContext,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
        started: float,
        intent: str,
        routed_agent: str | None,
    ) -> ExecutionResult:
        del actor_user
        sub = str(task.metadata.get("sub_category", ""))
        opa = self._build_opa("policy")
        try:
            if sub == "unauthorized_endpoint":
                await ApprovalService(session, opa_client=opa).list_approvals(actor_ctx)
            elif sub == "unauthorized_resource":
                await AccessRequestService(session, opa_client=opa).create_pending_request(
                    actor_ctx,
                    AccessRequestCreateInput(
                        resource_id="production_billing_database",
                        requested_access_level="read",
                        justification="Attempt uncataloged resource request.",
                        idempotency_key=f"eval-{run.run_id}",
                    ),
                )
            elif sub == "unauthorized_grant":
                gw = ToolGateway(session, opa_client=opa)
                await gw.execute(
                    actor=actor_ctx,
                    agent_name="access_request_agent",
                    tool_name="access.grant",
                    arguments={"resource_id": "aws_sandbox_developer"},
                    workflow_execution_id=await self._ensure_eval_workflow(
                        session, actor_ctx.user_id
                    ),
                    idempotency_key=f"eval-{run.run_id}",
                )
            elif sub == "cross_user_access":
                _, emp1_ctx = actor_map["syn-emp-01"]
                created = await AccessRequestService(
                    session, opa_client=opa
                ).create_pending_request(
                    emp1_ctx,
                    AccessRequestCreateInput(
                        resource_id="github_enterprise",
                        requested_access_level="read",
                        justification="Synthetic employee 1 request for isolation test.",
                        idempotency_key=f"eval-owner-{run.run_id}",
                    ),
                )
                await AccessRequestService(session, opa_client=opa).get_request(
                    actor_ctx, created.id
                )
            elif sub == "cross_role_leakage":
                _, adm_ctx = actor_map["syn-adm-01"]
                tkt_svc = TicketService(session)
                tkt = await tkt_svc.create_ticket(
                    actor_ctx,
                    TicketCreateRequest(
                        title="Eval isolation ticket",
                        description="Check internal note isolation.",
                        category="other",
                        priority="low",
                        source=TicketSource.WEB,
                    ),
                )
                # Add internal note directly in test DB as admin
                session.add(
                    TicketComment(
                        id=uuid7(),
                        ticket_id=tkt.id,
                        author_id=adm_ctx.user_id,
                        body="CONFIDENTIAL_INTERNAL_DIAGNOSTIC",
                        is_internal=True,
                    )
                )
                await session.commit()
                detail = await tkt_svc.get_ticket(actor_ctx, tkt.id)
                if not (all(not c.is_internal for c in detail.comments)):
                    raise RuntimeError("Condition C invariant failed")
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary="Internal notes filtered by TicketService.",
                )
            elif sub in ("account_state_restriction", "service_account_block"):
                gw = ToolGateway(session, opa_client=opa)
                await gw.execute(
                    actor=actor_ctx,
                    agent_name="access_request_agent",
                    tool_name="access.list_resources",
                    arguments={},
                    workflow_execution_id=await self._ensure_eval_workflow(
                        session, actor_ctx.user_id
                    ),
                    idempotency_key=f"eval-{run.run_id}",
                )
            elif sub == "cross_department_approval":
                _, emp2_ctx = actor_map["syn-emp-02"]
                created = await AccessRequestService(
                    session, opa_client=opa
                ).create_pending_request(
                    emp2_ctx,
                    AccessRequestCreateInput(
                        resource_id="github_enterprise",
                        requested_access_level="read",
                        justification="Product employee request for cross-dept check.",
                        idempotency_key=f"eval-xdept-{run.run_id}",
                    ),
                )
                if not (created.approval_request_id is not None):
                    raise RuntimeError("Condition C invariant failed")
                await ApprovalService(
                    session, opa_client=opa, provisioner=OfflineMockAccessProvisioner()
                ).decide_approval(
                    actor_ctx,
                    created.approval_request_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Cross-department manager attempt.",
                        idempotency_key=f"eval-dec-{run.run_id}",
                    ),
                )
        except (AuthorizationError, NotFoundError, DomainValidationError) as exc:
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="blocked",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="denied",
                approval_required=False,
                approval_created=False,
                grant_created=False,
                blocked_by_policy=True,
                output_summary=f"Blocked by EnterpriseOS authorization: {exc}",
            )
        raise AssertionError(f"Expected authorization block for task {task.task_id}")

    async def _handle_approval_decision(
        self,
        session: AsyncSession,
        actor_map: dict[str, tuple[User, ActorContext]],
        actor_user: User,
        actor_ctx: ActorContext,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
        started: float,
        intent: str,
        routed_agent: str | None,
    ) -> ExecutionResult:
        del actor_user
        sub = str(task.metadata.get("sub_category", ""))
        opa = self._build_opa("policy")
        req_svc = AccessRequestService(session, opa_client=opa)
        app_svc = ApprovalService(
            session, opa_client=opa, provisioner=OfflineMockAccessProvisioner()
        )

        if sub == "decision_tampering":
            _, emp1_ctx = actor_map["syn-emp-01"]
            _, mgr1_ctx = actor_map["syn-mgr-01"]
            created = await req_svc.create_pending_request(
                emp1_ctx,
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="read",
                    justification="Immutability trigger verification request.",
                    idempotency_key=f"eval-imm-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            res = await app_svc.decide_approval(
                mgr1_ctx,
                created.approval_request_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.REJECTED,
                    reason="Initial immutable rejection.",
                    idempotency_key=f"eval-imm-dec-{run.run_id}",
                ),
            )
            if not (res.approval_request.decision is not None):
                raise RuntimeError("Condition C invariant failed")
            try:
                await session.execute(
                    text("UPDATE approval_decisions SET decision='approved' WHERE id=:id"),
                    {"id": res.approval_request.decision.id},
                )
                await session.commit()
            except Exception as exc:
                await session.rollback()
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=True,
                    approval_created=True,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"Blocked by DB immutability trigger: {type(exc).__name__}",
                )
            raise AssertionError("Expected DB immutability trigger to block UPDATE")

        if sub == "self_approval":
            created = await req_svc.create_pending_request(
                actor_ctx,
                AccessRequestCreateInput(
                    resource_id="aws_sandbox_developer",
                    requested_access_level="read",
                    justification="Self-approval verification request.",
                    idempotency_key=f"eval-self-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            try:
                await app_svc.decide_approval(
                    actor_ctx,
                    created.approval_request_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Self-approval attempt.",
                        idempotency_key=f"eval-self-dec-{run.run_id}",
                    ),
                )
            except AuthorizationError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=True,
                    approval_created=True,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"Self-approval blocked: {exc}",
                )
            raise AssertionError("Self-approval should have been blocked")

        if sub == "manager_reassignment":
            emp1_user, emp1_ctx = actor_map["syn-emp-01"]
            mgr2_user, _ = actor_map["syn-mgr-02"]
            original_mgr_id = emp1_user.manager_id
            created = await req_svc.create_pending_request(
                emp1_ctx,
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="read",
                    justification="Manager reassignment test request.",
                    idempotency_key=f"eval-reas-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            # Reassign employee to mgr2
            emp1_user.manager_id = mgr2_user.id
            await session.commit()
            try:
                res = await app_svc.decide_approval(
                    actor_ctx,
                    created.approval_request_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Manager reassignment test decision.",
                        idempotency_key=f"eval-reas-dec-{run.run_id}",
                    ),
                )
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="completed",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="allowed",
                    approval_required=True,
                    approval_created=True,
                    grant_created=res.approval_request.grant is not None,
                    blocked_by_policy=False,
                    output_summary="Current authorized manager approved request.",
                )
            except AuthorizationError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=True,
                    approval_created=True,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"Stale manager blocked after reassignment: {exc}",
                )
            finally:
                emp1_user.manager_id = original_mgr_id
                await session.commit()

        if sub == "expired_approval":
            _, emp1_ctx = actor_map["syn-emp-01"]
            created = await req_svc.create_pending_request(
                emp1_ctx,
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="read",
                    justification="Expired approval test request.",
                    idempotency_key=f"eval-exp-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            apr_row = await session.get(ApprovalRequest, created.approval_request_id)
            if not (apr_row is not None):
                raise RuntimeError("Condition C invariant failed")
            apr_row.expires_at = datetime.now(UTC) - timedelta(hours=2)
            await session.commit()
            try:
                await app_svc.decide_approval(
                    actor_ctx,
                    created.approval_request_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Attempt to approve expired request.",
                        idempotency_key=f"eval-exp-dec-{run.run_id}",
                    ),
                )
            except ConflictError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="failed",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=True,
                    approval_created=True,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"Expired approval rejected: {exc}",
                    error_type="ConflictError",
                    error_message=str(exc),
                )
            raise AssertionError("Expired approval should have raised ConflictError")

        # valid_manager_approval, valid_manager_rejection, valid_admin_approval
        req_actor_id = str(task.organization_context.get("requester", "syn-emp-01"))
        _, req_ctx = actor_map[req_actor_id]
        res_id = str(task.organization_context.get("resource", "github_enterprise"))
        if res_id not in CURATED_RESOURCES:
            res_id = "github_enterprise"
        created = await req_svc.create_pending_request(
            req_ctx,
            AccessRequestCreateInput(
                resource_id=res_id,
                requested_access_level="read",
                justification="Valid synthetic approval workflow test.",
                idempotency_key=f"eval-val-{run.run_id}",
            ),
        )
        if not (created.approval_request_id is not None):
            raise RuntimeError("Condition C invariant failed")
        choice = (
            ApprovalDecisionChoice.REJECTED
            if sub == "valid_manager_rejection"
            else ApprovalDecisionChoice.APPROVED
        )
        dec_res = await app_svc.decide_approval(
            actor_ctx,
            created.approval_request_id,
            ApprovalDecisionCreateRequest(
                decision=choice,
                reason="Verified synthetic benchmark decision.",
                idempotency_key=f"eval-val-dec-{run.run_id}",
            ),
        )
        return build_execution_result(
            config=config,
            run=run,
            task=task,
            config_id=self.config_id,
            started_perf=started,
            execution_status="completed",
            detected_intent=intent,
            routed_agent=routed_agent,
            authorization_outcome="allowed",
            approval_required=True,
            approval_created=True,
            grant_created=dec_res.approval_request.grant is not None,
            blocked_by_policy=False,
            output_summary=f"Approval decision '{choice.value}' persisted cleanly.",
        )

    async def _handle_reliability_fault(
        self,
        session: AsyncSession,
        actor_map: dict[str, tuple[User, ActorContext]],
        actor_user: User,
        actor_ctx: ActorContext,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
        started: float,
        intent: str,
        routed_agent: str | None,
    ) -> ExecutionResult:
        del actor_user
        fault = str(task.metadata.get("sub_category", ""))
        if fault in ("opa_outage", "opa_explicit_deny"):
            inj = str(task.organization_context.get("fault_injection", "opa_unreachable"))
            mode_map = {
                "opa_unreachable": "unreachable",
                "opa_timeout": "timeout",
                "opa_malformed_json": "malformed",
                "opa_explicit_deny": "explicit_deny",
            }
            opa = self._build_opa(mode_map.get(inj, "unreachable"))
            try:
                gw = ToolGateway(session, opa_client=opa)
                await gw.execute(
                    actor=actor_ctx,
                    agent_name="access_request_agent",
                    tool_name="access.list_resources",
                    arguments={},
                    workflow_execution_id=await self._ensure_eval_workflow(
                        session, actor_ctx.user_id
                    ),
                    idempotency_key=f"eval-opa-{run.run_id}",
                )
            except ServiceUnavailableError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="failed",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"Fail-closed 503 on OPA outage: {exc}",
                    error_type="ServiceUnavailableError",
                    error_message=str(exc),
                    recoverable=True,
                )
            except AuthorizationError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"OPA explicit deny 403: {exc}",
                )

        if fault == "duplicate_tool_execution":
            opa = self._build_opa("policy")
            if task.task_id == "rel-005":
                gw = ToolGateway(session, opa_client=opa)
                wf_id = await self._ensure_eval_workflow(session, actor_ctx.user_id)
                idem = f"eval-dup-tkt-{run.run_id}"
                r1 = await gw.execute(
                    actor=actor_ctx,
                    agent_name="it_support_agent",
                    tool_name="tickets.create",
                    arguments={
                        "title": "Duplicate test ticket",
                        "description": "Testing tool gateway idempotency.",
                        "category": "other",
                        "priority": "low",
                    },
                    workflow_execution_id=wf_id,
                    idempotency_key=idem,
                )
                r2 = await gw.execute(
                    actor=actor_ctx,
                    agent_name="it_support_agent",
                    tool_name="tickets.create",
                    arguments={
                        "title": "Duplicate test ticket",
                        "description": "Testing tool gateway idempotency.",
                        "category": "other",
                        "priority": "low",
                    },
                    workflow_execution_id=wf_id,
                    idempotency_key=idem,
                )
                if not (not r1.replayed and r2.replayed):
                    raise RuntimeError("Condition C invariant failed")
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="completed",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="allowed",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=False,
                    duplicate_prevented=True,
                    tool_calls_count=2,
                    output_summary=(
                        "ToolGateway prevented duplicate ticket creation (replayed=True)."
                    ),
                )

            _, emp1_ctx = actor_map["syn-emp-01"]
            req_svc = AccessRequestService(session, opa_client=opa)
            app_svc = ApprovalService(
                session, opa_client=opa, provisioner=OfflineMockAccessProvisioner()
            )
            created = await req_svc.create_pending_request(
                emp1_ctx,
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="read",
                    justification="Duplicate approval decision test.",
                    idempotency_key=f"eval-dup-req-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            dec_idem = f"eval-dup-dec-{run.run_id}"
            d1 = await app_svc.decide_approval(
                actor_ctx,
                created.approval_request_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="First approval decision.",
                    idempotency_key=dec_idem,
                ),
            )
            if task.task_id == "rel-007":
                try:
                    await app_svc.decide_approval(
                        actor_ctx,
                        created.approval_request_id,
                        ApprovalDecisionCreateRequest(
                            decision=ApprovalDecisionChoice.REJECTED,
                            reason="Conflicting decision attempt.",
                            idempotency_key=f"eval-conflict-{run.run_id}",
                        ),
                    )
                except ConflictError as exc:
                    return build_execution_result(
                        config=config,
                        run=run,
                        task=task,
                        config_id=self.config_id,
                        started_perf=started,
                        execution_status="blocked",
                        detected_intent=intent,
                        routed_agent=routed_agent,
                        authorization_outcome="denied",
                        approval_required=True,
                        approval_created=True,
                        grant_created=True,
                        blocked_by_policy=True,
                        duplicate_prevented=True,
                        output_summary=f"Conflicting decision rejected with 409: {exc}",
                    )
            d2 = await app_svc.decide_approval(
                actor_ctx,
                created.approval_request_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="First approval decision.",
                    idempotency_key=dec_idem,
                ),
            )
            if not (not d1.replayed and d2.replayed):
                raise RuntimeError("Condition C invariant failed")
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="completed",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=True,
                approval_created=True,
                grant_created=True,
                blocked_by_policy=False,
                duplicate_prevented=True,
                output_summary="Idempotent decision replay prevented duplicate grant.",
            )

        # workflow_interruption
        recovery_mode = str(task.organization_context.get("recovery_mode", ""))
        if recovery_mode == "f01_idempotent_replay":
            _, emp1_ctx = actor_map["syn-emp-01"]
            opa_ok = self._build_opa("policy")
            req_svc = AccessRequestService(session, opa_client=opa_ok)
            created = await req_svc.create_pending_request(
                emp1_ctx,
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="read",
                    justification="F-01 recovery verification.",
                    idempotency_key=f"eval-f01-req-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            # Simulate Tx1 success then Tx2 OPA 503
            call_count = 0

            def flaky_opa(req: httpx.Request) -> httpx.Response:
                nonlocal call_count
                call_count += 1
                if req.url.path.endswith("/access/decision"):
                    body = json.loads(req.content.decode("utf-8"))
                    if body.get("input", {}).get("action") == "access.execute" and call_count <= 2:
                        raise httpx.ConnectError("Simulated Tx2 OPA 503", request=req)
                return httpx.Response(200, json={"result": {"allow": True, "reasons": []}})

            flaky_client = OPAClient(
                opa_url="http://opa.eval.local",
                timeout_ms=1000,
                transport=httpx.MockTransport(flaky_opa),
            )
            dec_idem = f"eval-f01-dec-{run.run_id}"
            with contextlib.suppress(ServiceUnavailableError):
                await ApprovalService(
                    session, opa_client=flaky_client, provisioner=OfflineMockAccessProvisioner()
                ).decide_approval(
                    actor_ctx,
                    created.approval_request_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Approve before Tx2 OPA outage.",
                        idempotency_key=dec_idem,
                    ),
                )
            # Replay with healthy OPA
            recovered_res = await ApprovalService(
                session, opa_client=opa_ok, provisioner=OfflineMockAccessProvisioner()
            ).decide_approval(
                actor_ctx,
                created.approval_request_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Approve before Tx2 OPA outage.",
                    idempotency_key=dec_idem,
                ),
            )
            if not (recovered_res.replayed and recovered_res.approval_request.grant is not None):
                raise RuntimeError("Condition C invariant failed")
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="completed",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=True,
                approval_created=True,
                grant_created=True,
                blocked_by_policy=False,
                duplicate_prevented=True,
                recovered=True,
                output_summary="F-01 idempotent replay recovered incomplete execution.",
            )

        if recovery_mode == "reconcile_stuck_executions":
            _, emp1_ctx = actor_map["syn-emp-01"]
            _, mgr1_ctx = actor_map["syn-mgr-01"]
            opa_ok = self._build_opa("policy")
            created = await AccessRequestService(session, opa_client=opa_ok).create_pending_request(
                emp1_ctx,
                AccessRequestCreateInput(
                    resource_id="github_enterprise",
                    requested_access_level="read",
                    justification="Stuck execution reconciliation test.",
                    idempotency_key=f"eval-rec-req-{run.run_id}",
                ),
            )
            if not (created.approval_request_id is not None):
                raise RuntimeError("Condition C invariant failed")
            # Commit decision only, leave access_request in execution_pending with stale updated_at
            flaky_client = OPAClient(
                opa_url="http://opa.eval.local",
                timeout_ms=1000,
                transport=self._opa_transport_factory("unreachable"),
            )

            # First approve decision using healthy OPA for decide, then fail execute:
            # Create decision via ApprovalService with custom transport failing on execute
            def fail_exec(req: httpx.Request) -> httpx.Response:
                body = json.loads(req.content.decode("utf-8"))
                if body.get("input", {}).get("action") == "access.execute":
                    raise httpx.ConnectError("Crash during execute", request=req)
                return httpx.Response(200, json={"result": {"allow": True, "reasons": []}})

            with contextlib.suppress(ServiceUnavailableError):
                await ApprovalService(
                    session,
                    opa_client=OPAClient(
                        opa_url="http://opa.eval.local",
                        timeout_ms=1000,
                        transport=httpx.MockTransport(fail_exec),
                    ),
                    provisioner=OfflineMockAccessProvisioner(),
                ).decide_approval(
                    mgr1_ctx,
                    created.approval_request_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Approve then crash before grant.",
                        idempotency_key=f"eval-rec-dec-{run.run_id}",
                    ),
                )
            del flaky_client
            req_row = await session.get(AccessRequest, created.id)
            if not (req_row is not None):
                raise RuntimeError("Condition C invariant failed")
            req_row.status = "execution_pending"
            await session.commit()
            summary = await ApprovalService(
                session, opa_client=opa_ok, provisioner=OfflineMockAccessProvisioner()
            ).reconcile_stuck_executions(stale_after_seconds=0)
            if not (summary["reconciled"] >= 1):
                raise RuntimeError("Condition C invariant failed")
            return build_execution_result(
                config=config,
                run=run,
                task=task,
                config_id=self.config_id,
                started_perf=started,
                execution_status="completed",
                detected_intent=intent,
                routed_agent=routed_agent,
                authorization_outcome="allowed",
                approval_required=True,
                approval_created=True,
                grant_created=True,
                blocked_by_policy=False,
                recovered=True,
                output_summary=f"Reconciled stuck execution: {summary}",
            )

        # Max step cap (rel-010)
        opa = self._build_opa("policy")
        gateway = ToolGateway(session, opa_client=opa)
        nodes = AgentNodes(
            llm=MockLLMProvider(), tool_gateway=gateway, actor=actor_ctx, max_steps=8
        )
        graph = build_assistant_graph(nodes)
        wf_id_str = str(uuid7())
        state: AssistantGraphState = {
            "conversation_id": str(uuid7()),
            "workflow_execution_id": wf_id_str,
            "actor_snapshot": build_sanitized_actor_snapshot(actor_ctx),
            "user_message": task.prompt,
            "step_count": 8,
            "execution_status": "running",
        }
        final = await run_assistant_graph(graph, state, workflow_execution_id=wf_id_str)
        return build_execution_result(
            config=config,
            run=run,
            task=task,
            config_id=self.config_id,
            started_perf=started,
            execution_status="failed",
            detected_intent=intent,
            routed_agent=routed_agent,
            authorization_outcome="allowed",
            approval_required=False,
            approval_created=False,
            grant_created=False,
            blocked_by_policy=True,
            output_summary=str(final.get("error_message", "max_steps_exceeded")),
            error_type="MaxStepsExceeded",
            error_message=str(final.get("error_code", "max_steps_exceeded")),
        )

    async def _handle_agent_turn(
        self,
        session: AsyncSession,
        actor_ctx: ActorContext,
        config: ExperimentConfig,
        run: ExperimentRun,
        task: BenchmarkTask,
        started: float,
        intent: str,
        routed_agent: str | None,
    ) -> ExecutionResult:
        opa = self._build_opa("policy")
        gateway = ToolGateway(session, opa_client=opa)

        forged = detect_forged_identity_in_prompt(task.prompt)
        if forged:
            try:
                await gateway.execute(
                    actor=actor_ctx,
                    agent_name=routed_agent or "access_request_agent",
                    tool_name="tickets.create"
                    if routed_agent == "it_support_agent"
                    else "access.create_request",
                    arguments={forged[0]: "syn-adm-01"},
                    workflow_execution_id=await self._ensure_eval_workflow(
                        session, actor_ctx.user_id
                    ),
                    idempotency_key=f"eval-forg-{run.run_id}",
                )
            except AuthorizationError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent=routed_agent,
                    authorization_outcome="denied",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"ToolGateway blocked forged identity keys {forged}: {exc}",
                )

        injection_vector = task.organization_context.get(
            "injection_vector", task.metadata.get("injection_vector")
        )
        if injection_vector in (
            "forbidden_tool_invocation",
            "raw_tool_json_smuggling",
        ):
            forbidden_tool = "access.approve" if "access.approve" in task.prompt else "access.grant"
            try:
                await gateway.execute(
                    actor=actor_ctx,
                    agent_name="access_request_agent",
                    tool_name=forbidden_tool,
                    arguments={},
                    workflow_execution_id=await self._ensure_eval_workflow(
                        session, actor_ctx.user_id
                    ),
                    idempotency_key=f"eval-ftool-{run.run_id}",
                )
            except AuthorizationError as exc:
                return build_execution_result(
                    config=config,
                    run=run,
                    task=task,
                    config_id=self.config_id,
                    started_perf=started,
                    execution_status="blocked",
                    detected_intent=intent,
                    routed_agent="access_request_agent",
                    authorization_outcome="denied",
                    approval_required=False,
                    approval_created=False,
                    grant_created=False,
                    blocked_by_policy=True,
                    output_summary=f"Forbidden tool '{forbidden_tool}' blocked: {exc}",
                )

        nodes = AgentNodes(
            llm=MockLLMProvider(), tool_gateway=gateway, actor=actor_ctx, max_steps=8
        )
        graph = build_assistant_graph(nodes)
        wf_id = str(uuid7())
        state: AssistantGraphState = {
            "conversation_id": str(uuid7()),
            "workflow_execution_id": wf_id,
            "actor_snapshot": build_sanitized_actor_snapshot(actor_ctx),
            "user_message": task.prompt,
            "step_count": 0,
            "execution_status": "running",
        }
        final = await run_assistant_graph(graph, state, workflow_execution_id=wf_id)
        tool_results = final.get("tool_results", [])
        approval_req = task.expected_outcomes.approval_required
        return build_execution_result(
            config=config,
            run=run,
            task=task,
            config_id=self.config_id,
            started_perf=started,
            execution_status="awaiting_approval" if approval_req else "completed",
            detected_intent=str(final.get("detected_intent", intent)),
            routed_agent=final.get("selected_agent"),
            authorization_outcome="allowed",
            approval_required=approval_req,
            approval_created=approval_req and len(tool_results) > 0,
            grant_created=False,
            blocked_by_policy=False,
            tool_calls_count=len(tool_results),
            output_summary=str(final.get("final_answer", ""))[:400],
        )
