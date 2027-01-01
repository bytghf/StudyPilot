"""No discovery of local CLI profiles, model caches or account credentials."""


async def list_backend_options(*, include_account_catalogs=True):
    return []


async def sync_backend_options(kind):
    raise ValueError("External agents are disabled in StudyPilot.")
