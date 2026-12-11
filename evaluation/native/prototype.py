"""Optional isolated ctypes experiment; never imported by the gateway."""
import ctypes

from kavach_prerouter.document_worker import validate_text


class Validator:
    def __init__(self, library=None):
        self.native = None
        if library:
            try:
                fn = ctypes.CDLL(str(library)).kavach_validate_ascii
                fn.argtypes = (ctypes.c_char_p, ctypes.c_size_t, ctypes.c_bool)
                fn.restype = ctypes.c_int
                self.native = fn
            except (OSError, AttributeError):
                pass

    def validate(self, text, *, pdf=False):
        if self.native is None or not text.isascii():
            return validate_text(text, pdf=pdf)
        encoded = text.encode("ascii")
        status = self.native(encoded, len(encoded), pdf)
        if status == 0:
            raise ValueError("Expected non-empty text")
        if status != 1:
            return validate_text(text, pdf=pdf)
        return text
