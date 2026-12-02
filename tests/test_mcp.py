"""Starts the MCP server over stdio (both ways it can start), lists tools, and calls each one."""
import asyncio, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CUST = os.path.join(HERE, "fixtures", "customers.json")

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = None

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def data(res):
    if res.structuredContent is not None:
        return res.structuredContent
    return json.loads(res.content[0].text)


def run(args, fn):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=args, cwd=ROOT)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await fn(s)
    return asyncio.run(go())


@unittest.skipIf(ClientSession is None, "mcp package not installed")
class Mcp(unittest.TestCase):
    def test_tools_and_annotations(self):
        for args in (["schema_guess_lite.py", "mcp"], ["schema_guess_lite_mcp.py"]):
            tools = run(args, lambda s: s.list_tools())
            by = {t.name: t for t in tools.tools}
            self.assertEqual(set(by), {"guess_schema", "save_schema_files"})
            self.assertEqual(by["guess_schema"].annotations.readOnlyHint, True)
            self.assertEqual(by["save_schema_files"].annotations.destructiveHint, True)
            for t in by.values():
                self.assertTrue(t.description and t.inputSchema.get("properties"))

    def test_guess_schema_from_text_and_path(self):
        text = open(CUST).read()
        r = data(run(["schema_guess_lite_mcp.py"], lambda s: s.call_tool("guess_schema", {"text": text, "name": "Customer"})))
        self.assertEqual(r["records_used"], 3)
        self.assertIn("class Customer(BaseModel)", r["pydantic"])
        r = data(run(["schema_guess_lite_mcp.py"], lambda s: s.call_tool("guess_schema", {"path": CUST})))
        self.assertEqual(r["jsonSchema"]["type"], "object")

    def test_needs_exactly_one_of_path_or_text(self):
        res = run(["schema_guess_lite_mcp.py"], lambda s: s.call_tool("guess_schema", {}))
        self.assertTrue(res.isError)

    def test_save_files(self):
        with tempfile.TemporaryDirectory() as d:
            r = data(run(["schema_guess_lite_mcp.py"], lambda s: s.call_tool("save_schema_files", {"path": CUST, "output_dir": d})))
            self.assertEqual(len(r["files"]), 3)
            self.assertTrue(all(os.path.exists(f) for f in r["files"]))


if __name__ == "__main__":
    unittest.main()
