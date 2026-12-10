import csv
import io
import unittest

from app.review_data import COLUMNS, admin_rows, csv_bytes, imported_csv_export, spreadsheet_csv_bytes
from login_helper import review


def read_rows(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))


class ReviewExportsTest(unittest.TestCase):
    def test_report_keeps_formula_leading_text_literal_without_mutating_rows(self):
        values = ("=1+1", "  +2", "- review", "@ note", "\ttext", "\ntext", "＝3", "normal, quoted text")
        reviews = [review(index, value) for index, value in enumerate(values, 1)]
        rows = admin_rows(reviews)
        report_rows = read_rows(spreadsheet_csv_bytes(COLUMNS, rows))

        self.assertEqual(report_rows[0], COLUMNS)
        self.assertEqual([row[3] for row in rows], list(reversed(values)))
        self.assertEqual(
            {row[0]: row[3] for row in report_rows[1:]},
            {f"#{index}": "'" + value if index < len(values) else value
             for index, value in enumerate(values, 1)},
        )

    def test_import_export_escapes_each_cell_and_leaves_original_csv_unchanged(self):
        header = ["review_text", "=header"]
        rows = [("=1,2", "quoted\ntext"), ("normal", "@extra")]
        original = csv_bytes(header, rows)
        self.assertEqual(read_rows(imported_csv_export(original)), [
            ["review_text", "'=header"], ["'=1,2", "quoted\ntext"], ["normal", "'@extra"],
        ])
        self.assertEqual(read_rows(original), [header, *map(list, rows)])

    def test_glossary_counts_unicode_and_ascii_spellings_as_one_term(self):
        self.assertEqual(admin_rows([review(1, "WİFİ and WiFi")])[0][7], 1)
