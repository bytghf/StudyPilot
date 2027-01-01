"""Keep replacement files private until their new LlamaIndex snapshot is verified."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
from stat import FILE_ATTRIBUTE_REPARSE_POINT
import tempfile


class UploadPathConflict(ValueError):
    """上传路径与本机已有文件或目录的实际拼写不一致。"""


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy_exclusive(source: Path, target: Path) -> None:
    try:
        os.link(source, target)
    except FileExistsError:
        raise
    except OSError:
        with source.open("rb") as src, target.open("xb") as dest:
            try:
                shutil.copyfileobj(src, dest)
            except BaseException:
                dest.close()
                target.unlink(missing_ok=True)
                raise


class UploadSnapshot:
    """Per-request staging area on the same filesystem as raw/."""

    def __init__(self, raw: Path) -> None:
        self.raw = raw.resolve()
        self.temp = Path(tempfile.mkdtemp(prefix=".upload-", dir=self.raw.parent))
        self.incoming = self.temp / "raw"
        self.incoming.mkdir()
        self.expected: dict[Path, str | None] = {}
        self.duplicates: list[dict[str, str]] = []
        self._retry_unverified = False
        self.keep_backup = False
        self.previous_signature: str | None = None
        self.retained_signature: str | None = None

    def verify_rejected_replacement(self) -> bool:
        """仅限尚未开始切换且旧原件、已发布索引和页目录仍一致的 PDF 更新。"""
        from deeptutor.services.rag.index_versioning import list_kb_versions
        from deeptutor.services.rag.pipelines.llamaindex.exercise_lookup import _scoped_pages
        from deeptutor.services.rag.source_pages import CATALOG_FILENAME

        self.retained_signature = None
        if not self.previous_signature or self.keep_backup or (self.temp / ".recovery.json").exists():
            return False
        root = self.raw.parent
        try:
            version = next((v for v in list_kb_versions(root)
                            if v.get("ready") and v.get("signature") == self.previous_signature), None)
            if not version or version.get("provider") not in (None, "", "llamaindex"):
                return False
            catalog = Path(version["storage_path"]) / CATALOG_FILENAME
            if not catalog.resolve(strict=True).is_relative_to(root):
                return False
            rows = json.loads(catalog.read_bytes())
            verified = False
            for path, digest in self.expected.items():
                if digest is None:
                    if path.exists():
                        return False
                    continue
                if path.resolve(strict=True) != path or path.suffix.lower() != ".pdf":
                    return False
                pages = _scoped_pages(path, path.relative_to(self.raw).as_posix(), rows)
                if not any(r.get("page_status") == "searchable" and r["source_digest"] == digest
                           for r in pages.values()):
                    return False
                verified = True
            if verified:
                self.retained_signature = self.previous_signature
            return verified
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError):
            return False

    def close(self) -> None:
        if not self.keep_backup:
            shutil.rmtree(self.temp, ignore_errors=True)

    def _published_pdfs(self, wanted: set[str]) -> dict[str, str]:
        """初建库可能没有增量摘要表。只认可当前版本中能核对到可检索原页的 PDF。"""
        from deeptutor.services.rag.index_versioning import list_kb_versions
        from deeptutor.services.rag.pipelines.llamaindex.exercise_lookup import _scoped_pages
        from deeptutor.services.rag.source_pages import CATALOG_FILENAME

        root = self.raw.parent
        result = {}
        try:
            version = next((v for v in list_kb_versions(root)
                            if v.get("ready") and v.get("signature") == self.previous_signature), None)
            if not version or version.get("provider") not in (None, "", "llamaindex"):
                return {}
            catalog = Path(version["storage_path"]) / CATALOG_FILENAME
            if not catalog.resolve(strict=True).is_relative_to(root):
                return {}
            data = json.loads(catalog.read_bytes())
            # 先分组再逐原件核验，批量导入不为每个文件重复扫描整库目录。
            grouped: dict[str, list[dict]] = {}
            for row in data["pages"]:
                key = row.get("document_key")
                if isinstance(key, str):
                    grouped.setdefault(key, []).append(row)
            for key, rows in grouped.items():
                digest = rows[0].get("source_digest")
                if digest not in wanted:
                    continue
                if not self._safe_key(key) or not key.lower().endswith(".pdf"):
                    continue
                path = self.raw / key
                if path.resolve() != path or not path.is_file():
                    continue
                pages = _scoped_pages(path, key, {**data, "pages": rows})
                if any(page.get("page_status") == "searchable" for page in pages.values()):
                    result[key] = digest
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError):
            return {}
        return result

    @staticmethod
    def _safe_key(key: str) -> bool:
        rel = Path(key)
        return not rel.anchor and ".." not in rel.parts and rel.as_posix() == key and ":" not in key

    def _unique_targets(
        self, targets: dict[Path, Path], trust_index: bool
    ) -> dict[Path, Path]:
        """先核对成功入库的原件，再去掉同批副本。绝不根据 raw 目录的存在跳过重试。"""
        incoming = {target: _digest(src) for target, src in targets.items()}
        wanted = set(incoming.values())
        records = {}
        try:
            metadata = json.loads((self.raw.parent / "metadata.json").read_bytes())
            if isinstance(metadata.get("file_hashes"), dict):
                records = metadata["file_hashes"]
        except (AttributeError, ValueError, OSError):
            pass
        matches = {k: v for k, v in records.items() if isinstance(v, str) and v in wanted}
        verified = {}
        if trust_index:
            if self.previous_signature:
                verified = self._published_pdfs(wanted)
            for key, digest in matches.items():
                if self.previous_signature and key.lower().endswith(".pdf"):
                    continue
                if not self._safe_key(key):
                    continue
                prior = self.raw / key
                try:
                    if prior.resolve() == prior and prior.is_file() and _digest(prior) == digest:
                        verified[key] = digest
                except (OSError, RuntimeError):
                    continue
        # 同一批会替换的旧内容不能充当保留副本。
        known = {
            digest: key for key, digest in verified.items()
            if incoming.get(self.raw / key, digest) == digest
        }
        # 摘要表命中而原件无法核对时，避免后台仅凭旧摘要再次跳过。
        self._retry_unverified = bool(set(matches.values()) - known.keys())

        # 同批有更新和异名的新副本时优先更新已有路径，原有路径之间维持提交顺序。
        keep: set[Path] = set()
        for target in sorted(targets, key=lambda path: not path.exists()):
            key = target.relative_to(self.raw).as_posix()
            digest = incoming[target]
            if digest in known:
                self.duplicates.append({"path": key, "duplicate_of": known[digest]})
            else:
                known[digest] = key
                keep.add(target)
        return {target: src for target, src in targets.items() if target in keep}

    def prepare(self, paths: list[str], *, trust_index: bool = True) -> list[str]:
        targets: dict[Path, Path] = {}
        for path in paths:
            src = Path(path).resolve()
            rel = src.relative_to(self.incoming)
            target = self.raw / rel
            if target.resolve() != target or target in targets:
                raise ValueError("Invalid or duplicate upload destination")
            targets[target] = src
        targets = self._unique_targets(targets, trust_index)
        # 索引用精确路径作为来源键。Windows 上 Path 相等仍可能对应两种拼写。
        # 完全重复的内容已经跳过。写入前核对全部保留项，包含现有父目录。
        for target in targets:
            actual = target.resolve()
            if actual != target:
                raise ValueError("Invalid upload destination")
            if str(actual) != str(target):
                key = actual.relative_to(self.raw).as_posix()
                raise UploadPathConflict(
                    f"上传路径与已有文件或文件夹的大小写不一致，请使用「{key}」或重命名后再上传。"
                )
        # A batch that touches an existing path must not expose any replacement
        # while the loader is parsing. New-only uploads keep the original API.
        if self._retry_unverified or any(target.exists() for target in targets):
            self.expected = {t: _digest(t) if t.exists() else None for t in targets}
        else:
            for target, src in targets.items():
                target.parent.mkdir(parents=True, exist_ok=True)
                # Exclusive creation, never overwrite a simultaneous upload.
                _copy_exclusive(src, target)
        return [str(t) for t in targets]

    def staged(self, target: Path) -> Path:
        return self.incoming / target.resolve().relative_to(self.raw)

    def remap(self, documents: list) -> None:
        for doc in documents:
            meta = doc.metadata
            if not meta.get("file_path"):
                continue
            rel = Path(meta["file_path"]).resolve().relative_to(self.incoming)
            meta["file_path"] = str(self.raw / rel)

    def publish_coverage(self, documents: list) -> None:
        from deeptutor.services.rag.visual_assets import VisualAssetStore

        source = VisualAssetStore(self.temp).root / "coverage"
        if not source.is_dir():
            return
        dest = VisualAssetStore(self.raw.parent).root / "coverage"
        if not dest.resolve().is_relative_to(self.raw.parent):
            raise OSError("Invalid coverage directory")
        for doc in documents:
            key = doc.metadata.get("document_key")
            if key:
                name = hashlib.sha256(key.encode()).hexdigest() + ".json"
                if (source / name).is_file():
                    dest.mkdir(parents=True, exist_ok=True)
                    os.replace(source / name, dest / name)

    def prepare_commit(self, documents: list) -> dict[Path, Path | None]:
        """Hash files and prepare backups in a worker, before the short switch."""
        paths = {Path(d.metadata["file_path"]).resolve() for d in documents
                 if d.metadata.get("file_path")}
        if not paths or not paths.issubset(self.expected):
            raise ValueError("Index receipts do not match staged upload")
        backup: dict[Path, Path | None] = {}
        for dest in paths:
            dest.parent.mkdir(parents=True, exist_ok=True)
            incoming = self.staged(dest)
            if dest.resolve() != dest or not incoming.is_file():
                raise ValueError("Source changed during upload")
            old = self.expected[dest]
            if old is None:
                if dest.exists():
                    raise ValueError("Source appeared during upload")
                backup[dest] = None
            else:
                previous = self.temp / "previous" / dest.relative_to(self.raw)
                previous.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(dest, previous)
                except OSError:
                    shutil.copy2(dest, previous)
                if _digest(previous) != old:
                    raise ValueError("Source changed during upload")
                backup[dest] = previous
        # 在首次切换原件前留下一份可核验的清单。正常结束由 close 清理。
        from deeptutor.services.file_io import atomic_write_json

        atomic_write_json(self.temp / ".recovery.json", {
            "schema": 1,
            "staging": self.temp.name,
            "files": [
                {"key": dest.relative_to(self.raw).as_posix(),
                 "previous": self.expected[dest], "incoming": _digest(self.staged(dest))}
                for dest in backup
            ],
        })
        return backup

    @contextmanager
    def commit(self, backup: dict[Path, Path | None]):
        """Switch only files with indexed receipts. Roll back failed publication."""
        switched: list[Path] = []
        try:
            for dest, previous in backup.items():
                if previous is None:
                    _copy_exclusive(self.staged(dest), dest)
                else:
                    if not dest.exists() or dest.stat().st_mtime_ns != previous.stat().st_mtime_ns:
                        raise ValueError("Source changed during publication")
                    os.replace(self.staged(dest), dest)
                switched.append(dest)
            yield
        except BaseException:
            self.keep_backup = True
            for dest in reversed(switched):
                if backup[dest] is None:
                    dest.unlink(missing_ok=True)
                else:
                    os.replace(backup[dest], dest)
            self.keep_backup = False
            raise


_pending: ContextVar[UploadSnapshot | None] = ContextVar("pending_kb_upload", default=None)


def current_upload(kb_dir: Path) -> UploadSnapshot | None:
    batch = _pending.get()
    if batch is not None and batch.expected and batch.raw.parent == kb_dir.resolve():
        return batch
    return None


async def process_staged_upload(handler, batch: UploadSnapshot, **kwargs):
    token = _pending.set(batch)
    try:
        return await handler(**kwargs)
    finally:
        _pending.reset(token)
        batch.close()



def _redirected(path: Path) -> bool:
    return path.exists() and bool(
        getattr(path.lstat(), "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT
    )


def archive_interrupted_uploads(kb_dir: Path, documents: list) -> int:
    """重建成功且新原件已核验后归档中断的替换批次。未知目录、散失或改动的文件原样保留。"""
    root = kb_dir.resolve()
    archive = root / ".recovery"
    if archive.is_symlink() or archive.resolve() != archive or _redirected(archive):
        return 0
    indexed = {
        (doc.metadata.get("document_key"), doc.metadata.get("source_digest"))
        for doc in documents
    }
    count = 0
    for folder in root.glob(".upload-*"):
        manifest = folder / ".recovery.json"
        if (folder.is_symlink() or _redirected(folder) or not manifest.is_file()
                or manifest.resolve() != manifest or manifest.is_symlink()):
            continue
        try:
            saved = json.loads(manifest.read_bytes())
            if saved.get("schema") != 1 or saved.get("staging") != folder.name or not saved["files"]:
                continue
            for entry in saved["files"]:
                key = entry["key"]
                previous = entry["previous"]
                if (key, entry["incoming"]) not in indexed:
                    break
                target = root / "raw" / key
                if (not target.is_relative_to(root / "raw") or target.resolve() != target
                        or target.is_symlink() or _digest(target) != entry["incoming"]):
                    break
                if previous is not None:
                    backup = folder / "previous" / key
                    if backup.resolve() != backup or backup.is_symlink() or _digest(backup) != previous:
                        break
            else:
                # 仅移动本程序有清单、内容校验一致的整批备份。无定时删除或覆盖。
                archive.mkdir(exist_ok=True)
                destination = archive / folder.name.removeprefix(".")
                if not destination.exists() and not destination.is_symlink():
                    folder.rename(destination)
                    count += 1
        except (AttributeError, OSError, ValueError, RuntimeError, TypeError, KeyError):
            logging.getLogger(__name__).warning("上传恢复目录无法核验，已原样保留。")
    return count
