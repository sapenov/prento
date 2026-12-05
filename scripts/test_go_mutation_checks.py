import unittest

import go_mutation_checks as mutation


class MutationHarnessTest(unittest.TestCase):
    def test_baseline_must_run_the_expected_test(self):
        mutation.validate_baseline(0, '--- PASS: TestFoo (0.00s)\nPASS\n', 'TestFoo')
        for code, output in ((1, '--- PASS: TestFoo (0.00s)'), (0, 'testing: warning: no tests to run\nPASS')):
            with self.subTest(code=code, output=output), self.assertRaises(ValueError):
                mutation.validate_baseline(code, output, 'TestFoo')

    def test_replacement_requires_unique_site(self):
        self.assertEqual(mutation.replace_once('abc', 'b', 'x'), 'axc')
        for source in ('abc', 'bb'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                mutation.replace_once(source, 'z' if source == 'abc' else 'b', 'x')

    def test_only_intended_test_assertion_counts(self):
        good = '--- FAIL: TestFoo (0.00s)\n    x_test.go:7: intended assertion\nFAIL\nFAIL\tpackage\t0.01s\n'
        mutation.validate_failure(1, good, 'TestFoo', 'intended assertion')
        for code, output in ((0, good), (2, good), (1, good.replace('intended assertion', 'other')),
                             (1, good + 'panic: unrelated\n'),
                             (1, '# package\nbuild failed\n'),
                             (1, good.replace('TestFoo', 'TestOther'))):
            with self.subTest(code=code, output=output), self.assertRaises(ValueError):
                mutation.validate_failure(code, output, 'TestFoo', 'intended assertion')


if __name__ == '__main__':
    unittest.main()
