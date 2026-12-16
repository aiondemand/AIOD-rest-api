import pytest

pytest_plugins = ["tests.testutils.default_instances", "tests.testutils.default_sqlalchemy"]


@pytest.fixture(autouse=True)
def reset_submission_rate_limit():
    """The submission rate limit is kept in memory: without a reset, the submissions of one test
    count towards the limit of the same user in later tests."""
    from dependencies.rate_limiter import _submission_timestamps

    _submission_timestamps.clear()


def pytest_generate_tests(metafunc):
    from versioning import Version

    # We want to automatically test endpoints on all supported versions,
    # and allow version-specific tests to be written using a
    # @pytest.mark.versions("vX") marker
    if "client" in metafunc.fixturenames:
        default_versions = (Version.LATEST, Version.V3)
        version_marker = next(
            (m for m in metafunc.definition.own_markers if m.name == "versions"), None
        )
        selected_versions = version_marker.args if version_marker else default_versions

        # If version is set through the command line, only use that for testing.
        versions_to_include = list(Version)
        if cmd_line_versions := metafunc.config.getoption("versions"):
            versions_to_include = [Version(v) for v in cmd_line_versions]
        versions = sorted(set(selected_versions).intersection(set(versions_to_include)))
        metafunc.parametrize("client", versions, indirect=True)


def pytest_addoption(parser):
    parser.addoption(
        "--versions",
        action="append",
        default=[],
        help="list of versions for which to run tests",
    )
