"""Free MCP server for schema-guess-lite (stdio).

Run:  uvx schema-guess-lite mcp
  or: uvx --from schema-guess-lite schema-guess-lite-mcp
"""
import os
from typing import Annotated
from pydantic import Field
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
import schema_guess_lite as lite

mcp = FastMCP("schema-guess-lite")

READ_ONLY = dict(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITES = dict(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)

Path = Annotated[str, Field(description="Full path to a local sample file (JSON, JSON Lines or CSV, up to 10 MB). Leave empty if you pass text.")]
Text = Annotated[str, Field(description="Sample JSON, JSON Lines or CSV text to use instead of a file. Leave empty if you pass path.")]
Name = Annotated[str, Field(description="Name for the top-level class, like Customer. Default Root.")]
RecordPath = Annotated[str, Field(description="Where the records are inside the JSON, with dots, like data.items. Leave empty for a top-level list or one record.")]


def _load(path, text):
    if bool(path) == bool(text):
        raise ValueError("give exactly one of path or text")
    if path:
        return lite.read_text(os.path.expanduser(path)), os.path.expanduser(path)
    return text, ""


@mcp.tool(title="Guess a schema from sample data", annotations=ToolAnnotations(title="Guess a schema from sample data", **READ_ONLY))
def guess_schema(path: Path = "", text: Text = "", name: Name = "Root", record_path: RecordPath = "") -> dict:
    """Read sample JSON, JSON Lines or CSV and write a JSON Schema, Pydantic v2 classes and TypedDict classes.

    Use this when you have example data (an API reply, a scraper output, a CSV) and need a schema
    or a typed model for it. Fields missing from some records become optional, fields that are
    sometimes null become nullable, mixed types become anyOf. Plain code, not AI: the same
    samples always give the same answer.

    Free limits: the first 50 records, no string formats, no enums. It describes only the samples
    you give, so more varied samples give a better schema. Does not check data against a schema.

    Returns {"name", "records_used", "records_found", "truncated", "jsonSchema", "pydantic", "typedDict"}.
    """
    body, _src = _load(path, text)
    return lite.guess(body, name, record_path)


@mcp.tool(title="Save schema files", annotations=ToolAnnotations(title="Save schema files", **WRITES))
def save_schema_files(path: Annotated[str, Field(description="Full path to a local sample file (JSON, JSON Lines or CSV).")],
                      output_dir: Annotated[str, Field(description="Folder to write into. It is created if missing. Three files are written: NAME.schema.json, NAME.models.py and NAME.typed_dicts.py. Existing files with those names are replaced.")],
                      name: Name = "Root", record_path: RecordPath = "") -> dict:
    """Guess a schema from a sample file and save it as three files in a folder.

    Use this when you want the files on disk. Use guess_schema if you only need the text back.
    Writes only those three files. Never changes the sample file.

    Returns {"files": [paths], "records_used", "truncated"}.
    """
    p = os.path.expanduser(path)
    r = lite.guess(lite.read_text(p), name, record_path)
    folder = os.path.expanduser(output_dir)
    os.makedirs(folder, exist_ok=True)
    stem = os.path.join(folder, os.path.splitext(os.path.basename(p))[0])
    return {"files": lite.save_files(r, stem), "records_used": r["records_used"], "truncated": r["truncated"]}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
