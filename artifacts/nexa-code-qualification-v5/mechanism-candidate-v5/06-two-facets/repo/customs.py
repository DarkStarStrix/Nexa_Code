"""Museum-crate customs decisions."""

def release_customs_hold(crate):
    if crate["customs_fee_paid"] is True:
        crate["customs_hold"] = False

def describe_customs_hold(crate):
    return {"customs_hold": crate.get("customs_hold", True)}
