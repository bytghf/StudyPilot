"""Pass only OS essentials to installers, web builds and desktop services."""
import os
from pathlib import Path

_SYSTEM = frozenset("""
    ALLUSERSPROFILE APPDATA COMMONPROGRAMFILES COMMONPROGRAMFILES(X86) COMMONPROGRAMW6432
    COMPUTERNAME COMSPEC HOMEDRIVE HOMEPATH LOCALAPPDATA NUMBER_OF_PROCESSORS OS PATH PATHEXT
    PROCESSOR_ARCHITECTURE PROCESSOR_IDENTIFIER PROCESSOR_LEVEL PROCESSOR_REVISION
    PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 PUBLIC SYSTEMDRIVE SYSTEMROOT
    TEMP TMP USERDOMAIN USERNAME USERPROFILE WINDIR
""".split())


def child_environment(runtime, source=None):
    source = os.environ if source is None else source
    env = {k: v for k, v in source.items() if k.upper() in _SYSTEM}
    # No implicit user model profiles, client session, API key, proxy or TLS overrides.
    env.update(
        CODEX_HOME=str(Path(runtime) / "data/disabled-cli"),
        PYTHONNOUSERSITE="1",
        PYTHONUTF8="1",
        NEXT_TELEMETRY_DISABLED="1",
        NEXT_TRACE_UPLOAD_DISABLED="1",
        PIP_CONFIG_FILE=os.devnull,
        NPM_CONFIG_USERCONFIG=os.devnull,
    )
    return env
