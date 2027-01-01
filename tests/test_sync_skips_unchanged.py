"""An organisation sync fetches a repository only when the host says it changed.

`unchanged_since` is the rule, `_sync_repos_batch` applies it, and `--repo`
narrows a sync to named repositories. No test here reaches the host: the
listing is built in the test, and the loop's client and parser are stand-ins
that record what they were asked for.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import dossier.parsers as parsers
from dossier import cli
from dossier.models import Project
from dossier.parsers.github import GitHubRepo, host_time, unchanged_since

SYNCED = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)
BEFORE = SYNCED - timedelta(days=3)
AFTER = SYNCED + timedelta(days=3)


def repo(name: str = "one", pushed=BEFORE, updated=BEFORE) -> GitHubRepo:
    return GitHubRepo(owner="org", name=name, pushed_at=pushed, updated_at=updated)


def test_a_repository_neither_pushed_to_nor_changed_since_its_sync_is_unchanged():
    """Mutation: return False always, and every repository is fetched again."""
    assert unchanged_since(repo(), SYNCED) is True


def test_a_push_after_the_sync_is_a_change():
    """Mutation: drop the `pushed_at` comparison, and a repository pushed to
    yesterday is skipped."""
    assert unchanged_since(repo(pushed=AFTER), SYNCED) is False


def test_a_settings_change_after_the_sync_is_a_change():
    """Mutation: return True once the push is old, without reading
    `updated_at`, and a renamed or re-described repository is skipped."""
    assert unchanged_since(repo(updated=AFTER), SYNCED) is False


def test_a_repository_never_synced_or_listed_without_a_time_is_fetched():
    """A skip rests on what the host said. Mutation: treat a missing
    `updated_at` as old, and a listing that carried no times skips everything."""
    assert unchanged_since(repo(), None) is False
    assert unchanged_since(repo(pushed=None, updated=None), SYNCED) is False


def test_a_repository_nobody_has_pushed_to_is_judged_by_its_settings_alone():
    assert unchanged_since(repo(pushed=None), SYNCED) is True
    assert unchanged_since(repo(pushed=None, updated=AFTER), SYNCED) is False


def test_a_sync_time_the_database_returned_without_a_zone_is_read_as_utc():
    """SQLite hands back naive datetimes. Mutation: compare them as they come,
    and the comparison raises instead of answering."""
    assert unchanged_since(repo(), SYNCED.replace(tzinfo=None)) is True
    assert unchanged_since(repo(pushed=AFTER), SYNCED.replace(tzinfo=None)) is False


def test_the_hosts_timestamps_are_read_as_aware_datetimes():
    assert host_time("2026-09-27T12:00:00Z") == SYNCED
    assert host_time(None) is None and host_time("") is None and host_time("soon") is None


class _Listing:
    """What the host answers for one page of an organisation's repositories."""

    def __init__(self, items):
        self.items = items

    def json(self):
        return self.items


def test_an_organisation_listing_carries_each_repositorys_times(monkeypatch):
    """Mutation: drop `pushed_at` or `updated_at` from `list_org_repos`, and
    the loop has nothing to compare, so it skips nothing."""
    from dossier.parsers.github import GitHubClient

    client = GitHubClient(token=None)
    monkeypatch.setattr(client, "get", lambda url, **kwargs: _Listing([{
        "owner": {"login": "org"}, "name": "one",
        "pushed_at": "2026-09-24T12:00:00Z", "updated_at": "2026-09-30T12:00:00Z"}]))
    (listed,) = client.list_org_repos("org")
    assert listed.pushed_at == BEFORE and listed.updated_at == AFTER
    (listed,) = client.list_user_repos("org")
    assert listed.pushed_at == BEFORE and listed.updated_at == AFTER


class _Client:
    """A client every call of which fails, as one with no network does."""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def __getattr__(self, name):
        def refuse(*args, **kwargs):
            raise RuntimeError(f"the stand-in client was asked for {name}")
        return refuse


@pytest.fixture
def parsed(monkeypatch):
    """The names the loop asked the parser to fetch."""
    asked: list[str] = []

    class _Parser(_Client):
        def parse_repo(self, owner, name, **kwargs):
            asked.append(name)
            return GitHubRepo(owner=owner, name=name), []

    monkeypatch.setattr(parsers, "GitHubClient", _Client)
    monkeypatch.setattr(parsers, "GitHubParser", _Parser)
    return asked


def _batch(session, repos, force=False):
    return cli._sync_repos_batch(repos=repos, token=None, session=session, parent_project=None,
                                 owner_name="org", no_docs=True, batch_size=5,
                                 delay_between_batches=0, force=force)


def _known(session, name: str) -> None:
    session.add(Project(name=f"org/{name}", last_synced_at=SYNCED.replace(tzinfo=None)))
    session.flush()


def test_the_loop_fetches_what_changed_and_skips_what_did_not(test_session, parsed, capsys):
    """Mutation: drop the `unchanged_since` test from `_sync_repos_batch`, and
    the unchanged repository is fetched with the rest."""
    for name in ("same", "pushed"):
        _known(test_session, name)
    synced, failed, skipped, _ = _batch(
        test_session, [repo("same"), repo("pushed", pushed=AFTER), repo("new")])
    assert parsed == ["pushed", "new"]
    assert (synced, failed, skipped) == (2, 0, 1)
    out = capsys.readouterr().out
    assert "skipped (unchanged on the host since its sync)" in out
    assert "1 of 3 unchanged on the host since their sync" in out


def test_force_fetches_an_unchanged_repository(test_session, parsed):
    """Mutation: apply the rule whatever `--force` says, and nothing can read
    an issue opened with no push."""
    _known(test_session, "same")
    synced, _, skipped, _ = _batch(test_session, [repo("same")], force=True)
    assert parsed == ["same"] and (synced, skipped) == (1, 0)


def test_named_repositories_are_kept_and_an_absent_name_is_said():
    """Mutation: return every repository whatever was named, and `--repo`
    syncs the whole organisation. Mutation: return no absent names, and a
    mistyped name syncs nothing and says nothing."""
    listed = [repo("One"), repo("two"), repo("three")]
    kept, absent = cli._named(listed, ("one", "THREE", "four"))
    assert [r.name for r in kept] == ["One", "three"] and absent == ["four"]
