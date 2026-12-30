"""Происхождение дерева as-server-src фиксируется в описи пакета.

Находка досье шага 22, пункт 8: исходники API хранилища едут из живого узла, и в
bundle.lock.json был только путь на узле. По такой описи нельзя сказать, что за
проект в снимке и какой upstream-коммит в нём. Проверки держат правило: имя
проекта берётся из README снимка, коммит читается только из git-метаданных, а
чего в снимке нет — названо отсутствующим, но не выдумано.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build-fok-package.ps1"


class TestUpstreamProvenance:
    def text(self) -> str:
        return BUILDER.read_text(encoding="utf-8-sig")

    def test_lock_records_origin_and_top_dirs(self):
        t = self.text()
        assert "as_server_src_origin = 'live-node-snapshot'" in t
        assert "as_server_src_top_dirs = @($asTopDirs)" in t

    def test_project_name_comes_from_readme(self):
        t = self.text()
        idx = t.index("$asUpstreamProject = ''")
        block = t[idx: idx + 600]
        assert "README.md" in block, "имя проекта читается из README снимка"
        assert "TotalCount 1" in block, "берётся первый заголовок, а не весь файл"
        assert "agentsecrets" not in block.lower(), "имя проекта не зашито в код"

    def test_commit_is_read_only_when_git_metadata_present(self):
        t = self.text()
        idx = t.index("if ($asGitRoot) {")
        block = t[idx: t.index("$asUpstreamNote = 'каталог .git", idx)]
        assert "rev-parse HEAD" in block, "коммит читается из git"
        assert block.index("if ($asGitRoot)") < block.index("rev-parse HEAD")

    def test_absent_metadata_is_named_not_invented(self):
        t = self.text()
        assert "upstream-коммит не зафиксирован" in t
        assert "as_server_src_upstream_commit = $asUpstreamCommit" in t
        assert "as_server_src_upstream_note = $asUpstreamNote" in t

    def test_fields_are_written_into_lock(self):
        t = self.text()
        lock = t[t.index("$lock = [ordered]@{"):]
        for field in (
            "as_server_src_origin",
            "as_server_src_top_dirs",
            "as_server_src_git_root",
            "as_server_src_upstream_project",
            "as_server_src_upstream_commit",
            "as_server_src_upstream_note",
        ):
            assert field in lock.split("}", 1)[0] or field in lock, f"нет поля {field} в описи"

    def test_provenance_is_computed_before_packing(self):
        t = self.text()
        assert t.index("$asUpstreamProject = ''") < t.index("Compress-Archive"), (
            "происхождение фиксируется до сборки пакета"
        )
