"""Test runner that isolates the §63 public-response cache.

The production cache is process-local LocMem. TestCase rollbacks do
not clear it, so a public page/API response cached by one test would
leak into the next test's rolled-back database. Clearing the cache
at the start of every test keeps each test honest without disabling
the cache (the §63 tests exercise the real backend).
"""
import unittest

from django.core.cache import cache
from django.test.runner import DiscoverRunner


class _CacheClearingResult(unittest.TextTestResult):
    def startTest(self, test):
        cache.clear()
        return super().startTest(test)


class _CacheClearingRunner(unittest.TextTestRunner):
    resultclass = _CacheClearingResult


class CacheIsolatingTestRunner(DiscoverRunner):
    test_runner = _CacheClearingRunner
