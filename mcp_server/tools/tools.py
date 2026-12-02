from pathlib import Path

from fastmcp import FastMCP

mcp_tools = FastMCP("MCP tools for goatAI")

# Policy documents live in ../docs/{major}/*.md, relative to this file (not to
# the working directory the server happens to be started from).
DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"
# Each major's table of contents (docs/{major}/0.Contents.md), which list_resources
# always includes so the model understands how the documents relate.
CONTENTS_NAME = "0.Contents"

@mcp_tools.tool(
    name="calculate",
    description="Perform basic arithmetic calculations on a mathematical expression."
)
def calculate(expression: str) -> float | str:
    """
    Evaluate a basic arithmetic expression and return the numerical result.

    Args:
        expression: A mathematical expression containing numbers and arithmetic
            operators such as +, -, *, /, %, and **.

    Returns:
        The numerical result of the expression.

    Examples:
        - "2 + 3" -> 5.0
        - "10 / 4" -> 2.5
        - "2 ** 3" -> 8.0

    Use this tool when:
        - The user asks you to calculate an arithmetic expression.
        - Exact numerical computation is required, like calculating student's credits.

    Do not use this tool for:
        - Symbolic algebra
        - Unit conversion
        - Financial calculations requiring external data
    """
    try:
        return eval(expression)
    except Exception as e:
        return f"Error calculating expression '{expression}': {str(e)}"

@mcp_tools.tool(
    name="list_majors",
    description="List all available majors."
)
def list_majors() -> list[str] | str:
    """
    List the short names of all majors that have policy documents.

    Returns:
        A sorted list of major names (the folder names under docs/), or an
        error message if no majors are available.

    Examples:
        - -> ["Artificial_Intelligence"]

    Use this tool when:
        - The user asks which majors or programs you have information about.
        - You need a valid major name before calling list_resources, e.g. the
          user wrote "Artificial Intelligence" and you need its short name.
    """
    try:
        majors = _available_majors()
    except OSError as e:
        # e.strerror, not e: the full error would expose the server's file paths
        return f"Error listing majors: the policy documents folder is unavailable ({e.strerror})."
    if not majors:
        return "No majors are available yet."
    return majors

@mcp_tools.tool(
    name="list_resources",
    description="List all available resources for specific major."
)
def list_resources(major: str) -> dict | str:
    """
    List all available policy documents for a given major, together with the
    major's table of contents explaining how the documents relate.

    Args:
        major: Name of the major as returned by list_majors, e.g.
            "Artificial_Intelligence". Case and spaces vs. underscores don't
            matter ("artificial intelligence" also works).

    Returns:
        A dict with:
            - "contents": the full Markdown text of the major's contents file
              (0.Contents.md): the document hierarchy, a summary of each
              document, how they relate, and which document answers which
              kind of question. None if the major has no contents file.
            - "resources": the other documents, each with
                - "name": the document's identifier (its file name without
                  ".md"), to pass to read_resource
                - "title": the document's title (its first Markdown heading)
        or an error message if the major is unknown (naming the available
        majors), has no policies, or its documents cannot be read.

    Examples:
        - "Artificial_Intelligence" -> {
              "contents": "# Contents – MS in Artificial Intelligence ...",
              "resources": [{"name": "2_3.Elective_Courses",
                             "title": "Elective Courses and \"AI&X\" Specialization"}, ...]}

    Use this tool when:
        - The user asks what policies, rules or requirements exist for a major.
        - You need to find which policy document covers a topic (admissions,
          graduation requirements, electives, ...) before answering. Use
          "contents" to choose the document, then read it with read_resource.
    """
    key, error = _resolve_major(major, "Error listing resources")
    if error:
        return error

    try:
        docs = sorted(doc for doc in (DOCS_DIR / key).glob("*.md") if doc.is_file())
    except OSError as e:
        return f"Error listing resources for major '{key}': {e}"

    # The contents file is returned in full, so it isn't repeated in the list.
    contents_doc = next((d for d in docs if d.stem == CONTENTS_NAME), None)
    docs = [d for d in docs if d is not contents_doc]
    if not docs:
        return f"No policy documents are available for major '{key}' yet."

    contents = None
    if contents_doc is not None:
        text, _error = _read_doc(contents_doc)
        # An unreadable or empty contents file shouldn't hide the document list.
        contents = text if text and text.strip() else None

    return {
        "contents": contents,
        "resources": [{"name": doc.stem, "title": _doc_title(doc)} for doc in docs],
    }

@mcp_tools.tool(
    name="read_resource",
    description="Read the content of a specific resource for a given major."
)
def read_resource(major: str, resource_name: str) -> str:
    """
    Read the full Markdown text of one policy document.

    Args:
        major: Name of the major as returned by list_majors, e.g.
            "Artificial_Intelligence". Case and spaces vs. underscores don't
            matter.
        resource_name: The policy's "name" as returned by list_resources, e.g.
            "Elective_Courses". Case, spaces vs. underscores and a trailing
            ".md" don't matter.

    Returns:
        The document's Markdown content, or an error message if the major or
        policy is unknown (naming the available ones) or the file can't be read.

    Examples:
        - ("Artificial_Intelligence", "Elective_Courses")
          -> "# Elective Courses and \"AI&X\" Specialization\n\n..."

    Use this tool when:
        - You need the actual policy text to answer a question about a major,
          after finding the right document with list_resources.
    """
    key, error = _resolve_major(major, "Error reading resource")
    if error:
        return error
    if not isinstance(resource_name, str) or not resource_name.strip():
        return "Error reading resource: 'resource_name' must be a non-empty string, e.g. \"Elective_Courses\"."

    try:
        docs = {doc.stem: doc for doc in (DOCS_DIR / key).glob("*.md") if doc.is_file()}
    except OSError as e:
        return f"Error reading resource: the documents of major '{key}' are unavailable ({e.strerror})."

    # Match loosely against existing documents only, so the name can never point
    # outside the major's folder (e.g. "../../secrets").
    name = resource_name.strip()
    if name.lower().endswith(".md"):
        name = name[:-3]
    doc = {_normalize_name(stem): path for stem, path in docs.items()}.get(_normalize_name(name))
    if doc is None:
        available = ", ".join(sorted(docs)) if docs else "none"
        return (f"Unknown resource '{resource_name}' for major '{key}'. "
                f"Available resources: {available}.")

    content, error = _read_doc(doc)
    if error:
        return error
    if not content.strip():
        return f"Resource '{doc.stem}' of major '{key}' is empty."
    return content


def _read_doc(doc: Path) -> tuple[str | None, str | None]:
    """Read a document as UTF-8. Returns (text, None) or (None, error_message)."""
    try:
        return doc.read_text(encoding="utf-8"), None
    except UnicodeDecodeError:
        return None, f"Error reading resource '{doc.stem}': the file is not valid UTF-8 text."
    except OSError as e:
        return None, f"Error reading resource '{doc.stem}': {e.strerror}."
    except Exception as e:  # anything unexpected; never crash the tool call
        return None, f"Error reading resource '{doc.stem}': {type(e).__name__}."


def _resolve_major(major: str, error_prefix: str) -> tuple[str | None, str | None]:
    """Map a loosely written major name to its real folder name.

    Returns (folder_name, None) on success or (None, error_message). Only names
    of existing major folders are accepted, so the argument can never point
    outside DOCS_DIR (e.g. "../../").
    """
    if not isinstance(major, str) or not major.strip():
        return None, f"{error_prefix}: 'major' must be a non-empty string, e.g. \"Artificial_Intelligence\"."
    try:
        majors = _available_majors()
    except OSError as e:
        # e.strerror, not e: the full error would expose the server's file paths
        return None, f"{error_prefix}: the policy documents folder is unavailable ({e.strerror})."

    key = {_normalize_name(m): m for m in majors}.get(_normalize_name(major))
    if key is None:
        available = ", ".join(majors) if majors else "none"
        return None, f"Unknown major '{major}'. Available majors: {available}."
    return key, None


def _available_majors() -> list[str]:
    """Folder names under DOCS_DIR, sorted; hidden folders are skipped.

    Raises OSError if DOCS_DIR is missing or unreadable.
    """
    return sorted(
        p.name for p in DOCS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")
    )


def _normalize_name(name: str) -> str:
    """Comparison key for major and resource names: case-insensitive, and
    spaces, hyphens and underscores are treated alike."""
    return "_".join(name.replace("-", " ").replace("_", " ").lower().split())


def _doc_title(doc: Path) -> str:
    """First Markdown heading of a document, or its file name as a fallback.

    A document that can't be read still gets listed under its file name, so one
    bad file doesn't hide the other policies.
    """
    try:
        with doc.open(encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    return line.lstrip("#").strip()
    except (OSError, UnicodeDecodeError):
        pass
    return doc.stem.replace("_", " ")
    