import pytest


@pytest.fixture(autouse=True)
def _custom(request):
    # La base de données doit être prête avant Home Assistant.
    if "recorder_mock" in request.fixturenames:
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")
