"""Headless smoke test: build the whole GUI, force a layout pass, exercise tool switching
and the log helpers without opening an interactive window. Verifies no Tk errors."""
import unittest

import apiswitch_gui as g


class GuiSmokeTest(unittest.TestCase):
    def test_build_switch_log(self):
        app = g.App()
        try:
            app.update_idletasks()  # force geometry/layout

            # exercise switching
            app.switch_tool("codex")
            self.assertEqual(app.current, "codex")
            self.assertEqual(app.wire_frame.winfo_manager(), "pack",
                             "wire_api frame should show for codex")
            self.assertEqual(app.auth_frame.winfo_manager(), "",
                             "auth frame should hide for codex")

            app.switch_tool("claude")
            self.assertEqual(app.current, "claude")
            self.assertEqual(app.wire_frame.winfo_manager(), "",
                             "wire_api frame should hide for claude")
            self.assertEqual(app.auth_frame.winfo_manager(), "pack",
                             "auth frame should show for claude")

            # log helpers
            app.clearlog()
            app.logln("hello", "ok")
            app.logln("warn", "warn")
            content = app.log.get("1.0", "end").strip()
            self.assertIn("hello", content)
            self.assertIn("warn", content)

            # toggle key visibility
            app._toggle_key()
            self.assertEqual(app.key_entry.cget("show"), "")
            app._toggle_key()
            self.assertEqual(app.key_entry.cget("show"), "•")

            # buttons present
            self.assertIsNotNone(app.btn_apply)
            self.assertIsNotNone(app.btn_test)

            app.update_idletasks()
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
