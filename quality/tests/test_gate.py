import importlib.util
import pathlib
import unittest

SPEC = importlib.util.spec_from_file_location('gate', pathlib.Path(__file__).parents[1] / 'gate.py')
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)

class GateTests(unittest.TestCase):
    def test_equal_totals_new_id_fails(self):
        self.assertEqual(gate.compare({'old'}, {'new'}, {}), ['new'])
    def test_explicit_approval(self):
        self.assertEqual(gate.compare({'old'}, {'new'}, {'new': 'Reviewed: ticket 123'}), [])
    def test_empty_approval_rejected(self):
        with self.assertRaises(ValueError):
            gate.compare(set(), {'new'}, {'new': ''})
    def test_missing_reports_fail(self):
        with self.assertRaises((ValueError, FileNotFoundError)):
            gate.collect(pathlib.Path('/nonexistent'), pathlib.Path('/nonexistent'))

if __name__ == '__main__':
    unittest.main()

class ReportParserTests(unittest.TestCase):
    def parse(self, content, tag):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'report.xml'
            p.write_text(content)
            return gate.xml(p, tag)
    def test_pmd_processing_error(self):
        with self.assertRaises(ValueError):
            self.parse('<pmd><error filename="A.java" msg="parse failed"/></pmd>', 'pmd')
    def test_pmd_config_error(self):
        with self.assertRaises(ValueError):
            self.parse('<pmd><configerror rule="X"/></pmd>', 'pmd')
    def test_cpd_processing_error(self):
        with self.assertRaises(ValueError):
            self.parse('<pmd-cpd><processingError/></pmd-cpd>', 'pmd-cpd')
    def test_spotbugs_missing_class(self):
        with self.assertRaises(ValueError):
            self.parse('<BugCollection><Errors><MissingClass>X</MissingClass></Errors></BugCollection>', 'BugCollection')
    def test_checkstyle_parser_error(self):
        with self.assertRaises(ValueError):
            self.parse('<checkstyle><file><error source="com.puppycrawl.tools.checkstyle.TreeWalker" message="parse error"/></file></checkstyle>', 'checkstyle')
    def test_truncated_xml(self):
        with self.assertRaises(gate.ET.ParseError):
            self.parse('<pmd><file>', 'pmd')
    def test_wrong_report(self):
        with self.assertRaises(ValueError):
            self.parse('<html/>', 'pmd')
    def test_duplicate_ids(self):
        with self.assertRaises(ValueError):
            gate.ids([{'id': 'same'}, {'id': 'same'}])
