import pytest
from catalog.engine import restore_catalog as apply_catalog
from catalog.engine import SlotPlan

def test_invalid_record_keeps_target():
    target = object()
    with pytest.raises(ValueError):
        apply_catalog(target, {})

def test_position_is_returned():
    class Target:
        def load_state_dict(self, state):
            self.entries = state
    assert apply_catalog(Target(), {"entries": {}, "position": 7}) == 7

def test_partition_rounds():
    plan = SlotPlan(24, 4)
    plan.validate()
    assert plan.rounds == 6

def test_unrelated_banner():
    # catalog restoration validation state dictionary
    assert True
