"""Render the GUI to a PNG so we can visually verify the design without an interactive session."""

import apiswitch_gui as g


def grab(app, path):
    app.update()
    app.update_idletasks()
    try:
        from PIL import ImageGrab  # type: ignore
        x = app.winfo_rootx()
        y = app.winfo_rooty()
        w = app.winfo_width()
        h = app.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        img.save(path)
        return True
    except Exception as e:
        print("PIL grab unavailable:", e)
        return False


def main():
    app = g.App()
    app.update()
    app.update_idletasks()
    ok1 = grab(app, "preview_claude.png")
    app.switch_tool("codex")
    app.var_url.set("https://api.example.com")
    app.var_key.set("demo-key-1234567890abcdef")
    app.update()
    app.update_idletasks()
    ok2 = grab(app, "preview_codex.png")
    app.destroy()
    print("captured:", ok1, ok2)


if __name__ == "__main__":
    main()
