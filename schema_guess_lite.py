#!/usr/bin/env python3
"""schema-guess-lite (MIT): turn sample JSON, JSON Lines or CSV into a JSON Schema,
Pydantic v2 classes and TypedDict classes. Standard library only (the MCP server needs the mcp package).

Free tier: reads up to 50 records per run. No AI: the same samples always give the same answer.
The paid Apify version reads up to 500,000 records and adds string formats, enums, TypeScript, Zod,
a strict schema for AI structured output, and drift reports.
"""
import argparse
import datetime
import os
import sys
import json
import keyword
import re
from collections import OrderedDict

__version__ = "0.2.0"
PRO_URL = "https://tidybytetools.com/tools/json-schema-generator/"
MAX_RECORDS = 50

MAX_DEPTH = 40
ORDER = ["null", "boolean", "integer", "number", "string", "array", "object"]

# ---------------------------------------------------------------- string formats
_RE_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([Zz]|[+-]\d{2}:?\d{2})?$")
_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_EMAIL = re.compile(r"^[^@\s,;<>()\[\]\\\"]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$")
_RE_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_RE_IPV4 = re.compile(r"^(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)$")
_RE_URI = re.compile(r"^https?://[^\s/$.?#][^\s]*$", re.I)
FORMATS = ["date-time", "date", "email", "uuid", "ipv4", "uri"]
# formats the model APIs accept in strict mode (uri is not one of them)
STRICT_FORMATS = {"date-time", "date", "email", "uuid", "ipv4"}


def _valid_date(s):
    try:
        datetime.date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
        return True
    except ValueError:
        return False


def string_formats(s):
    """All format names this one string fits."""
    out = []
    if len(s) > 1000:
        return out
    if _RE_DATE.match(s):
        if _valid_date(s):
            out.append("date")
    elif _RE_DATETIME.match(s):
        if _valid_date(s) and int(s[11:13]) < 24 and int(s[14:16]) < 60:
            out.append("date-time")
    if _RE_EMAIL.match(s):
        out.append("email")
    if _RE_UUID.match(s):
        out.append("uuid")
    if _RE_IPV4.match(s):
        out.append("ipv4")
    if _RE_URI.match(s):
        out.append("uri")
    return out


# ---------------------------------------------------------------- the type tree
class Node:
    """Everything seen at one place in the data."""
    __slots__ = ("n", "types", "props", "items", "values", "overflow", "fmts", "nstr", "lo", "hi", "maxdepth", "mapv")

    def __init__(self):
        self.n = 0
        self.types = {}
        self.props = OrderedDict()
        self.items = None
        self.values = {}      # distinct short strings (capped)
        self.overflow = False
        self.fmts = {}
        self.nstr = 0
        self.lo = None
        self.hi = None
        self.maxdepth = False
        self.mapv = None

    # -- adding a value
    def add(self, v, depth=0, max_values=20):
        self.n += 1
        if v is None:
            self._t("null")
        elif isinstance(v, bool):
            self._t("boolean")
        elif isinstance(v, int):
            self._t("integer")
            self._num(v)
        elif isinstance(v, float):
            if v != v or v in (float("inf"), float("-inf")):
                self._t("null")  # JSON has no NaN or Infinity
            else:
                self._t("number")
                self._num(v)
        elif isinstance(v, str):
            self._t("string")
            self.nstr += 1
            if not self.overflow:
                if len(v) <= 60:
                    self.values[v] = self.values.get(v, 0) + 1
                    if len(self.values) > max_values:
                        self.overflow, self.values = True, {}
                else:
                    self.overflow, self.values = True, {}
            for f in string_formats(v):
                self.fmts[f] = self.fmts.get(f, 0) + 1
        elif isinstance(v, (list, tuple)):
            self._t("array")
            if depth >= MAX_DEPTH:
                self.maxdepth = True
                return
            if self.items is None:
                self.items = Node()
            for x in v:
                self.items.add(x, depth + 1, max_values)
        elif isinstance(v, dict):
            self._t("object")
            if depth >= MAX_DEPTH:
                self.maxdepth = True
                return
            for k, x in v.items():
                k = str(k)
                c = self.props.get(k)
                if c is None:
                    c = self.props[k] = Node()
                c.add(x, depth + 1, max_values)
        else:
            self._t("string")
            self.nstr += 1
            self.overflow, self.values = True, {}

    def _t(self, t):
        self.types[t] = self.types.get(t, 0) + 1

    def _num(self, x):
        self.lo = x if self.lo is None or x < self.lo else self.lo
        self.hi = x if self.hi is None or x > self.hi else self.hi

    # -- merging another node into this one (used for map-like objects)
    def merge(self, o):
        self.n += o.n
        for t, c in o.types.items():
            self.types[t] = self.types.get(t, 0) + c
        for k, c in o.props.items():
            mine = self.props.get(k)
            if mine is None:
                self.props[k] = c
            else:
                mine.merge(c)
        if o.items is not None:
            if self.items is None:
                self.items = o.items
            else:
                self.items.merge(o.items)
        self.nstr += o.nstr
        if o.overflow or self.overflow:
            self.overflow, self.values = True, {}
        else:
            for s, c in o.values.items():
                self.values[s] = self.values.get(s, 0) + c
        for f, c in o.fmts.items():
            self.fmts[f] = self.fmts.get(f, 0) + c
        for x in (o.lo, o.hi):
            if x is not None:
                self._num(x)
        self.maxdepth = self.maxdepth or o.maxdepth


class Options:
    def __init__(self, formats=True, enums=True, max_enum=8, required_threshold=1.0, ranges=False,
                 map_threshold=200, root_name="Root", min_enum_samples=4):
        self.formats = formats
        self.enums = enums
        self.max_enum = max(1, min(int(max_enum), 20))
        self.required_threshold = max(0.5, min(float(required_threshold), 1.0))
        self.ranges = ranges
        self.map_threshold = max(5, int(map_threshold))
        self.root_name = root_name or "Root"
        self.min_enum_samples = min_enum_samples


def infer(records, max_values=20):
    """Build the type tree from an iterable of JSON values."""
    root = Node()
    for r in records:
        root.add(r, 0, max_values)
    return root


# ---------------------------------------------------------------- helpers on a node
def _type_names(node):
    ts = set(node.types)
    if "integer" in ts and "number" in ts:
        ts.discard("integer")
    return [t for t in ORDER if t in ts]


def _is_map(node, opt):
    return len(node.props) > opt.map_threshold


def _map_value(node):
    if node.mapv is None:
        v = Node()
        for c in node.props.values():
            v.merge(c)
        node.mapv = v
    return node.mapv


def _is_required(parent, name, opt):
    objs = parent.types.get("object", 0)
    c = parent.props[name].n
    return objs > 0 and c / objs >= opt.required_threshold - 1e-12


def _format_of(node, opt):
    if not opt.formats or node.nstr == 0:
        return None
    for f in FORMATS:
        if node.fmts.get(f, 0) == node.nstr:
            return f
    return None


def _enum_of(node, opt):
    if not opt.enums or node.overflow or node.nstr < opt.min_enum_samples:
        return None
    if node.nstr != node.types.get("string", 0):
        return None
    k = len(node.values)
    if k == 0 or k > opt.max_enum or node.nstr < 2 * k:
        return None
    if _format_of(node, opt):
        return None
    return sorted(node.values)


# ---------------------------------------------------------------- JSON Schema
def _branch(node, t, opt):
    if t == "string":
        s = {"type": "string"}
        e = _enum_of(node, opt)
        if e:
            s["enum"] = e
        else:
            f = _format_of(node, opt)
            if f:
                s["format"] = f
        return s
    if t in ("integer", "number"):
        s = {"type": t}
        if opt.ranges and node.lo is not None:
            s["minimum"], s["maximum"] = node.lo, node.hi
        return s
    if t == "array":
        s = {"type": "array"}
        s["items"] = to_schema(node.items, opt) if node.items is not None and node.items.n else {}
        return s
    if t == "object":
        s = {"type": "object"}
        if node.maxdepth:
            s["additionalProperties"] = True
            return s
        if _is_map(node, opt):
            s["additionalProperties"] = to_schema(_map_value(node), opt)
            return s
        props, req = OrderedDict(), []
        for k, c in node.props.items():
            props[k] = to_schema(c, opt)
            if _is_required(node, k, opt):
                req.append(k)
        s["properties"] = props
        if req:
            s["required"] = req
        return s
    return {"type": t}


def to_schema(node, opt):
    if node is None or node.n == 0:
        return {}
    names = _type_names(node)
    nullable = "null" in names
    core = [t for t in names if t != "null"]
    if not core:
        return {}  # only null was ever seen: the type is not known, so leave it open
    if len(core) == 1:
        s = _branch(node, core[0], opt)
        if nullable:
            s["type"] = [s["type"], "null"]
            if "enum" in s:
                s["enum"] = s["enum"] + [None]
        return s
    branches = [_branch(node, t, opt) for t in core]
    if nullable:
        branches.append({"type": "null"})
    return {"anyOf": branches}


def json_schema(node, opt, title=None):
    s = to_schema(node, opt)
    head = OrderedDict([("$schema", "https://json-schema.org/draft/2020-12/schema")])
    if title:
        head["title"] = title
    head.update(s)
    return head


# ---------------------------------------------------------------- names
_WORD = re.compile(r"[A-Za-z0-9]+")
_PY_RESERVED_ATTRS = {"copy", "dict", "json", "schema", "schema_json", "parse_obj", "parse_raw", "parse_file", "from_orm",
                      "construct", "validate", "update_forward_refs", "fields", "model_config", "model_fields"}


def pascal(s, fallback="Item"):
    words = _WORD.findall(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(s)))
    out = "".join(w[:1].upper() + w[1:] for w in words) or fallback
    if out[0].isdigit():
        out = fallback + out
    if keyword.iskeyword(out):
        out += "_"
    return out


def singular(s):
    if len(s) > 3 and s.endswith("ies"):
        return s[:-3] + "y"
    if len(s) > 3 and s.endswith(("ses", "xes", "ches", "shes")):
        return s[:-2]
    if len(s) > 2 and s.endswith("s") and not s.endswith("ss"):
        return s[:-1]
    return s


def _py_ident(k):
    """(identifier, alias or None)."""
    ident = re.sub(r"\W", "_", str(k)) or "field"
    if ident[0].isdigit():
        ident = "f_" + ident
    changed = ident != k
    if keyword.iskeyword(ident) or ident.startswith("_") or ident in _PY_RESERVED_ATTRS or ident.startswith("model_"):
        ident = ("f" if ident.startswith("_") else "") + ident.lstrip("_") + "_"
        if ident.startswith("_"):
            ident = "f" + ident
        changed = True
    return ident, (k if changed else None)


class Namer:
    """Gives every object shape a stable, unique class name."""

    def __init__(self, root):
        self.used = {}
        self.root = pascal(root, "Root")
        self.by_id = {}

    def name_for(self, node, hint):
        if id(node) in self.by_id:
            return self.by_id[id(node)]
        base = pascal(hint, "Item")
        name, i = base, 2
        while name in self.used:
            name = f"{base}{i}"
            i += 1
        self.used[name] = node
        self.by_id[id(node)] = name
        return name


def _collect_objects(node, opt, namer, hint, out):
    """Depth-first: children before parents. Fills out with (name, node)."""
    if node is None or node.n == 0:
        return
    if node.types.get("object") and not node.maxdepth and not _is_map(node, opt):
        for k, c in node.props.items():
            _collect_objects(c, opt, namer, k, out)
        out.append((namer.name_for(node, hint), node))
    elif node.types.get("object") and _is_map(node, opt):
        _collect_objects(_map_value(node), opt, namer, singular(hint) + "Value", out)
    if node.types.get("array") and node.items is not None:
        _collect_objects(node.items, opt, namer, singular(hint), out)


def _all_objects(root, opt):
    namer = Namer(opt.root_name)
    out = []
    _collect_objects(root, opt, namer, opt.root_name, out)
    return namer, out


# ---------------------------------------------------------------- Python (Pydantic, TypedDict)
def _py_type(node, opt, namer, hint, td=False):
    if node is None or node.n == 0:
        return "Any"
    names = _type_names(node)
    nullable = "null" in names
    parts = []
    for t in [x for x in names if x != "null"]:
        if t == "string":
            e = _enum_of(node, opt)
            f = _format_of(node, opt)
            if e:
                parts.append("Literal[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in e) + "]")
            elif f == "date-time" and not td:
                parts.append("datetime")
            elif f == "date" and not td:
                parts.append("date")
            elif f == "uuid" and not td:
                parts.append("UUID")
            else:
                parts.append("str")
        elif t == "integer":
            parts.append("int")
        elif t == "number":
            parts.append("float")
        elif t == "boolean":
            parts.append("bool")
        elif t == "array":
            inner = _py_type(node.items, opt, namer, singular(hint), td) if node.items is not None else "Any"
            parts.append(f"list[{inner}]")
        elif t == "object":
            if node.maxdepth:
                parts.append("dict[str, Any]")
            elif _is_map(node, opt):
                parts.append(f"dict[str, {_py_type(_map_value(node), opt, namer, singular(hint) + 'Value', td)}]")
            else:
                parts.append(namer.name_for(node, hint))
    s = " | ".join(parts) if parts else "Any"
    if not parts:
        return "Any"
    if nullable:
        s += " | None"
    return s


def _py_imports(body, td=False, ann=""):
    typing = ["Any"] if re.search(r"\bAny\b", ann) else []
    if "Literal[" in ann:
        typing.append("Literal")
    lines = []
    if td:
        t2 = typing + ["TypedDict"] + (["NotRequired"] if "NotRequired[" in ann else [])
        lines.append("from typing import " + ", ".join(sorted(set(t2))))
        if "NotRequired[" in ann:
            lines.append("# NotRequired needs Python 3.11 or newer (or: from typing_extensions import NotRequired)")
        return "\n".join(lines) + "\n\n\n"
    if typing:
        lines.append("from typing import " + ", ".join(sorted(typing)))
    dt = [n for n in ("date", "datetime") if re.search(r"\b" + n + r"\b", ann)]
    if dt:
        lines.append("from datetime import " + ", ".join(dt))
    if re.search(r"\bUUID\b", ann):
        lines.append("from uuid import UUID")
    pyd = ["BaseModel"]
    if "Field(" in body:
        pyd.append("Field")
    if "ConfigDict(" in body:
        pyd.append("ConfigDict")
    lines.append("from pydantic import " + ", ".join(pyd))
    return "\n".join(lines) + "\n\n\n"


def pydantic_code(root, opt):
    namer, objs = _all_objects(root, opt)
    if not objs:
        return "# The data has no objects with named fields, so there is no model to write.\n"
    blocks, anns = [], []
    for name, node in objs:
        lines = [f"class {name}(BaseModel):"]
        aliased = False
        for k, c in node.props.items():
            if k == "":
                lines.append('    # a field with an empty name ("") was skipped: Pydantic cannot use it')
                continue
            ident, alias = _py_ident(k)
            typ = _py_type(c, opt, namer, k)
            req = _is_required(node, k, opt)
            if not req and "None" not in typ.split(" | "):
                typ += " | None"
            default = "" if req else " = None"
            anns.append(typ)
            if alias:
                aliased = True
                if req:
                    lines.append(f"    {ident}: {typ} = Field(alias={json.dumps(alias, ensure_ascii=False)})")
                else:
                    lines.append(f"    {ident}: {typ} = Field(default=None, alias={json.dumps(alias, ensure_ascii=False)})")
            else:
                lines.append(f"    {ident}: {typ}{default}")
        if not any(ln.startswith("    ") and not ln.lstrip().startswith("#") for ln in lines[1:]):
            lines.append("    pass")
        if aliased:
            lines.insert(1, "    model_config = ConfigDict(populate_by_name=True)")
            lines.insert(2, "")
        blocks.append("\n".join(lines))
    body = "\n\n\n".join(blocks) + "\n"
    root_expr = _py_type(root, opt, namer, opt.root_name)
    extra = ""
    if root_expr != objs[-1][0]:
        extra = f"\n\n# The data's top level is: {root_expr}\n"
    return _py_imports(body, ann="\n".join(anns)) + body + extra


def typeddict_code(root, opt):
    namer, objs = _all_objects(root, opt)
    if not objs:
        return "# The data has no objects with named fields, so there is no TypedDict to write.\n"
    blocks, anns = [], []
    for name, node in objs:
        keys_ok = all(re.fullmatch(r"[A-Za-z_]\w*", k) and not keyword.iskeyword(k) for k in node.props)
        entries = []
        for k, c in node.props.items():
            typ = _py_type(c, opt, namer, k, td=True)
            if not _is_required(node, k, opt):
                typ = f"NotRequired[{typ}]"
            anns.append(typ)
            entries.append((k, typ))
        if keys_ok:
            lines = [f"class {name}(TypedDict):"] + ([f"    {k}: {t}" for k, t in entries] or ["    pass"])
            blocks.append("\n".join(lines))
        else:
            inner = ", ".join(f"{json.dumps(k, ensure_ascii=False)}: {t}" for k, t in entries)
            blocks.append(f"{name} = TypedDict({json.dumps(name)}, {{{inner}}})")
    body = "\n\n\n".join(blocks) + "\n"
    return _py_imports(body, td=True, ann="\n".join(anns)) + body


# ---------------------------------------------------------------- reading input
def parse_text(text):
    """JSON document, JSON Lines, or CSV (header row) -> list of records. Raises ValueError with a plain message."""
    import csv
    import io
    t = (text or "").lstrip("\ufeff").strip()
    if not t:
        raise ValueError("The sample is empty.")
    if t[0] in "[{" or t[0] in '"0123456789-tfn':
        try:
            return [json.loads(t)]
        except ValueError:
            pass
        recs = []
        ok = True
        for ln in t.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                recs.append(json.loads(ln))
            except ValueError:
                ok = False
                break
        if ok and recs:
            return recs
        if t[0] in "[{":
            raise ValueError("This looks like JSON but it is not valid. Fix it first (the json-repair tool can help).")
    sample = t[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(t), dialect))
    if len(rows) < 2 or len(rows[0]) < 2:
        raise ValueError("Could not read this as JSON, JSON Lines or CSV with a header row.")
    head = [h.strip() or f"column_{i + 1}" for i, h in enumerate(rows[0])]
    recs = []
    for r in rows[1:]:
        if not any(c.strip() for c in r):
            continue
        rec = OrderedDict()
        for i, h in enumerate(head):
            v = r[i].strip() if i < len(r) else ""
            rec[h] = _csv_value(v)
        recs.append(rec)
    return recs


def _csv_value(v):
    if v == "":
        return None
    low = v.lower()
    if low in ("true", "false"):
        return low == "true"
    if re.fullmatch(r"-?(0|[1-9]\d{0,17})", v):
        return int(v)
    if re.fullmatch(r"-?(0|[1-9]\d*)\.\d+([eE][+-]?\d+)?", v):
        return float(v)
    return v


def records_at(records, path):
    """Pick the list of records inside each document. path like "data.items" (empty = auto).
    Auto: a top-level array is the list of records; anything else is one record."""
    out = []
    for doc in records:
        cur = doc
        if path:
            for part in [p for p in path.strip(".").split(".") if p]:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                    cur = cur[int(part)]
                else:
                    raise ValueError(f"Nothing found at '{path}' (stopped at '{part}').")
        if isinstance(cur, list):
            out.extend(cur)
        else:
            out.append(cur)
    return out


# ---------------------------------------------------------------- the free tier
PRO_LINE = f"Tip: need more than {MAX_RECORDS} records, formats, enums, TypeScript, Zod, strict AI schemas or drift reports? Pay per use: {PRO_URL}"
MAX_BYTES = 10_000_000  # 10 MB per file
FREE_OPTIONS = dict(formats=False, enums=False, ranges=False)


def guess(text, name="Root", path=""):
    """Sample text (JSON, JSON Lines or CSV) -> dict with jsonSchema, pydantic, typedDict.
    Uses at most MAX_RECORDS records. Raises ValueError with a plain message."""
    records = records_at(parse_text(text), path)
    used = records[:MAX_RECORDS]
    opt = Options(root_name=name or "Root", **FREE_OPTIONS)
    root = infer(used)
    return {
        "name": opt.root_name,
        "records_used": len(used),
        "records_found": len(records),
        "truncated": len(records) > MAX_RECORDS,
        "jsonSchema": json_schema(root, opt, opt.root_name),
        "pydantic": pydantic_code(root, opt),
        "typedDict": typeddict_code(root, opt),
    }


def read_text(path, max_bytes=MAX_BYTES):
    size = os.path.getsize(path)
    if size > max_bytes:
        raise ValueError(f"{path} is bigger than {max_bytes // 1_000_000} MB")
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    return data.decode("cp1252", "replace")


def _class_name_from_path(path):
    base = os.path.splitext(os.path.basename(path))[0]
    return pascal(base, "Root")


def save_files(result, stem):
    """Write STEM.schema.json, STEM.models.py and STEM.typed_dicts.py. Returns the paths."""
    out = []
    for suffix, text in ((".schema.json", json.dumps(result["jsonSchema"], indent=2, ensure_ascii=False) + "\n"),
                         (".models.py", result["pydantic"]), (".typed_dicts.py", result["typedDict"])):
        with open(stem + suffix, "w", encoding="utf-8") as f:
            f.write(text)
        out.append(stem + suffix)
    return out


MCP_HELP = 'The MCP server needs the optional "mcp" package. Install it with:  pip install "schema-guess-lite[mcp]"'


def run_mcp():
    try:
        import schema_guess_lite_mcp
    except ImportError as e:
        print(f"error: {MCP_HELP}\n({e})", file=sys.stderr)
        return 1
    schema_guess_lite_mcp.main()
    return 0


def mcp_main():
    """Entry point for the schema-guess-lite-mcp command: a friendly message if the mcp extra is missing."""
    return run_mcp()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["mcp"]:
        return run_mcp()
    p = argparse.ArgumentParser(
        prog="schema-guess-lite",
        description="Turn sample JSON, JSON Lines or CSV into a JSON Schema, Pydantic classes and TypedDict classes. "
                    "Run `schema-guess-lite mcp` to start the MCP server (to read a file named mcp, use ./mcp).",
        epilog=PRO_LINE)
    p.add_argument("files", nargs="+", help="sample files (JSON, JSON Lines or CSV), or - to read from stdin")
    p.add_argument("-n", "--name", help="name for the top-level class (default: from the file name, or Root)")
    p.add_argument("-p", "--path", default="", help="where the records are inside the JSON, like data.items")
    p.add_argument("-o", "--output", help="folder to save files in (default: next to each file). Use - to print instead")
    p.add_argument("--print", dest="show", choices=["schema", "pydantic", "typeddict"], help="print just one result to the screen")
    p.add_argument("--json", action="store_true", help="print one JSON object for scripts and AI agents (does not save files)")
    p.add_argument("-q", "--quiet", action="store_true", help="no summary or tip line")
    p.add_argument("--version", action="version", version=f"schema-guess-lite {__version__}")
    a = p.parse_args(argv)
    tip = not a.quiet and not a.json and sys.stderr.isatty()
    try:
        results = []
        for f in a.files:
            text = sys.stdin.read() if f == "-" else read_text(f)
            name = a.name or ("Root" if f == "-" else _class_name_from_path(f))
            results.append((f, guess(text, name, a.path)))
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps([{"file": f, **r} for f, r in results], ensure_ascii=False, indent=2))
        return 0
    for f, r in results:
        if r["truncated"] and not a.quiet:
            print(f"note: {f}: used the first {MAX_RECORDS} of {r['records_found']} records (free limit)", file=sys.stderr)
        if a.show:
            key = {"schema": "jsonSchema", "pydantic": "pydantic", "typeddict": "typedDict"}[a.show]
            print(json.dumps(r[key], indent=2, ensure_ascii=False) if key == "jsonSchema" else r[key])
        elif a.output == "-":
            print(json.dumps(r["jsonSchema"], indent=2, ensure_ascii=False))
        else:
            folder = a.output or (os.path.dirname(f) if f != "-" else ".") or "."
            os.makedirs(folder, exist_ok=True)
            stem = os.path.join(folder, os.path.splitext(os.path.basename(f))[0] if f != "-" else "schema")
            paths = save_files(r, stem)
            if not a.quiet:
                print(f"{f}: {r['records_used']} record(s) -> " + ", ".join(paths), file=sys.stderr)
    if tip:
        print(PRO_LINE, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
