import pytest

from fancy_tree.core.config import detect_language
from fancy_tree.core.extraction import process_file
from fancy_tree.schema import DirectoryInfo, RepoSummary, create_symbol_index


def test_index_keeps_nested_declarations_across_directories(tmp_path):
    path = tmp_path / "jobs.ts"
    path.write_text("function run() {\n const run = () => {\n  function inside() {}\n };\n}")
    file = process_file(path, "typescript", max_lines=None)
    root = DirectoryInfo(".", subdirs=[DirectoryInfo("src", files=[file])])
    index = create_symbol_index(RepoSummary("example", ".", root))
    assert [(s["name"], s["line"]) for s in index["function"]] == [
        ("run", 1), ("run", 2), ("inside", 3)
    ]


@pytest.mark.parametrize("suffix", [".mjs", ".cjs", ".mts", ".cts"])
def test_module_extensions_use_the_matching_grammar(tmp_path, suffix):
    path = tmp_path / ("worker" + suffix)
    typescript = suffix.endswith("ts")
    path.write_text("function go(){}" if not typescript else "function go(): void {}")
    language = detect_language(path)
    assert language == ("typescript" if typescript else "javascript")
    result = process_file(path, language)
    assert result.diagnostics == []
    assert [s.name for s in result.symbols] == ["go"]
