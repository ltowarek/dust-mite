"""Fixtures that more than one test module uses."""

import pytest

from tests.car_key import CarKey, make_car_key


@pytest.fixture(scope="session")
def car_key(tmp_path_factory: pytest.TempPathFactory) -> CarKey:
    return make_car_key(tmp_path_factory.mktemp("keys"))
