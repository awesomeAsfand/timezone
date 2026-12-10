"""Browser tests (make e2e): Playwright's headless Chromium against a live Django server
that serves the 150-city sample from the test database."""

import io
import os

import pytest
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.cache import cache
from django.core.management import call_command
from django.test.testcases import LiveServerThread

# Playwright's sync API keeps an event loop in the main thread; Django refuses database
# calls from such a thread unless told it is safe. Only fixtures here touch the database.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

HERE = os.path.dirname(__file__)


def pytest_collection_modifyitems(items):
    """pytest-django creates the test database only for tests that ask for it. These tests
    reach the data through the live server, so none would ask, and the fixtures below would
    write to the database in DATABASE_URL instead: mark them all."""
    for item in items:
        if str(item.path).startswith(HERE):
            item.add_marker(pytest.mark.django_db)


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        call_command("import_data", sample=True, stdout=io.StringIO())
        call_command("release_wave", no_ping=True, stdout=io.StringIO())
        call_command("hold_pages", stdout=io.StringIO())  # as production does


@pytest.fixture(scope="session")
def server(django_db_setup, django_db_blocker):
    """One live server for the whole run. pytest-django's own live_server empties the
    database after every test, which would remove the sample cities."""
    django_db_blocker.unblock()  # the server thread queries the test database throughout
    thread = LiveServerThread("localhost", StaticFilesHandler, port=0)
    thread.daemon = True
    thread.start()
    thread.is_ready.wait()
    if thread.error:
        raise thread.error
    yield f"http://localhost:{thread.port}"
    thread.terminate()
    django_db_blocker.restore()


@pytest.fixture(scope="session")
def base_url(server):
    return server


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.fixture
def errors(page):
    """JavaScript errors on the page; tests assert it stays empty."""
    found = []
    page.on("pageerror", lambda exc: found.append(str(exc)))
    page.on("console", lambda msg: found.append(msg.text) if msg.type == "error" else None)
    return found
