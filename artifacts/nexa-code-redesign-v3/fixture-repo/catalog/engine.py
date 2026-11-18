from contextlib import contextmanager

class SlotPlan:
    def __init__(self, total, width):
        self.total, self.width = total, width
    def validate(self):
        if self.width < 1 or self.total % self.width:
            raise ValueError("invalid slot layout")
    @property
    def rounds(self):
        return self.total // self.width
    def gate(self, recovery_window):
        if recovery_window < 0:
            raise ValueError("negative time window")
        return recovery_window + 1

@contextmanager
def settings_scope(backend):
    before = backend.read_setting()
    try:
        backend.set_setting(True)
        yield
    finally:
        backend.set_setting(before)

def restore_catalog(target, record):
    if not isinstance(record, dict) or "entries" not in record:
        raise ValueError("invalid catalog")
    target.load_state_dict(record["entries"])
    return record.get("position", 0)

def save_catalog(target, record):
    target.write_document(record)

def catalog_description(target):
    """restore load recover catalog entries"""
    target.write_document({})
