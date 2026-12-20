import unittest
from app.main import fts_query

class SearchQueryTests(unittest.TestCase):
    def test_plain_words_are_tokenized(self):
        self.assertEqual(fts_query('red fox'), '"red" AND "fox"')

    def test_unicode_and_hyphens_are_preserved(self):
        self.assertEqual(fts_query('café night-sky'), '"café" AND "night-sky"')

    def test_fts_operators_are_not_executable(self):
        self.assertEqual(fts_query('OR NOT (cat)'), '"OR" AND "NOT" AND "cat"')

    def test_punctuation_only_is_empty(self):
        self.assertEqual(fts_query('!? # +'), '')

if __name__ == '__main__':
    unittest.main()


def test_private_literal_url_is_rejected():
    from app.main import norm
    assert norm('http://127.0.0.1/private') is None
    assert norm('http://10.0.0.2/private') is None


def test_public_host_rejects_loopback_dns(monkeypatch):
    import socket
    from app.main import public_host
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 80))
    ])
    assert public_host('https://example.invalid/image.jpg') is False


def test_strict_int_rejects_fractional_and_boolean_values():
    from app.main import strict_int
    assert strict_int("4") == 4
    import pytest
    with pytest.raises(ValueError):
        strict_int(2.5)
    with pytest.raises(ValueError):
        strict_int(True)
