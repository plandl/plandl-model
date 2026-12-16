import pytest

from plandl_model.generate import make_plan
from plandl_model.judge import Judge


@pytest.fixture(scope="session")
def judge():
    with Judge() as judge:
        yield judge


@pytest.fixture(scope="session")
def plans(judge):
    """The plans of the first 40 seeds that give one."""
    made = [make_plan(f"test-{seed}", judge) for seed in range(40)]
    return [plan for plan in made if plan]
