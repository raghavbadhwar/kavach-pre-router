"""Prototype equivalence; pass KAVACH_NATIVE_LIB to test an actual build."""
import os
import random
import unittest

from evaluation.native.prototype import Validator
from kavach_prerouter.document_worker import validate_text


def result(fn, text, pdf):
    try:
        return ("ok", fn(text, pdf=pdf))
    except ValueError as error:
        return ("error", str(error))


class TestValidation(unittest.TestCase):
    def test_parity_and_fallback(self):
        missing = Validator('/no/such/kavach-validator.so')
        self.assertIsNone(missing.native)
        library = os.environ.get('KAVACH_NATIVE_LIB')
        validator = Validator(library)
        if library:
            self.assertIsNotNone(validator.native)
            # The native boundary itself must request fallback for non-ASCII bytes.
            self.assertEqual(validator.native(b"\xc3\xa9", 2, False), -1)
        rng = random.Random(1729)
        cases = ["", " \t\n\r\f", "English", "नमस्ते", "é\u200b", "\ud800"]
        cases += [prefix + chr(i) + suffix for i in range(160)
                  for prefix, suffix in (("", ""), ("before", "after"))]
        cases += [''.join(chr(rng.randrange(128)) for _ in range(rng.randrange(256))) for _ in range(1000)]
        for pdf in (False, True):
            for text in cases:
                self.assertEqual(result(validator.validate, text, pdf), result(validate_text, text, pdf))
                self.assertEqual(result(missing.validate, text, pdf), result(validate_text, text, pdf))


if __name__ == '__main__':
    unittest.main()
