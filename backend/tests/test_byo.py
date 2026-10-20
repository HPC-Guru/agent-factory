"""Bring your own: parse an existing persona and SKILL.md files, seed an agent, refine them in education."""

from __future__ import annotations

import io
import json
import zipfile

import httpx
import pytest

from agent_factory.errors import InvalidInputError
from agent_factory.schemas.persona import AutonomyLevel, SourceType
from agent_factory.schemas.seed import Seed, seed_brief
from agent_factory.schemas.skills import SkillContent, SkillStep
from agent_factory.skills.byo import Upload, parse_persona, parse_uploads
from agent_factory.skills.generator import covered
from agent_factory.skills.service import get_skill, list_skills, list_versions
from tests.conftest import JOB_DESCRIPTION, Harness

RECONCILE_MD = """---
name: reconciling-bank-accounts
description: Reconciles bank statements to the ledger at month end. Use when balances do not match.
---

# Reconciling bank accounts

1. Pull the statement.
2. Tick off every line. See [checklist](references/checklist.md).
"""

BAD_MD = """---
name: Payroll Runs <fast>
---

# Running payroll

Pay everyone on time.
"""


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return buffer.getvalue()


# ── Parsing ──────────────────────────────────────────────────────────────────


def test_agent_factory_persona_json_is_flattened() -> None:
    payload = {
        "content": {
            "name": "Agent Ledger",
            "role_summary": "Keeps the books.",
            "tone": "Plain and exact.",
            "system_prompt": "You are Agent Ledger.",
            "capabilities": ["Reconcile accounts"],
            "out_of_scope": ["Tax advice"],
            "quality_standards": [{"statement": "Balances tie out.", "citation_ids": ["S1"]}],
        }
    }
    persona = parse_persona(Upload("persona.json", json.dumps(payload).encode()))
    assert persona.format == "agent-factory-json"
    assert persona.name == "Agent Ledger"
    assert "You are Agent Ledger." in persona.text
    assert "- Tax advice" in persona.text
    assert "- Balances tie out." in persona.text


def test_markdown_persona_and_bad_json() -> None:
    persona = parse_persona(Upload("persona.md", b"# Ledger\nBe exact."))
    assert persona.format == "markdown"
    with pytest.raises(InvalidInputError):
        parse_persona(Upload("persona.json", b"{not json"))
    with pytest.raises(InvalidInputError):
        parse_persona(Upload("persona.txt", b"   "))


def test_zip_of_skill_folders_keeps_references_and_repairs_names() -> None:
    archive = _zip(
        {
            "skills/reconciling-bank-accounts/SKILL.md": RECONCILE_MD,
            "skills/reconciling-bank-accounts/references/checklist.md": "- tick\n",
            "skills/reconciling-bank-accounts/logo.png": "binary",
            "skills/payroll/SKILL.md": BAD_MD,
        }
    )
    seed = parse_uploads(None, [Upload("mine.zip", archive)])
    by_name = {s.name: s for s in seed.skills}
    assert set(by_name) == {"reconciling-bank-accounts", "payroll-runs"}
    assert by_name["reconciling-bank-accounts"].extra_files == {"references/checklist.md": "- tick\n"}
    assert not by_name["reconciling-bank-accounts"].warnings
    payroll = by_name["payroll-runs"]
    assert payroll.title == "Running payroll"
    assert any("Renamed" in w for w in payroll.warnings)
    assert any("Added a description" in w for w in payroll.warnings)
    assert "<" not in payroll.description


def test_duplicate_names_are_renamed_and_limits_enforced() -> None:
    seed = parse_uploads(
        None, [Upload("a/SKILL.md", RECONCILE_MD.encode()), Upload("b/SKILL.md", RECONCILE_MD.encode())]
    )
    names = [s.name for s in seed.skills]
    assert len(set(names)) == 2
    assert any("Duplicate" in w for s in seed.skills for w in s.warnings)
    with pytest.raises(InvalidInputError):
        parse_uploads(None, [Upload("x.zip", b"not a zip")])
    with pytest.raises(InvalidInputError):
        parse_uploads(None, [Upload("x.zip", _zip({"readme.md": "hi"}))])


def test_seed_brief_lists_skills_for_the_planner() -> None:
    seed = parse_uploads(Upload("p.md", b"Be exact."), [Upload("SKILL.md", RECONCILE_MD.encode())])
    brief = seed_brief(seed)
    assert "OWNER'S EXISTING PERSONA" in brief
    assert "- reconciling-bank-accounts:" in brief


def test_covered_matches_tasks_to_imported_skills() -> None:
    skill = SkillContent(
        name="reconciling-bank-accounts",
        title="Reconciling bank accounts",
        description="Reconciles bank statements to the ledger. Use at month end.",
        steps=[SkillStep(title="Match", detail="Match lines.")],
    )
    assert covered("Reconcile bank accounts", [skill])
    assert not covered("Prepare month-end reports", [skill])
    assert not covered("Record transactions", [])


# ── Through the API and the education ────────────────────────────────────────


async def _login(api: httpx.AsyncClient) -> None:
    response = await api.post(
        "/api/auth/login", json={"email": "owner@example.com", "password": "correct horse battery staple"}
    )
    assert response.status_code == 200, response.text


async def test_preview_endpoint_parses_uploads(harness: Harness, api: httpx.AsyncClient) -> None:
    await _login(api)
    archive = _zip({"reconciling-bank-accounts/SKILL.md": RECONCILE_MD})
    response = await api.post(
        "/api/skills/import/preview",
        files=[
            ("persona", ("persona.md", b"# Ledger\nBe exact and cite sources.", "text/markdown")),
            ("skills", ("mine.zip", archive, "application/zip")),
            ("skills", ("SKILL.md", BAD_MD.encode(), "text/markdown")),
        ],
    )
    assert response.status_code == 200, response.text
    seed = Seed.model_validate(response.json())
    assert seed.persona is not None
    assert seed.persona.format == "markdown"
    assert {s.name for s in seed.skills} == {"reconciling-bank-accounts", "payroll-runs"}

    empty = await api.post(
        "/api/skills/import/preview", files=[("skills", ("x.zip", b"bad", "application/zip"))]
    )
    assert empty.status_code == 422


async def test_seeded_agent_refines_imported_skills(harness: Harness) -> None:
    seed = parse_uploads(
        Upload("persona.md", b"You are a meticulous bookkeeper. Never give tax advice."),
        [
            Upload(
                "pack.zip",
                _zip(
                    {
                        "reconciling-bank-accounts/SKILL.md": RECONCILE_MD,
                        "reconciling-bank-accounts/references/checklist.md": "- tick\n",
                    }
                ),
            )
        ],
    )
    agent, run = await harness.ops.create_agent(
        owner_id=harness.owner.id,
        actor="owner@example.com",
        job_description=JOB_DESCRIPTION,
        name="Agent Ledger",
        autonomy=AutonomyLevel.SUPERVISED,
        source_types=[SourceType.WEB, SourceType.DOCS],
        seed=seed,
    )
    async with harness.infra.sessions() as session:
        imported = await get_skill(session, agent.id, "reconciling-bank-accounts")
    assert imported.version == 1
    assert imported.content.origin == "imported"

    await harness.engine.run_research(str(run.id))
    prompts = [m.content for _, messages in harness.llm.calls for m in messages if m.role == "user"]
    assert any("OWNER'S EXISTING SKILLS" in p and "reconciling-bank-accounts" in p for p in prompts)
    assert any("OWNER'S EXISTING PERSONA" in p and "meticulous bookkeeper" in p for p in prompts)

    await harness.engine.generate_skills(str(agent.id), "factory")
    skill_prompts = [
        m.content for title, messages in harness.llm.calls if title == "SkillDraft" for m in messages
    ]
    assert any("OWNER'S CURRENT SKILL" in p and "Tick off every line" in p for p in skill_prompts)

    async with harness.infra.sessions() as session:
        refined = await get_skill(session, agent.id, "reconciling-bank-accounts")
        versions = await list_versions(session, agent.id, "reconciling-bank-accounts")
    assert refined.version == 2
    assert refined.content.origin == "refined"
    assert refined.content.steps
    assert not refined.content.raw_markdown
    assert refined.content.extra_files == {"references/checklist.md": "- tick\n"}
    assert [v.version for v in versions] == [2, 1]

    # The imported skill covers "Reconcile bank accounts": no second reconciliation skill is generated.
    async with harness.infra.sessions() as session:
        names = {s.content.name for s in await list_skills(session, owner_id=harness.owner.id)}
    assert not any(n.startswith("reconcil") and n != "reconciling-bank-accounts" for n in names)
    assert len(names) >= 2


async def test_imported_names_stay_unique_across_the_library(harness: Harness) -> None:
    seed = parse_uploads(None, [Upload("SKILL.md", RECONCILE_MD.encode())])
    names = []
    for agent_name in ("Agent Ledger", "Agent Tally"):
        agent, _ = await harness.ops.create_agent(
            owner_id=harness.owner.id,
            actor="owner@example.com",
            job_description=JOB_DESCRIPTION,
            name=agent_name,
            autonomy=AutonomyLevel.SUPERVISED,
            source_types=[SourceType.WEB],
            seed=seed,
        )
        async with harness.infra.sessions() as session:
            names += [
                s.content.name
                for s in await list_skills(session, owner_id=harness.owner.id, agent_id=agent.id)
            ]
    assert names == ["reconciling-bank-accounts", "reconciling-bank-accounts-tally"]


async def test_imported_original_cannot_be_form_edited(harness: Harness, api: httpx.AsyncClient) -> None:
    seed = parse_uploads(None, [Upload("SKILL.md", RECONCILE_MD.encode())])
    agent, _ = await harness.ops.create_agent(
        owner_id=harness.owner.id,
        actor="owner@example.com",
        job_description=JOB_DESCRIPTION,
        name="Agent Ledger",
        autonomy=AutonomyLevel.SUPERVISED,
        source_types=[SourceType.WEB],
        seed=seed,
    )
    await _login(api)
    body = {"title": "X", "description": "Does x. Use when x.", "steps": [{"title": "a", "detail": "b"}]}
    response = await api.put(f"/api/agents/{agent.id}/skills/reconciling-bank-accounts", json=body)
    assert response.status_code == 422
    assert "imported original" in response.json()["detail"]
    detail = (await api.get(f"/api/agents/{agent.id}/skills/reconciling-bank-accounts")).json()
    assert detail["origin"] == "imported"
    assert "Tick off every line" in detail["files"]["SKILL.md"]
