import unittest
from unittest.mock import AsyncMock, patch

from app.backpack_client import BackpackError, apply_setup_link_sync


class SetupLinkApplyTests(unittest.TestCase):
    @patch("app.backpack_client._run_remote", new_callable=AsyncMock)
    def test_setup_link_is_passed_as_one_shell_argument(self, remote):
        remote.return_value = "applied"
        result = apply_setup_link_sync(7, "backpack://2.example-link-with+symbols")
        self.assertEqual(result, "applied")
        remote.assert_awaited_once_with(
            7,
            "backpack link apply 'backpack://2.example-link-with+symbols'",
            timeout=180,
        )

    @patch("app.backpack_client._run_remote", new_callable=AsyncMock)
    def test_shell_metacharacters_are_quoted(self, remote):
        remote.return_value = "applied"
        link = "backpack://2.value; touch /tmp/not-run"
        apply_setup_link_sync(7, link)
        remote.assert_awaited_once_with(
            7,
            "backpack link apply 'backpack://2.value; touch /tmp/not-run'",
            timeout=180,
        )

    @patch("app.backpack_client._run_remote", new_callable=AsyncMock)
    def test_rejects_non_setup_link_and_control_characters(self, remote):
        for link in ("https://example.com", "backpack://bad\nlink"):
            with self.subTest(link=link):
                with self.assertRaises(BackpackError):
                    apply_setup_link_sync(7, link)
        remote.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
