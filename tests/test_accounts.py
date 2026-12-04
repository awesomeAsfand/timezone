import pytest
from django.contrib.auth import get_user_model

from accounts.models import User


def test_custom_user_model_is_active():
    assert get_user_model() is User


@pytest.mark.django_db
def test_create_user():
    user = User.objects.create_user(username="asfand", password="a-long-password-123")

    assert user.check_password("a-long-password-123")
    assert not user.is_staff
