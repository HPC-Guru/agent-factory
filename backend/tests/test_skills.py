"""Agent Skills: naming/description rules, SKILL.md rendering, packaging, generation and the API."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, datetime

import httpx
import pytest
import yaml

from agent_factory.db.models import Agent
from agent_factory.knowledge.store import KnowledgeHit
from agent_factory.schemas.persona import Citation, KnowledgeClaim, PersonaContent, SourceType
from agent_factory.schemas.skills import (
    DESCRIPTION_MAX,
    NAME_MAX,
    SkillContent,
    SkillDraft,
    SkillRuleError,
    SkillStep,
    fit_description,
    slugify_name,
    validate_description,
    validate_name,
)
from agent_factory.skills.generator import label_evidence, normalise_draft, unique_name
from agent_factory.skills.render import Provenance, render_skill_md, zip_skill, zip_skill_set
from tests.conftest import Harness, educated_agent

# ── Rules ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Reconciling Bank Accounts", "reconciling-bank-accounts"),
        ("  Month-end  close!! ", "month-end-close"),
        ("Claude helper for PDFs", "helper-for-pdfs"),
        ("anthropic-tools", "tools"),
        ("<b>Payroll</b> runs", "payroll-runs"),
        ("Café réconciliation", "cafe-reconciliation"),
        ("", "skill"),
    ],
)
def test_slugify_name_produces_valid_names(raw: str, expected: str) -> None:
    name = slugify_name(raw)
    assert name == expected
    assert validate_name(name) == name


def test_slugify_name_respects_length() -> None:
    name = slugify_name(" ".join(["reconciliation"] * 10))
    assert len(name) <= 64
    assert not name.endswith("-")
    validate_name(name)


@pytest.mark.parametrize("bad", ["Upper", "two--hyphens", "-lead", "trail-", "claude-tools", "x" * 65, ""])
def test_validate_name_rejects(bad: str) -> None:
    with pytest.raises(SkillRuleError):
        validate_name(bad)


def test_fit_description_is_short_clean_and_word_bounded() -> None:
    long = "Reconciles <em>bank</em> statements " + "with care and checks " * 30
    text = fit_description(long)
    assert len(text) <= DESCRIPTION_MAX
    assert "<" not in text
    assert text.endswith("…")
    assert validate_description(text) == text
    with pytest.raises(SkillRuleError):
        validate_description("Uses <xml> tags")
    with pytest.raises(SkillRuleError):
        validate_description("   ")


# ── Rendering and packaging ──────────────────────────────────────────────────


def _content(name: str = "reconciling-bank-accounts", agent: str = "Agent Ledger") -> SkillContent:
    return SkillContent(
        name=name,
        title="Reconciling bank accounts",
        description='Reconciles bank statements to the ledger: "monthly". Use when closing a month.',
        task="Reconcile bank accounts",
        role_title="Bookkeeper",
        agent_name=agent,
        tone="Precise",
        when_to_use=["Month-end close"],
        inputs=["Bank statement"],
        steps=[SkillStep(title="Match lines", detail="Match each line.", citation_ids=["S1"])],
        quality_checks=["Totals agree"],
        escalate_when=["Unexplained difference"],
        out_of_scope=["Tax filing"],
        example_request="Reconcile March.",
        example_outcome="All differences explained.",
        knowledge=[],
        sources=[
            {"id": "S1", "url": "https://example.org/r", "title": "Guide", "retrieved_at": datetime.now(UTC)}
        ],
        persona_version=3,
    )


def test_skill_md_has_valid_frontmatter_and_provenance() -> None:
    text = render_skill_md(
        _content(), Provenance(license="Proprietary", publisher="Acme", version=2, created="2026-10-19")
    )
    assert text.startswith("---\n")
    front = yaml.safe_load(text.split("---\n")[1])
    assert front["name"] == "reconciling-bank-accounts"
    assert front["description"].startswith("Reconciles bank statements")
    assert front["license"] == "Proprietary"
    assert front["metadata"]["publisher"] == "Acme"
    assert front["metadata"]["source-agent"] == "Agent Ledger"
    assert front["metadata"]["skill-version"] == "2"
    assert all(isinstance(v, str) for v in front["metadata"].values())
    body = text.split("---\n", 2)[2]
    assert "- [ ] Step 1: Match lines" in body
    assert "[S1]" in body
    assert "references/knowledge.md" in body
    assert len(body.splitlines()) < 500


def test_single_skill_zip_has_the_folder_at_the_root() -> None:
    archive = zipfile.ZipFile(io.BytesIO(zip_skill(_content())))
    names = set(archive.namelist())
    assert names == {
        "reconciling-bank-accounts/SKILL.md",
        "reconciling-bank-accounts/references/knowledge.md",
        "reconciling-bank-accounts/references/sources.md",
    }
    sources = archive.read("reconciling-bank-accounts/references/sources.md").decode()
    assert "https://example.org/r" in sources


def test_skill_set_zip_has_index_and_unique_folders() -> None:
    payload = zip_skill_set(
        [
            (_content(), Provenance()),
            (_content("reconciling-bank-accounts-molar", "Agent Molar"), Provenance()),
        ],
        title="Library",
    )
    archive = zipfile.ZipFile(io.BytesIO(payload))
    names = archive.namelist()
    assert "README.md" in names
    assert {n.split("/")[0] for n in names if n != "README.md"} == {
        "reconciling-bank-accounts",
        "reconciling-bank-accounts-molar",
    }
    readme = archive.read("README.md").decode()
    assert "Claude Code" in readme
    assert "Agent Molar" in readme


# ── Normalisation ────────────────────────────────────────────────────────────


def _persona(source_id: uuid.UUID) -> PersonaContent:
    return PersonaContent.model_validate(
        {
            "name": "Agent Ledger",
            "avatar": {"kind": "monogram", "value": "L", "hue": 172},
            "role_summary": "Bookkeeper",
            "system_prompt": "You are a bookkeeper.",
            "tone": "Precise",
            "out_of_scope": ["Tax advice"],
            "knowledge_summary": [
                KnowledgeClaim(id="K-1", domain="rec", statement="Reconcile monthly.", citation_ids=["S1"])
            ],
            "citations": [
                Citation(
                    id="S1",
                    source_id=source_id,
                    url="https://example.org/a",
                    title="A",
                    source_type=SourceType.WEB,
                    retrieved_at=datetime.now(UTC),
                )
            ],
        }
    )


def _hit(source_id: uuid.UUID, url: str) -> KnowledgeHit:
    return KnowledgeHit(
        chunk_id=uuid.uuid4(),
        source_id=source_id,
        url=url,
        title=url,
        source_type="web",
        domain_key="rec",
        text="Reconcile every account monthly and document differences.",
        score=0.9,
        retrieved_at=datetime.now(UTC),
    )


def test_normalise_keeps_only_real_citations_and_unique_names() -> None:
    cited, uncited = uuid.uuid4(), uuid.uuid4()
    persona = _persona(cited)
    evidence = label_evidence(
        [_hit(cited, "https://example.org/a"), _hit(uncited, "https://example.org/b")], persona
    )
    assert [e.id for e in evidence] == ["S1", "K1"]
    draft = SkillDraft(
        name="Reconciling bank accounts",
        title="Reconciling bank accounts",
        description="Reconciles accounts. <script>x</script> Use when closing the month.",
        steps=[
            SkillStep(title="Match", detail="Match lines.", citation_ids=["S1", "S999", "K1"]),
            SkillStep(title="", detail=""),
        ],
    )
    taken = {"reconciling-bank-accounts"}
    skill = normalise_draft(
        draft,
        task="Reconcile bank accounts",
        evidence=evidence,
        persona=persona,
        role_title="Bookkeeper",
        agent_name="Agent Ledger",
        persona_version=2,
        taken=taken,
        suffix="ledger",
    )
    assert skill.name == "reconciling-bank-accounts-ledger"
    assert skill.name in taken
    assert len(skill.steps) == 1
    assert skill.steps[0].citation_ids == ["S1", "K1"]
    assert {s.id for s in skill.sources} == {"S1", "K1"}
    assert "<" not in skill.description
    assert skill.knowledge[0].statement == "Reconcile monthly."
    assert "Tax advice" in skill.out_of_scope
    assert unique_name("x", {"x", "x-ledger"}, suffix="ledger") == "x-ledger-2"


# ── Generation through the engine + HTTP API ─────────────────────────────────


async def _login(api: httpx.AsyncClient) -> None:
    response = await api.post(
        "/api/auth/login", json={"email": "owner@example.com", "password": "correct horse battery staple"}
    )
    assert response.status_code == 200, response.text


async def test_initial_education_queues_skill_generation(harness: Harness) -> None:
    agent_id = await educated_agent(harness)
    assert ("generate_skills", (str(agent_id), "factory")) in harness.queue.jobs


async def test_generate_edit_rollback_download_and_retire(harness: Harness, api: httpx.AsyncClient) -> None:
    agent_id = await educated_agent(harness, name="Agent Ledger")
    await harness.engine.generate_skills(str(agent_id), "factory")
    await _login(api)

    skills = (await api.get(f"/api/agents/{agent_id}/skills")).json()
    assert skills, "skills were generated"
    names = {s["name"] for s in skills}
    for name in names:
        validate_name(name)
    first = skills[0]
    assert first["version"] == 1
    assert first["agent_name"] == "Agent Ledger"
    assert len(first["description"]) <= DESCRIPTION_MAX

    detail = (await api.get(f"/api/agents/{agent_id}/skills/{first['name']}")).json()
    assert set(detail["files"]) == {"SKILL.md", "references/knowledge.md", "references/sources.md"}
    assert detail["license"] == "Proprietary"
    front = yaml.safe_load(detail["files"]["SKILL.md"].split("---\n")[1])
    assert front["name"] == first["name"]
    assert front["metadata"]["source-agent"] == "Agent Ledger"
    assert all(
        c in {s["id"] for s in detail["content"]["sources"]}
        for st in detail["content"]["steps"]
        for c in st["citation_ids"]
    )

    edit = {
        **{
            k: detail["content"][k]
            for k in (
                "title",
                "when_to_use",
                "inputs",
                "steps",
                "quality_checks",
                "escalate_when",
                "out_of_scope",
                "example_request",
                "example_outcome",
            )
        },
        "description": "Reconciles bank and card statements at month end. Use when closing the books.",
        "change_note": "Sharper trigger words",
    }
    updated = await api.put(f"/api/agents/{agent_id}/skills/{first['name']}", json=edit)
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    bad = await api.put(
        f"/api/agents/{agent_id}/skills/{first['name']}", json={**edit, "description": "Has <xml> tags"}
    )
    assert bad.status_code == 422

    restored = await api.post(f"/api/agents/{agent_id}/skills/{first['name']}/rollback", json={"version": 1})
    assert restored.json()["version"] == 3
    assert restored.json()["description"] == first["description"]
    v2 = (await api.get(f"/api/agents/{agent_id}/skills/{first['name']}/versions/2")).json()
    assert v2["change_note"] == "Sharper trigger words"

    single = await api.get(f"/api/agents/{agent_id}/skills/{first['name']}/download")
    assert single.headers["content-type"] == "application/zip"
    assert f"{first['name']}/SKILL.md" in zipfile.ZipFile(io.BytesIO(single.content)).namelist()
    everything = await api.get(f"/api/agents/{agent_id}/skills/download")
    assert {n.split("/")[0] for n in zipfile.ZipFile(io.BytesIO(everything.content)).namelist()} >= names

    assert (await api.delete(f"/api/agents/{agent_id}/skills/{first['name']}")).status_code == 204
    remaining = {s["name"] for s in (await api.get(f"/api/agents/{agent_id}/skills")).json()}
    assert first["name"] not in remaining
    assert (await api.get(f"/api/agents/{agent_id}/skills/{first['name']}")).status_code == 404

    audit = {e["action"] for e in (await api.get("/api/audit")).json()}
    assert {
        "skills.generated",
        "skill.updated",
        "skill.rolled_back",
        "skill.retired",
        "skills.exported",
    } <= audit


async def test_library_spans_agents_with_unique_names(harness: Harness, api: httpx.AsyncClient) -> None:
    first = await educated_agent(harness, name="Agent Ledger")
    second = await educated_agent(harness, name="Agent Molar")
    await harness.engine.generate_skills(str(first), "factory")
    await harness.engine.generate_skills(str(second), "factory")
    await _login(api)

    library = (await api.get("/api/skills")).json()
    assert {s["agent_name"] for s in library} == {"Agent Ledger", "Agent Molar"}
    names = [s["name"] for s in library]
    assert len(names) == len(set(names)), "names are unique across the library"
    hits = (await api.get("/api/skills", params={"q": "molar"})).json()
    assert hits
    assert all(h["agent_name"] == "Agent Molar" for h in hits)

    archive = zipfile.ZipFile(io.BytesIO((await api.get("/api/skills/download")).content))
    folders = {n.split("/")[0] for n in archive.namelist() if n != "README.md"}
    assert folders == set(names)


async def test_generation_requires_an_educated_agent(harness: Harness, api: httpx.AsyncClient) -> None:
    async with harness.infra.sessions() as session:
        agent = Agent(owner_id=harness.owner.id, name="Agent Z", job_description="x" * 50, persona_version=0)
        session.add(agent)
        await session.commit()
        agent_id = agent.id
    await _login(api)
    response = await api.post(f"/api/agents/{agent_id}/skills/generate")
    assert response.status_code == 409


def test_unique_name_terminates_for_names_at_the_length_limit() -> None:
    base = slugify_name(" ".join(["preparing"] * 8))[:NAME_MAX].rstrip("-")
    taken = {base}
    names = []
    for _ in range(5):
        name = unique_name(base, taken, suffix="seeded-7kw61")
        assert name not in taken
        assert len(name) <= NAME_MAX
        validate_name(name)
        taken.add(name)
        names.append(name)
    assert names[0].endswith("-seeded-7kw61")
    assert names[1].endswith("-seeded-7kw61-2")
    assert unique_name("x", {"x"}, suffix="abcdefghijklmno-p") == "x-abcdefghijklmno"
