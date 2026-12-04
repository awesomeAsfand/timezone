import pytest

pytestmark = pytest.mark.django_db


def test_home_renders(client):
    response = client.get("/")

    assert response.status_code == 200
    html = response.content.decode()
    assert '<html lang="en">' in html
    assert "GeoNames" in html  # attribution required by the CC BY 4.0 licence
