import re

MSG = "An OpenML platform_resource_identifier should be a positive integer."
OPENML_ID_PATTERN = re.compile(r"\A[1-9][0-9]*\Z")


def throw_error_on_invalid_identifier(platform_resource_identifier: str):
    """Throw a ValueError on an invalid repository identifier."""
    if not OPENML_ID_PATTERN.match(platform_resource_identifier):
        raise ValueError(MSG)
