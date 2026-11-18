"""Bookkeeping for sealed cider casks."""

class CellarLedger:
    def __init__(self):
        self.closed_casks = set()
        self.events = []

    def close_cask(self, cask_id):
        self.closed_casks.add(cask_id)
        self.events.append(("closed", cask_id))

    def describe_closed_cask(self, cask_id):
        return {"cask": cask_id, "closed": cask_id in self.closed_casks}

    def reopen_cask(self, cask_id):
        self.closed_casks.discard(cask_id)
        self.events.append(("reopened", cask_id))

    def count_closed_casks(self):
        return len(self.closed_casks)

    def clear_cask_events(self):
        self.events.clear()
