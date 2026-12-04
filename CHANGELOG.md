# Changelog

What changed in schema-guess-lite, newest first.

## 0.1.1 - 2026-12-04

- Shorter MCP Registry description (the registry allows 100 characters), so this release also appears in the official MCP Registry. No code changes.
- The release workflow now checks the server.json description length before publishing to PyPI.

## 0.1.0 - 2026-12-02

- First release.
- Turns sample JSON, JSON Lines or CSV into a JSON Schema, Pydantic v2 classes and TypedDict classes.
- Free tier reads the first 50 records, with no string formats and no enums.
- Options: `--name`, `--path`, `--output`, `--print` and `--json`.
- Free MCP server with two tools: `guess_schema` and `save_schema_files`. Start it with `uvx schema-guess-lite mcp`.
- Needs Python 3.10 or newer.
