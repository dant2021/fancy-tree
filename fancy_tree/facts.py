"""Opt-in JS/TS operation stream. Byte spans identify the target in the input."""
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from .core.config import detect_language, get_language_config
from .core.extraction import get_parser_for_language, node_start_line, parse_tree
from .extractors import get_signature_extractor

FUNCTIONS = {
    "function_declaration", "function_expression", "arrow_function",
    "generator_function", "generator_function_declaration", "method_definition",
}
MEMBERS = {"member_expression", "subscript_expression"}


def _access(node):
    parent = node.parent
    if parent.type == "call_expression" and parent.child_by_field_name("function") == node:
        return None  # The call already describes this target.
    if parent.type == "update_expression":
        return "readwrite"
    if parent.child_by_field_name("left") == node:
        if parent.type == "assignment_expression":
            return "write"
        if parent.type == "augmented_assignment_expression":
            return "readwrite"
    return "read"


def _operations(root, source, extractor):
    def text(node):
        return source[node.start_byte:node.end_byte].decode("utf-8")

    def location(target):
        return {
            "target": text(target), "line": node_start_line(target),
            "start": target.start_byte, "end": target.end_byte,
        }

    def branches(node):
        if node.type in ("if_statement", "ternary_expression"):
            return node.child_by_field_name("condition"), {
                "consequence": "truthy", "alternative": "falsy",
            }
        if node.type == "binary_expression":
            operator = node.child_by_field_name("operator")
            branch = {"&&": "truthy", "||": "falsy", "??": "nullish"}.get(
                text(operator) if operator else ""
            )
            if branch:
                return node.child_by_field_name("left"), {"right": branch}
        return None, {}

    def visit(node, scope, guards):
        if node.type in FUNCTIONS or node.type in ("class_declaration", "class"):
            name = extractor.get_symbol_name(node, source)
            scope = [*scope, name or "<anonymous>"]

        # Registering a callback conditionally does not guard its later execution.
        if node.type in FUNCTIONS:
            guards = []

        condition, paths = branches(node)
        kind, target = None, node
        if condition is not None:
            kind, target = "condition", condition
        elif node.type == "call_expression":
            kind, target = "call", node.child_by_field_name("function")
        elif node.type in MEMBERS:
            kind = _access(node)

        if kind and target is not None:
            yield {"kind": kind, "scope": scope, "guards": guards, **location(target)}

        for child in node.named_children:
            nested = guards
            if condition is not None:
                for field, branch in paths.items():
                    if node.child_by_field_name(field) == child:
                        nested = [*guards, {**location(condition), "branch": branch}]
                        break
            yield from visit(child, scope, nested)

    return list(visit(root, [], []))


def inspect_source(path: str, source: str) -> dict:
    """Inspect an in-memory revision, without opening the supplied path."""
    result = {"version": 2, "path": path, "status": "unsupported", "facts": []}
    filename = Path(path)
    language = detect_language(filename)
    if language not in ("javascript", "typescript"):
        return result

    dialect = get_language_config(language).get_parser_language(filename)
    parser = get_parser_for_language(dialect)
    if parser is None:
        result["status"] = "parser_unavailable"
        return result

    root = parse_tree(parser, source).root_node
    result["status"] = "recovered" if root.has_error else "success"
    result["facts"] = _operations(root, source.encode("utf-8"), get_signature_extractor(language))
    return result


def main():
    for line in sys.stdin:
        request = json.loads(line)
        # Parser initialization messages must stay out of the JSON stream.
        with redirect_stdout(sys.stderr):
            result = inspect_source(request["path"], request["source"])
        print(json.dumps(result, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
