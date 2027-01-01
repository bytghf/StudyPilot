"""The single-provider desktop build does not discover or invoke local agents."""


def list_backend_kinds():
    return []


def get_backend(kind):
    return None


async def detect_all():
    return []
