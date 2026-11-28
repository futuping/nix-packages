"""Run the offline suite for packages with active GitHub Actions checks."""

from pathlib import Path
import unittest


PAUSED_TESTS = {
    "test_manage_todesk.py",
    "test_neomacs_metadata.py",
    "test_push_neomacs_cache.py",
    "test_update_neomacs.py",
    "test_update_todesk.py",
}


def load_tests(loader, _tests, _pattern):
    return unittest.TestSuite(
        loader.discover("tests", pattern=path.name)
        for path in sorted(Path("tests").glob("test*.py"))
        if path.name not in PAUSED_TESTS
    )


if __name__ == "__main__":
    unittest.main()
