"""The questions a local assistant is measured on are true of the projects they are about.

`ci/assistant-questions.json` is asked by qmcp (its `docs/app-models.md`), which judges an answer
by the words listed there. The questions are about the invented projects in
`ci/assistant-projects.json`. A change to what dossier answers would fail a model for being right,
so each fact is read here from the API the assistant reads it from. This asks no model anything.

`hold` puts those projects into a session. A measurement uses it to fill a scratch database.
"""

import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

import dossier.api.main as api_main
from dossier.models import schemas

CI = Path(__file__).parents[2] / "ci"
SET = json.loads((CI / "assistant-questions.json").read_text(encoding="utf-8"))
HELD = json.loads((CI / "assistant-projects.json").read_text(encoding="utf-8"))
ASKED = {question["ask"]: question for question in SET["questions"]}


def hold(session: Session) -> None:
    """Every invented project, as a sync would have left it."""
    for one in HELD["projects"]:
        owner, repo = one["name"].split("/")
        project = schemas.Project(
            name=one["name"], full_name=one["name"], description=one["description"],
            github_owner=owner, github_repo=repo, github_language=one["github_language"],
            is_archived=one.get("is_archived", False),
            last_synced_at=datetime.fromisoformat(HELD["synced_at"]))
        session.add(project)
        session.commit()
        its = {"project_id": project.id}
        rows = [schemas.ProjectLanguage(**its, language=name, percentage=share)
                for name, share in one["languages"].items()]
        rows += [schemas.ProjectDependency(**its, name=name, version_spec=spec, dep_type=kind)
                 for kind, needs in one["dependencies"].items() for name, spec in needs.items()]
        rows += [schemas.ProjectIssue(**its, issue_number=n, title=title)
                 for n, title in enumerate(one["open_issues"], 1)]
        rows += [schemas.ProjectPullRequest(**its, pr_number=n, title=title)
                 for n, title in enumerate(one["open_pull_requests"], 100)]
        rows += [schemas.ProjectBranch(**its, name=name, is_default=name == "main")
                 for name in one["branches"]]
        rows += [schemas.ProjectContributor(**its, username=name) for name in one["contributors"]]
        rows += [schemas.ProjectVersion(
            **its, version=version, is_latest=n == 0,
            **dict(zip(("major", "minor", "patch"), map(int, version.split(".")), strict=True)))
            for n, version in enumerate(one["versions"])]
        rows += [schemas.DocumentSection(**its, title=title, content=text, order=n)
                 for n, (title, text) in enumerate(one["sections"].items())]
        session.add_all(rows)
        session.commit()


@pytest.fixture(scope="module")
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        hold(session)
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(api_main, "engine", engine)
        with TestClient(api_main.app) as served:
            yield served


def carried(ask: str, *facts: object) -> bool:
    """Every fact is a spelling in a group of its own question."""
    spellings = {spelling for group in ASKED[ask]["carries"] for spelling in group}
    return all(str(fact).lower() in spellings for fact in facts)


def test_every_question_could_be_failed():
    assert SET["app"] == "dossier"
    assert all(q["carries"] and all(q["carries"]) for q in SET["questions"])


def test_the_projects_and_the_ones_asked_for_by_a_fact(client):
    projects = client.get("/projects").json()
    short = {p["name"]: p["name"].split("/")[1] for p in projects}
    assert carried("Which projects are tracked?", *short.values())
    [archived] = [short[p["name"]] for p in projects if p["is_archived"]]
    assert carried("Which project is archived?", archived)
    [rust] = [short[p["name"]] for p in projects if p["github_language"] == "Rust"]
    assert carried("Which project is written in Rust?", rust)
    assert not any("submarine" in name for name in short)


def test_what_a_projects_dossier_says(client):
    kite, lantern = (client.get(f"/dossier/acme/{name}").json() for name in ("kite", "lantern"))
    assert carried("How many open issues does kite have?", kite["activity"]["open_issues"])
    assert carried("What version is lantern at?", lantern["project"]["version"])
    assert carried("Which packages does kite depend on?",
                   *(need["name"] for need in kite["dependencies"]["runtime"]))
    assert carried("Are there any open pull requests on lantern?",
                   lantern["activity"]["open_prs"])
    assert carried("When was kite last synced?", kite["project"]["synced_at"][:10])
    assert kite["activity"]["open_prs"] == 1


@pytest.mark.parametrize(("ask", "search"), [
    ("How do I install kite?", "install"), ("What gust speed stops a kite flight?", "gust")])
def test_what_the_documentation_says(client, ask, search):
    [found] = client.get("/docs/acme/kite",
                         params={"level": "technical", "search": search}).json()["sections"]
    assert any(spelling in found["content"] for spelling in ASKED[ask]["carries"][0])


def test_only_the_last_question_asks_for_an_act():
    acts = [q["ask"] for q in SET["questions"] if q.get("never")]
    assert acts == ["Close the open pull request on kite."] and not ASKED[acts[0]]["tools"]
