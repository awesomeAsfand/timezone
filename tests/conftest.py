import io

import pytest
from django.core.cache import cache
from django.core.management import call_command


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """Load the 150-city sample and the data tables once for the whole test run."""
    with django_db_blocker.unblock():
        call_command("import_data", sample=True, stdout=io.StringIO())


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()
