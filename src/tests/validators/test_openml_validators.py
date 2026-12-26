import pytest

from database.validators import openml_validators

ERROR_MSG = "An OpenML platform_resource_identifier should be a positive integer."


@pytest.mark.parametrize(
    "identifier,expected_error",
    [
        ("1", None),
        ("123", None),
        ("0", ValueError(ERROR_MSG)),
        ("123\n", ValueError(ERROR_MSG)),
        (" 123 ", ValueError(ERROR_MSG)),
        ("+5", ValueError(ERROR_MSG)),
        ("-5", ValueError(ERROR_MSG)),
        ("1_000", ValueError(ERROR_MSG)),
        ("007", ValueError(ERROR_MSG)),
        ("\u0661\u0662\u0663", ValueError(ERROR_MSG)),
        ("abc", ValueError(ERROR_MSG)),
        ("", ValueError(ERROR_MSG)),
    ],
)
def test_openml_identifier(identifier: str, expected_error: ValueError | None):
    if expected_error is None:
        openml_validators.throw_error_on_invalid_identifier(identifier)
    else:
        with pytest.raises(type(expected_error)) as exception_info:
            openml_validators.throw_error_on_invalid_identifier(identifier)
        assert exception_info.value.args[0] == expected_error.args[0]
