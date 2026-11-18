"""Museum-crate survey decisions."""

def stamp_survey(crate):
    if crate["survey_ok"] is True:
        crate["dispatch_ready"] = True

def describe_dispatch_readiness(crate):
    return {"dispatch_ready": crate.get("dispatch_ready", False)}
