"""云端解析只读取已核准的同一份快照，禁止校验后另开原路径。"""

from contextlib import contextmanager
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from deeptutor.services.material_access import Material, material_scope, require_access


def _source(path: Path, digest: str) -> Material:
    for raw in path.parents:
        if raw.name == "raw":
            kb = raw.parent
            if kb.name.startswith(".upload-"):
                kb = kb.parent
            return Material.version(path.relative_to(raw).as_posix(), digest, kb=kb.name)
    return Material.version(path.name, digest)


@contextmanager
def verified_file(path: Path, endpoint: str, model: str):
    # 原件可能在等待上传时被替换。分块复制到请求私有目录，避免将大文件整体载入内存。
    with TemporaryDirectory(prefix="sp-parse-") as folder:
        snapshot = Path(folder) / path.name
        digest = hashlib.sha256()
        with path.open("rb") as source, snapshot.open("xb") as target:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
                target.write(chunk)
        with material_scope([_source(path, digest.hexdigest())], purpose="parse"):
            require_access(endpoint, model, "parse", require_source=True)
            yield snapshot
