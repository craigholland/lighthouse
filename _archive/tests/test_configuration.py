"""Exercise the offline TOML boundary using only synthetic data."""

from hashlib import sha256
from pathlib import Path, PureWindowsPath

import pytest

from lighthouse.configuration import (
    ConfigurationError,
    load_configuration,
    profile_fingerprint,
)

ROOT = Path(__file__).resolve().parents[1]
SERVICE = (ROOT / "config/examples/service.toml").read_text(encoding="utf-8")
ALPHA = (ROOT / "profiles/examples/alpha.toml").read_text(encoding="utf-8")
BETA = (ROOT / "profiles/examples/beta.toml").read_text(encoding="utf-8")


def save(directory: Path, name: str, data: str) -> Path:
    path = directory / name
    path.write_text(data, encoding="utf-8")
    return path


def test_examples_share_one_configuration_boundary() -> None:
    result = load_configuration(
        ROOT / "config/examples/service.toml",
        (ROOT / "profiles/examples/alpha.toml", ROOT / "profiles/examples/beta.toml"),
    )
    assert result.service.max_active_work == 1
    assert result.service.independent_review and result.service.human_merge
    alpha, beta = result.projects
    assert (alpha.project, beta.project) == ("alpha", "beta")
    assert alpha.repository == "example-org/alpha"
    assert alpha.adapter == "github"
    assert alpha.integration == "development" and beta.release == "main"
    assert (alpha.actors.owner, alpha.actors.lead, alpha.actors.implementer) == (101, 102, 103)
    assert beta.labels.normal == "lighthouse:priority:normal"
    assert alpha.implementation_workspace == PureWindowsPath("X:/synthetic/alpha/implementation")
    assert alpha.credential_ref == "ref:alpha-scm"
    assert alpha.verification.commands == ("python -m pytest -q tests",)
    assert "ref:alpha" not in repr(alpha) and "synthetic" not in repr(result)


@pytest.mark.parametrize(("before", "after"), [
    ("version = 1", "version = 2"),
    ("version = 1", "version = true"),
    ("active = false", "active = true"),
    ("active = false", 'extra = "private-diagnostic-sentinel"'),
    ('adapter = "github"', 'adapter = "other"'),
    ("lead = 102", "lead = 101"),
    ("lead = 102", "lead = true"),
    ('ref:alpha-scm', 'private-diagnostic-sentinel'),
    ('commands = ["python -m pytest -q tests"]', "commands = []"),
    ('commands = ["python -m pytest -q tests"]', ""),
    ('directory = "."', 'directory = "../outside"'),
    ("X:/synthetic/alpha/review", "x:/Synthetic/ALPHA/temp/../implementation"),
    ("X:/synthetic/alpha/review", "x:/synthetic/alpha/implementation/nested"),
    ("X:/synthetic/alpha/review", "X:synthetic/alpha/review"),
    ("X:/synthetic/alpha/review", "X:/synthetic/alpha/review."),
])
def test_invalid_profile_never_echoes_values(tmp_path: Path, before: str, after: str) -> None:
    service = save(tmp_path, "service", SERVICE)
    profile = save(tmp_path, "project", ALPHA.replace(before, after))
    with pytest.raises(ConfigurationError) as failure:
        load_configuration(service, (profile,))
    assert "private-diagnostic-sentinel" not in str(failure.value)
    assert str(tmp_path) not in str(failure.value)


@pytest.mark.parametrize("change", (
    "max_active_work = 2", "max_active_work = true", "independent_review = false",
    "human_merge = false", "automatic_merge = true",
))
def test_unapproved_service_policy_is_rejected(tmp_path: Path, change: str) -> None:
    key = change.split(" ", 1)[0]
    body = chr(10).join(line for line in SERVICE.splitlines() if not line.startswith(key + " "))
    service = save(tmp_path, "service", body + chr(10) + change)
    with pytest.raises(ConfigurationError):
        load_configuration(service, ())


@pytest.mark.parametrize(("before", "after"), [
    ('project = "beta"', 'project = "alpha"'),
    ("example-org/beta", "Example-Org/ALPHA"),
    ("X:/synthetic/beta/review", "x:/synthetic/alpha/implementation/sub"),
])
def test_duplicate_or_overlapping_registration(tmp_path: Path, before: str, after: str) -> None:
    service = save(tmp_path, "service", SERVICE)
    alpha = save(tmp_path, "alpha", ALPHA)
    beta = save(tmp_path, "beta", BETA.replace(before, after))
    with pytest.raises(ConfigurationError):
        load_configuration(service, (alpha, beta))


def test_toml_and_file_errors_do_not_disclose_context(tmp_path: Path) -> None:
    bad = save(tmp_path, "private-diagnostic-sentinel", '[private-diagnostic-sentinel')
    for candidate in (bad, tmp_path / "missing-private-diagnostic-sentinel"):
        with pytest.raises(ConfigurationError, match=r"^Unable to read versioned TOML[.]$"):
            load_configuration(candidate, ())


def test_commands_remain_data_and_workspaces_are_not_created(tmp_path: Path) -> None:
    service = save(tmp_path, "service", "version = 1")
    command = "echo inert-not-executed > marker"
    profile = save(tmp_path, "project", ALPHA.replace("python -m pytest -q tests", command))
    result = load_configuration(service, (profile,))
    assert result.projects[0].verification.commands == (command,)
    assert not (tmp_path / "marker").exists()


def test_custom_label_and_branch_mappings(tmp_path: Path) -> None:
    service = save(tmp_path, "service", SERVICE)
    extra = chr(10).join(("", "[labels]", 'ready = "sample:ready"', "[branches]", 'integration = "next"'))
    result = load_configuration(service, (save(tmp_path, "project", ALPHA + extra),))
    profile = result.projects[0]
    assert profile.labels.ready == "sample:ready" and profile.labels.blocked == "lighthouse:blocked"
    assert profile.integration == "next" and profile.release == "main"


def test_legacy_golden_identity_is_unchanged() -> None:
    result = load_configuration(ROOT / "config/examples/service.toml",
                                (ROOT / "profiles/examples/alpha.toml", ROOT / "profiles/examples/beta.toml"))
    assert [profile_fingerprint(result.service, profile) for profile in result.projects] == [
        "d80f137cb83fa6cefdc1b8019236bf6fb28e48129174d17382fd6bdb4d9b93bb",
        "dac9f9cb74d627499880c2f1f868d59cefe3479c5a21310c98827bef844fdd66",
    ]


def test_split_registration_keeps_portable_policy_and_local_isolation(tmp_path: Path) -> None:
    service = save(tmp_path, "service", SERVICE)
    selected = {}
    files = []
    for project, actor in (("demo-a", 100), ("demo-b", 200)):
        portable = f"""
version = 1
project = "{project}"
repository = "example-org/{project}"
adapter = "github"
[actors]
owner = {actor + 1}
lead = {actor + 2}
implementer = {actor + 3}
[verification]
directory = "."
commands = ["inert-check"]
""".encode()
        selected[project] = portable
        binding = f"""
version = 2
project = "{project}"
repository = "example-org/{project}"
credential_ref = "ref:{project}"
[workspaces]
implementation = "X:/fixture/{project}/writer"
review = "X:/fixture/{project}/review"
[definition]
commit = "{'a' * 40}"
sha256 = "{sha256(portable).hexdigest()}"
"""
        files.append(save(tmp_path, project, binding))

    def read(binding):
        return selected[binding.project]

    result = load_configuration(service, files, definition=read)
    assert tuple(profile.project for profile in result.projects) == ("demo-a", "demo-b")
    assert result.projects[1].actors.lead == 202 and result.projects[1].verification.commands == ("inert-check",)
    own = files[0]
    original = own.read_text(encoding="utf-8")
    prior = profile_fingerprint(result.service, result.projects[0])
    own.write_text("# cosmetic later\n" + original, encoding="utf-8")
    assert profile_fingerprint(result.service, load_configuration(service, (own,), definition=read).projects[0]) == prior
    own.write_text(original.replace("X:/fixture", "Y:/fixture").replace("ref:demo-a", "ref:other"), encoding="utf-8")
    assert profile_fingerprint(result.service, load_configuration(service, (own,), definition=read).projects[0]) != prior
    own.write_text(original.replace("demo-a/review", "demo-b/writer"), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="overlap"):
        load_configuration(service, files, definition=read)
    for invalid in (original.replace("[workspaces]", "active = true\n[workspaces]"),
                    original.replace("[workspaces]", 'adapter = "github"\n[workspaces]'),
                    original.replace("example-org/demo-a", "example-org/wrong"),
                    original.replace("a" * 40, "main")):
        own.write_text(invalid, encoding="utf-8")
        with pytest.raises(ConfigurationError):
            load_configuration(service, (own,), definition=read)
    own.write_text(original, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Duplicate"):
        load_configuration(service, (own, own), definition=read)
    for bad in (b"\xff", b"binary\0", selected["demo-a"] + b"\n[workspaces]\n", selected["demo-a"] * 1000):
        own.write_text(original.replace(sha256(selected["demo-a"]).hexdigest(), sha256(bad).hexdigest()), encoding="utf-8")
        with pytest.raises(ConfigurationError):
            load_configuration(service, (own,), definition=lambda _: bad)
