import io, json, os, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import schema_guess_lite as lite  # noqa: E402

CUST = os.path.join(HERE, "fixtures", "customers.json")


class Core(unittest.TestCase):
    def test_guess_schema_and_code(self):
        r = lite.guess(open(CUST).read(), "Customer")
        s = r["jsonSchema"]
        self.assertEqual(s["title"], "Customer")
        self.assertEqual(s["properties"]["id"]["type"], "integer")
        self.assertIn("phone", s["properties"])
        self.assertNotIn("phone", s["required"])
        self.assertEqual(s["properties"]["address"]["type"], ["object", "null"])
        self.assertIn("class Customer(BaseModel):", r["pydantic"])
        self.assertIn("phone: str | None = None", r["pydantic"])
        self.assertIn("class Customer(TypedDict):", r["typedDict"])
        compile(r["pydantic"], "m.py", "exec")
        compile(r["typedDict"], "t.py", "exec")

    def test_free_tier_has_no_formats_or_enums(self):
        recs = [{"e": f"a{i % 2}@x.com", "s": "open" if i % 2 else "closed"} for i in range(10)]
        s = lite.guess(json.dumps(recs))["jsonSchema"]
        self.assertNotIn("format", s["properties"]["e"])
        self.assertNotIn("enum", s["properties"]["s"])

    def test_limit_is_50_records(self):
        recs = [{"id": i} for i in range(80)] + [{"id": 1, "late": True}]
        r = lite.guess(json.dumps(recs))
        self.assertTrue(r["truncated"])
        self.assertEqual(r["records_used"], 50)
        self.assertEqual(r["records_found"], 81)
        self.assertNotIn("late", r["jsonSchema"]["properties"])

    def test_csv_and_jsonl_and_path(self):
        r = lite.guess("id,name\n1,Ann\n2,Bo\n")
        self.assertEqual(r["jsonSchema"]["properties"]["id"]["type"], "integer")
        r = lite.guess('{"a":1}\n{"a":2}\n')
        self.assertEqual(r["records_used"], 2)
        r = lite.guess(json.dumps({"data": {"items": [{"a": 1}, {"a": 2}]}}), path="data.items")
        self.assertEqual(r["records_used"], 2)

    def test_bad_input_is_a_plain_error(self):
        for bad in ("", "{broken,,", "just words"):
            with self.assertRaises(ValueError):
                lite.guess(bad)

    def test_no_paid_features_in_free_file(self):
        for word in ("def typescript_code", "def zod_code", "def strict_schema", "def drift("):
            self.assertNotIn(word, open(os.path.join(ROOT, "schema_guess_lite.py")).read())

    def test_pydantic_code_validates_samples(self):
        try:
            import pydantic, types  # noqa: F401
        except ImportError:
            self.skipTest("pydantic not installed")
        r = lite.guess(open(CUST).read(), "Customer")
        mod = types.ModuleType("gen_cust")
        sys.modules["gen_cust"] = mod
        exec(compile(r["pydantic"], "gen.py", "exec"), mod.__dict__)
        for rec in json.load(open(CUST)):
            mod.Customer.model_validate(rec)


class Cli(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, os.path.join(ROOT, "schema_guess_lite.py"), *args], input=stdin,
                              capture_output=True, text=True, cwd=ROOT)

    def test_json_output_and_stdin(self):
        p = self.run_cli("-", "--json", "-n", "Thing", stdin='[{"a": 1}]')
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out[0]["name"], "Thing")

    def test_saves_three_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.run_cli(CUST, "-o", d, "-q")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(sorted(os.listdir(d)), ["customers.models.py", "customers.schema.json", "customers.typed_dicts.py"])
            self.assertIn("class Customers(BaseModel)", open(os.path.join(d, "customers.models.py")).read())

    def test_print_one(self):
        p = self.run_cli(CUST, "--print", "pydantic")
        self.assertIn("class Customers(BaseModel):", p.stdout)

    def test_errors_exit_1(self):
        p = self.run_cli("/no/such/file.json")
        self.assertEqual(p.returncode, 1)
        self.assertIn("error:", p.stderr)
        p = self.run_cli("-", stdin="{nope")
        self.assertEqual(p.returncode, 1)

    def test_version_and_help(self):
        self.assertIn("schema-guess-lite", self.run_cli("--version").stdout)
        self.assertEqual(self.run_cli("--help").returncode, 0)


if __name__ == "__main__":
    unittest.main()
