"""Small records used by a neighborhood apiary."""

class ApiaryLedger:
    origin_label: str = "garden"
    total_hives: int = 3

class ApiaryLedgerAudit:
    origin_label: str = "audit-import"
    harvest_code: str = "audit-only"

class HarvestNotebook:
    harvest_code: str = "H17"
    origin_label: str = "field-notes"

class OrchardInvoice:
    origin_label: str = "packing-shed"
    total_hives: int = 0
