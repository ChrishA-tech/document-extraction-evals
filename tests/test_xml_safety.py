"""Feeds come from the network, so entity attacks are refused."""

import unittest

from document_extraction_evals.client import SourceDataError, parse_atom


class EntityAttackTest(unittest.TestCase):
    def test_a_doctype_is_refused_before_parsing(self):
        attack = '<!DOCTYPE x [<!ENTITY a "aaaa">]><feed>&a;</feed>'
        for payload in (attack, attack.encode()):
            with self.assertRaisesRegex(SourceDataError, "DOCTYPE"):
                parse_atom(payload)


if __name__ == "__main__":
    unittest.main()
