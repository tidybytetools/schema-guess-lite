# Changelog

What changed in schema-guess-lite, newest first.

## 0.2.0 - 2026-12-15

- **Much smaller install.** The `mcp` package is now an optional extra: `pip install "schema-guess-lite[mcp]"`. The basic install no longer pulls in about 30 MB of MCP code. The MCP server works the same when the extra is installed. Without it, `schema-guess-lite-mcp` prints what to install and stops.
- MCP app setups now start the server with `uvx --from "schema-guess-lite[mcp]" schema-guess-lite-mcp`. The old short command `uvx schema-guess-lite mcp` prints the install hint instead of starting.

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
