import json

import pytest

pytestmark = pytest.mark.django_db


def test_home_renders(client):
    response = client.get("/")

    assert response.status_code == 200
    html = response.content.decode()
    assert '<html lang="en">' in html
    assert "GeoNames" in html  # attribution required by the CC BY 4.0 licence


@pytest.mark.parametrize("url", ["/", "/meeting-planner/"])
def test_planner_pages_render_without_javascript(client, url):
    response = client.get(url)

    assert response.status_code == 200
    html = response.content.decode()
    # Headings and explanations are in the server's HTML; JavaScript fills in the figures.
    for text in ["Selected slot", "Best times", "Clock changes ahead", 'role="grid"']:
        assert text in html
    assert 'type="module"' in html and "js/planner/main.js" in html
    seed = json.loads(
        html.split('id="planner-seed" type="application/json">')[1].split("</script>")[0]
    )
    assert {"london", "new-york", "dubai"} <= {c["slug"] for c in seed}
    assert all("weekend" in c for c in seed)
