"""Live connectivity test against the currently-configured Claude endpoint (read-only)."""
import os
import unittest
import apiswitch_core as core


class LiveConnTest(unittest.TestCase):
    def test_claude_endpoint(self):
        if os.environ.get("APISWITCH_RUN_LIVE_TESTS") != "1":
            self.skipTest("set APISWITCH_RUN_LIVE_TESTS=1 to run live endpoint tests")
        st = core.read_claude_status()
        if not st.get("configured"):
            self.skipTest("no claude config present")
        res = core.test_connection(
            "claude",
            st["base_url"],
            st["key"],
            timeout=20,
            auth_mode=st.get("auth_mode", core.CLAUDE_AUTH_TOKEN),
        )
        print("\nCLAUDE LIVE:", res)
        self.assertIn("status", res)  # call returned a structured result


if __name__ == "__main__":
    unittest.main(verbosity=2)
