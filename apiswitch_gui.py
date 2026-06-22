"""
API Switch - graphical configurator for Claude Code & Codex CLI third-party APIs.

Give it a Base URL + API Key, pick the tool, click Apply.
It writes the proper config files (with timestamped backups) and can test connectivity.

Pure standard library (tkinter). Run:  python apiswitch_gui.py
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import sys

import apiswitch_core as core


APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_ICON = APP_DIR / "assets" / "api_switch.ico"
APP_ICON_PNG = APP_DIR / "assets" / "api_switch.png"


# --------------------------------------------------------------------------- #
# Theme
# --------------------------------------------------------------------------- #
class T:
    BG       = "#f4f7fb"
    SURFACE  = "#e8eef7"
    PANEL    = "#ffffff"
    PANEL2   = "#f1f5fb"
    FIELD    = "#ffffff"
    BORDER   = "#d5deec"
    BORDER2  = "#b8c7dc"
    TEXT     = "#172033"
    MUTED    = "#5f6f89"
    SUBTLE   = "#8190a8"
    ACCENT   = "#356df3"
    ACCENT_D = "#2458cf"
    GREEN    = "#0fa678"
    GREEN_D  = "#0a8b65"
    RED      = "#d92d48"
    YELLOW   = "#b7791f"
    CODEX    = "#0fa678"
    LOG_BG   = "#101827"
    LOG_TEXT = "#b7c3d8"

    FONT      = ("Segoe UI", 10)
    FONT_SM   = ("Segoe UI", 9)
    FONT_BOLD = ("Segoe UI Semibold", 10)
    FONT_H1   = ("Segoe UI Semibold", 22)
    FONT_H2   = ("Segoe UI Semibold", 12)
    FONT_CAP  = ("Segoe UI Semibold", 9)
    MONO      = ("Consolas", 9)


PRESETS = {
    "claude": {
        "title": "Claude Code",
        "subtitle": "Anthropic 兼容端点 · ~/.claude/settings.json",
        "accent": T.ACCENT,
        "models": ["opus", "sonnet", "haiku", "claude-opus-4-20250514", "claude-sonnet-4-20250514", "claude-3-5-haiku-20241022"],
        "default_model": "sonnet",
    },
    "codex": {
        "title": "Codex CLI",
        "subtitle": "OpenAI 兼容端点 · ~/.codex/config.toml",
        "accent": T.CODEX,
        "models": ["gpt-5", "gpt-5.5", "gpt-4.1", "gpt-4o", "o4-mini"],
        "default_model": "gpt-5",
    },
}

CLAUDE_AUTH_CHOICES = {
    "Bearer Token (ANTHROPIC_AUTH_TOKEN)": core.CLAUDE_AUTH_TOKEN,
    "X-Api-Key (ANTHROPIC_API_KEY)": core.CLAUDE_API_KEY,
}
CLAUDE_AUTH_LABELS = {v: k for k, v in CLAUDE_AUTH_CHOICES.items()}


class RoundButton(tk.Canvas):
    """A flat colored button with hover state."""

    def __init__(self, master, text, command, bg, fg="#0b0d12", width=120, height=40,
                 font=T.FONT_BOLD, hover=None, radius=8, outline="", **kw):
        super().__init__(master, width=width, height=height, bg=master["bg"],
                         highlightthickness=0, bd=0, cursor="hand2", **kw)
        self._bg = bg
        self._hover = hover or bg
        self._fg = fg
        self._outline = outline or bg
        self._radius = radius
        self._text = text
        self._command = command
        self._cw, self._ch = width, height
        self._enabled = True
        self._draw(bg)
        self.bind("<Enter>", lambda e: self._enabled and self._draw(self._hover))
        self.bind("<Leave>", lambda e: self._enabled and self._draw(self._bg))
        self.bind("<Button-1>", self._click)

    def _rrect(self, x1, y1, x2, y2, r, **kw):
        pts = [x1+r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y2-r, x2,y2, x2-r,y2,
               x1+r,y2, x1,y2, x1,y2-r, x1,y1+r, x1,y1]
        return self.create_polygon(pts, smooth=True, **kw)

    def _draw(self, color):
        self.delete("all")
        outline = self._outline if self._enabled else T.BORDER
        self._rrect(1, 1, self._cw-1, self._ch-1, self._radius, fill=color, outline=outline)
        self.create_text(self._cw//2, self._ch//2, text=self._text, fill=self._fg, font=T.FONT_BOLD)

    def _click(self, _e):
        if self._enabled and self._command:
            self._command()

    def set_enabled(self, on: bool):
        self._enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self._draw(self._bg if on else T.SURFACE)

    def set_text(self, text):
        self._text = text
        self._draw(self._bg if self._enabled else T.SURFACE)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("api_switch")
        self.configure(bg=T.BG)
        if APP_ICON.exists():
            try:
                self.iconbitmap(str(APP_ICON))
            except Exception:
                pass
        if APP_ICON_PNG.exists():
            try:
                self._icon_image = tk.PhotoImage(file=str(APP_ICON_PNG))
                self.iconphoto(True, self._icon_image)
            except Exception:
                pass
        self.geometry("880x760")
        self.minsize(820, 720)
        self._center()

        self.current = "claude"
        self._build_style()
        self._build_ui()
        self.switch_tool("claude")

    def _center(self):
        self.update_idletasks()
        w, h = 880, 760
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TEntry", fieldbackground=T.FIELD, background=T.FIELD,
                     foreground=T.TEXT, bordercolor=T.BORDER, insertcolor=T.TEXT,
                     lightcolor=T.BORDER, darkcolor=T.BORDER, padding=10)
        st.map("TEntry", fieldbackground=[("focus", T.FIELD)],
               bordercolor=[("focus", T.ACCENT)], lightcolor=[("focus", T.ACCENT)])
        st.configure("TCombobox", fieldbackground=T.FIELD, background=T.FIELD,
                     foreground=T.TEXT, arrowcolor=T.MUTED, bordercolor=T.BORDER,
                     lightcolor=T.BORDER, darkcolor=T.BORDER, padding=8)
        st.map("TCombobox", fieldbackground=[("readonly", T.FIELD)],
               selectbackground=[("readonly", T.FIELD)],
               selectforeground=[("readonly", T.TEXT)],
               bordercolor=[("focus", T.ACCENT)])
        self.option_add("*TCombobox*Listbox.background", T.FIELD)
        self.option_add("*TCombobox*Listbox.foreground", T.TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", "#dce7ff")
        self.option_add("*TCombobox*Listbox.selectForeground", T.TEXT)
        self.option_add("*TCombobox*Listbox.font", T.FONT)

    # -- builders ----------------------------------------------------------- #
    def _build_ui(self):
        root = tk.Frame(self, bg=T.BG)
        root.pack(fill="both", expand=True, padx=24, pady=18)

        header = tk.Frame(root, bg=T.BG)
        header.pack(fill="x")
        title_block = tk.Frame(header, bg=T.BG)
        title_block.pack(side="left", fill="x", expand=True)
        tk.Label(title_block, text="api_switch", bg=T.BG, fg=T.TEXT, font=T.FONT_H1).pack(anchor="w")

        # Tool tabs
        self._build_tabs(root)

        # Card
        self.card = tk.Frame(root, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        self.card.pack(fill="both", expand=True, pady=(14, 0))
        self._build_card(self.card)

        self.statusbar = tk.Label(root, text="", bg=T.BG, fg=T.BG, font=T.FONT_SM, anchor="w")

    def _build_tabs(self, parent):
        bar = tk.Frame(parent, bg=T.SURFACE, highlightbackground=T.BORDER, highlightthickness=1)
        bar.pack(fill="x", pady=(14, 0))
        self.tab_btns = {}
        for key in ("claude", "codex"):
            p = PRESETS[key]
            b = tk.Label(bar, text=p["title"], bg=T.SURFACE, fg=T.MUTED,
                         font=T.FONT_H2, pady=12, cursor="hand2")
            b.pack(side="left", expand=True, fill="x")
            b.bind("<Button-1>", lambda e, k=key: self.switch_tool(k))
            self.tab_btns[key] = b

    def _field_label(self, parent, text):
        tk.Label(parent, text=text, bg=T.PANEL, fg=T.MUTED, font=T.FONT_CAP).pack(
            anchor="w", pady=(11, 5))

    def _build_card(self, card):
        pad = tk.Frame(card, bg=T.PANEL)
        pad.pack(fill="both", expand=True, padx=24, pady=18)

        # Subtitle + status pill row
        head = tk.Frame(pad, bg=T.PANEL)
        head.pack(fill="x")
        self.subtitle = tk.Label(head, text="", bg=T.PANEL, fg=T.TEXT, font=T.FONT_BOLD)
        self.subtitle.pack(side="left")
        self.status_pill = tk.Label(head, text="● 未配置", bg=T.PANEL2, fg=T.MUTED,
                                    font=T.FONT_SM, padx=10, pady=4)
        self.status_pill.pack(side="right")

        # Base URL
        self._field_label(pad, "Base URL")
        self.var_url = tk.StringVar()
        ttk.Entry(pad, textvariable=self.var_url, font=T.FONT).pack(fill="x", ipady=4)

        # API Key + show toggle
        self._field_label(pad, "API Key")
        keyrow = tk.Frame(pad, bg=T.PANEL)
        keyrow.pack(fill="x")
        self.var_key = tk.StringVar()
        self.key_entry = ttk.Entry(keyrow, textvariable=self.var_key, font=T.FONT, show="•")
        self.key_entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.show_key = False
        self.eye = tk.Label(keyrow, text="显示", bg=T.PANEL2, fg=T.MUTED, font=T.FONT_SM,
                            padx=14, cursor="hand2", width=5)
        self.eye.pack(side="left", padx=(8, 0), fill="y")
        self.eye.bind("<Button-1>", lambda e: self._toggle_key())

        # Claude auth header (claude only)
        self.auth_frame = tk.Frame(pad, bg=T.PANEL)
        self._field_label(self.auth_frame, "认证方式 (Claude)")
        self.var_auth = tk.StringVar(value=CLAUDE_AUTH_LABELS[core.CLAUDE_AUTH_TOKEN])
        auth_box = ttk.Combobox(self.auth_frame, textvariable=self.var_auth, font=T.FONT,
                                state="readonly", values=list(CLAUDE_AUTH_CHOICES))
        auth_box.pack(fill="x", ipady=2)

        # Model
        self._field_label(pad, "模型 (Model)")
        modelrow = tk.Frame(pad, bg=T.PANEL)
        modelrow.pack(fill="x")
        self.var_model = tk.StringVar()
        self.model_box = ttk.Combobox(modelrow, textvariable=self.var_model, font=T.FONT, state="normal")
        self.model_box.pack(side="left", fill="x", expand=True, ipady=2)
        self.btn_models = RoundButton(modelrow, "发现模型", self.on_discover_models,
                                      bg=T.PANEL2, fg=T.TEXT, hover="#e4ebf7",
                                      width=106, height=40, outline=T.BORDER)
        self.btn_models.pack(side="left", padx=(8, 0))

        # wire_api (codex only)
        self.wire_frame = tk.Frame(pad, bg=T.PANEL)
        self._field_label(self.wire_frame, "Wire API (Codex 协议)")
        self.var_wire = tk.StringVar(value="responses")
        wb = ttk.Combobox(self.wire_frame, textvariable=self.var_wire, font=T.FONT,
                          state="readonly", values=["responses", "chat"])
        wb.pack(fill="x", ipady=2)

        # Buttons row
        btns = tk.Frame(pad, bg=T.PANEL)
        btns.pack(fill="x", pady=(24, 6))
        self.btn_test = RoundButton(btns, "测试连接", self.on_test, bg=T.PANEL2, fg=T.TEXT,
                                    hover="#e4ebf7", width=120, height=42, outline=T.BORDER)
        self.btn_test.pack(side="left")
        self.btn_apply = RoundButton(btns, "保存并应用", self.on_apply, bg=T.ACCENT, fg="#0b0d12",
                                     hover=T.ACCENT_D, width=154, height=42)
        self.btn_apply.pack(side="right")

        # Log / result area
        log_label = tk.Label(pad, text="运行日志", bg=T.PANEL, fg=T.SUBTLE, font=T.FONT_CAP)
        log_label.pack(anchor="w", pady=(10, 6))
        logwrap = tk.Frame(pad, bg=T.LOG_BG, highlightbackground="#1d2a3d", highlightthickness=1)
        logwrap.pack(fill="both", expand=True)
        self.log = tk.Text(logwrap, bg=T.LOG_BG, fg=T.LOG_TEXT, font=T.MONO, bd=0,
                           height=10, wrap="word", padx=14, pady=12, relief="flat",
                           insertbackground=T.TEXT)
        self.log.pack(fill="both", expand=True)
        self.log.configure(state="disabled")
        for tag, col in (("ok", T.GREEN), ("err", T.RED), ("warn", T.YELLOW),
                         ("info", T.MUTED), ("head", T.TEXT)):
            self.log.tag_configure(tag, foreground=col)

    # -- behavior ----------------------------------------------------------- #
    def _toggle_key(self):
        self.show_key = not self.show_key
        self.key_entry.configure(show="" if self.show_key else "•")
        self.eye.configure(text="隐藏" if self.show_key else "显示",
                           bg="#e6edf8" if self.show_key else T.PANEL2)

    def logln(self, text, tag="info"):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def clearlog(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def switch_tool(self, key):
        self.current = key
        p = PRESETS[key]
        accent = p["accent"]
        # tabs
        for k, b in self.tab_btns.items():
            active = (k == key)
            b.configure(fg=(T.TEXT if active else T.MUTED),
                        bg=(T.PANEL if active else T.SURFACE),
                        font=(T.FONT_H2 if active else T.FONT))
        self.subtitle.configure(text=p["subtitle"])
        self.model_box.configure(values=p["models"])
        # apply button color
        self.btn_apply._bg = accent
        self.btn_apply._hover = T.ACCENT_D if key == "claude" else T.GREEN_D
        self.btn_apply._fg = "#ffffff"
        self.btn_apply.set_enabled(True)
        # wire_api visibility
        if key == "codex":
            self.auth_frame.pack_forget()
            self.wire_frame.pack(fill="x", after=self.model_box.master)
        else:
            self.wire_frame.pack_forget()
            self.auth_frame.pack(fill="x", after=self.key_entry.master)
        self.refresh_status()

    def refresh_status(self):
        key = self.current
        p = PRESETS[key]
        if key == "claude":
            st = core.read_claude_status()
        else:
            st = core.read_codex_status()
        # fill fields from current config (key shown masked-friendly: real value kept)
        self.var_url.set(st.get("base_url", ""))
        self.var_key.set(st.get("key", ""))
        self.var_model.set(st.get("model", ""))
        if key == "claude":
            auth_mode = st.get("auth_mode") or core.CLAUDE_AUTH_TOKEN
            self.var_auth.set(CLAUDE_AUTH_LABELS.get(auth_mode, CLAUDE_AUTH_LABELS[core.CLAUDE_AUTH_TOKEN]))
        if key == "codex" and st.get("wire_api"):
            self.var_wire.set(st["wire_api"])

        if st.get("configured"):
            pill_bg = "#eaf0ff" if key == "claude" else "#e8f8f1"
            self.status_pill.configure(text="● 已配置", fg=p["accent"], bg=pill_bg)
            self.statusbar.configure(text="")
        else:
            self.status_pill.configure(text="● 未配置", fg=T.MUTED, bg=T.PANEL2)
            self.statusbar.configure(text="")

    # -- actions ------------------------------------------------------------ #
    def _busy(self, on, label_btn, busy_text, normal_text):
        label_btn.set_enabled(not on)
        label_btn.set_text(busy_text if on else normal_text)

    def on_test(self):
        url = self.var_url.get().strip()
        key = self.var_key.get().strip()
        model = self.var_model.get().strip()
        if not url or not key:
            messagebox.showwarning("缺少信息", "请先填写 Base URL 和 API Key")
            return
        self.clearlog()
        self.logln(f"正在测试 {PRESETS[self.current]['title']} 连接 …", "head")
        self.logln(f"  端点: {core.normalize_base_url(url)}", "info")
        self.logln(f"  密钥: {core.mask_key(key)}", "info")
        self._busy(True, self.btn_test, "测试中…", "测试连接")

        def work():
            auth_mode = CLAUDE_AUTH_CHOICES.get(self.var_auth.get(), core.CLAUDE_AUTH_TOKEN)
            res = core.test_connection(self.current, url, key, model=model or None,
                                       auth_mode=auth_mode)
            self.after(0, lambda: self._test_done(res))

        threading.Thread(target=work, daemon=True).start()

    def _test_done(self, res):
        self._busy(False, self.btn_test, "测试中…", "测试连接")
        status = res.get("status")
        tag = "ok" if res["ok"] else "err"
        head = "✓ 测试通过" if res["ok"] else "✗ 测试失败"
        self.logln(f"{head}  ({res['elapsed_ms']} ms" + (f", HTTP {status}" if status else "") + ")", tag)
        self.logln(f"  {res['detail']}", tag)

    def on_discover_models(self):
        url = self.var_url.get().strip()
        key = self.var_key.get().strip()
        if not url or not key:
            messagebox.showwarning("缺少信息", "请先填写 Base URL 和 API Key")
            return
        self.clearlog()
        self.logln(f"正在发现 {PRESETS[self.current]['title']} 可用模型 …", "head")
        self.logln(f"  端点: {core.normalize_base_url(url)}", "info")
        self._busy(True, self.btn_models, "发现中…", "发现模型")

        def work():
            auth_mode = CLAUDE_AUTH_CHOICES.get(self.var_auth.get(), core.CLAUDE_AUTH_TOKEN)
            if self.current == "codex" and self.var_wire.get() == "responses":
                res = core.discover_usable_codex_models(url, key)
            else:
                res = core.discover_models(self.current, url, key, auth_mode=auth_mode)
            self.after(0, lambda: self._discover_done(res))

        threading.Thread(target=work, daemon=True).start()

    def _discover_done(self, res):
        self._busy(False, self.btn_models, "发现中…", "发现模型")
        models = res.get("models") or []
        if models:
            self.model_box.configure(values=models)
            self.var_model.set(models[0])
            self.logln(f"✓ 发现 {len(models)} 个模型，已选择 {models[0]}", "ok")
            self.logln(f"  来源: {res.get('source', '')} · {res.get('elapsed_ms', 0)} ms", "info")
            rejected = res.get("rejected") or {}
            if rejected:
                self.logln(f"  已过滤 {len(rejected)} 个不可用模型", "warn")
        else:
            self.logln("✗ 未发现可用模型", "err")
            self.logln(f"  {res.get('detail', '')}", "err")

    def on_apply(self):
        url = self.var_url.get().strip()
        key = self.var_key.get().strip()
        model = self.var_model.get().strip()
        if not url or not key:
            messagebox.showwarning("缺少信息", "请先填写 Base URL 和 API Key")
            return
        self.clearlog()
        try:
            if self.current == "claude":
                auth_mode = CLAUDE_AUTH_CHOICES.get(self.var_auth.get(), core.CLAUDE_AUTH_TOKEN)
                res = core.configure_claude(url, key, model=model or None, auth_mode=auth_mode)
                self.logln("✓ 已写入 Claude Code 配置", "ok")
                self.logln(f"  文件: {res['path']}", "info")
                if res.get("local_path"):
                    self.logln(f"  本地覆盖: {res['local_path']}", "info")
                if res.get("backup"):
                    self.logln(f"  备份: {res['backup']}", "info")
                if res.get("backup_local"):
                    self.logln(f"  本地覆盖备份: {res['backup_local']}", "info")
                if res.get("env_set"):
                    auth_var = "ANTHROPIC_AUTH_TOKEN" if res.get("auth_mode") == core.CLAUDE_AUTH_TOKEN else "ANTHROPIC_API_KEY"
                    self.logln(f"  已同步用户级环境变量 ANTHROPIC_BASE_URL / {auth_var}", "ok")
                else:
                    self.logln("  ⚠ 用户级环境变量同步失败，settings.json 已写入", "warn")
            else:
                res = core.configure_codex(url, key, model=model or "gpt-5",
                                           wire_api=self.var_wire.get())
                self.logln("✓ 已写入 Codex CLI 配置", "ok")
                self.logln(f"  config: {res['config']}", "info")
                self.logln(f"  auth:   {res['auth']}", "info")
                if res.get("backup_config"):
                    self.logln(f"  备份: {res['backup_config']}", "info")
                if res.get("env_set"):
                    self.logln("  已设置环境变量 OPENAI_API_KEY (用户级)", "ok")
                else:
                    self.logln("  ⚠ 环境变量 OPENAI_API_KEY 设置失败，请手动设置", "err")
                self.logln("  注意: 需关闭并重新打开终端，新开的 codex 才会读到环境变量。", "warn")
            self.logln("  重启对应的 CLI 即可生效。", "warn")
        except Exception as e:  # noqa
            self.logln(f"✗ 写入失败: {e}", "err")
            messagebox.showerror("失败", str(e))
            return
        self.refresh_status()
        # offer immediate test
        self.logln("提示: 点击「测试连接」可验证密钥是否可用。", "info")


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
