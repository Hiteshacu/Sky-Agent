"""The floating panel: the symbol, a small pill to talk or type into, and a speech bubble under it."""

from __future__ import annotations

import ctypes
import time
import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import font as tkfont

from PIL import ImageTk

from . import look, winapi
from .winapi import Rect

EDGE = 18  # room for a card's shadow
DOTS = ("●", "●  ●", "●  ●  ●", "●  ●")
ACTIVE = ("working", "waiting")


class Panel:
    def __init__(self, root: tk.Tk, scale: float, on_enter: Callable[[], object], on_mic: Callable[[], object],
                 on_stop: Callable[[], object], menu: tk.Menu) -> None:
        self.root, self.scale, self.menu = root, scale, menu
        self.on_mic = on_mic
        self.state = "idle"
        self.level: Callable[[], float] = lambda: 0.0
        self.at_top = True
        self.middle, self.edge = 0, 0  # where the panel hangs: x of its middle, y of its outer edge
        self.moved = False  # the user put it somewhere
        self._turn = 0
        self._hide_at = 0.0
        self._thinking = False
        self._images: list[ImageTk.PhotoImage] = []
        self._drag: tuple[int, int, int, int] | None = None
        self.hidden = self._talking = False

        px = self.px
        self.face_size, self.pill = px(78), (px(330), px(42))
        self.pill_back = look.Picture(root)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=look.CARD)
        self.stop_button = self._icon("■", on_stop, "#d3455b", 12)
        self.more_button = self._icon("⋯", self._open_menu, look.SOFT, 14)
        self.mic_button = self._icon("🎤", on_mic, look.SOFT, 11)
        self.more_button.pack(side="right")
        self.mic_button.pack(side="right")
        middle = tk.Frame(root, bg=look.CARD)
        middle.pack(side="left", fill="both", expand=True)
        self.entry = tk.Entry(middle, font=("Segoe UI", 11), bg=look.CARD, fg=look.INK, insertbackground=look.ACCENT, relief="flat", highlightthickness=0, bd=0)
        self.entry.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.entry.bind("<Return>", lambda _: on_enter())
        self.entry.bind("<Escape>", lambda _: self.entry.delete(0, "end"))
        # What is going on is written in the pill itself, until the user clicks into it.
        self.hint = tk.Label(middle, font=("Segoe UI", 11), bg=look.CARD, fg=look.SOFT, anchor="w", cursor="xterm")
        self.hint.bind("<Button-1>", lambda _: self.focus())
        self.entry.bind("<FocusIn>", lambda _: self._show_hint())
        self.entry.bind("<FocusOut>", lambda _: self._show_hint())
        self.entry.bind("<KeyRelease>", lambda _: self._show_hint())

        self.bubble_back = look.Picture(root)
        self.bubble = tk.Toplevel(root, bg=look.CARD)
        self.bubble.overrideredirect(True)
        self.bubble.attributes("-topmost", True)
        self.bubble.withdraw()
        wrap = px(360)
        self.said = tk.Label(self.bubble, font=("Segoe UI", 9), bg=look.CARD, fg=look.FAINT, wraplength=wrap, justify="left", anchor="w")
        self.words = tk.Label(self.bubble, font=("Segoe UI Semibold", 12), bg=look.CARD, fg=look.INK, wraplength=wrap, justify="left", anchor="w")
        self.long = tk.Text(self.bubble, font=("Segoe UI", 11), bg="#f6f5fc", fg=look.INK, relief="flat", wrap="word", highlightthickness=0, width=46, height=12, padx=px(8), pady=px(6), cursor="arrow")
        self.buttons = tk.Frame(self.bubble, bg=look.CARD)
        for widget in (self.bubble, self.said, self.words):
            widget.bind("<Enter>", lambda _: self._stay())
            widget.bind("<Button-1>", lambda _: self.hide_bubble() if not self.buttons.winfo_ismapped() else None)

        self.face = look.Picture(root, through=False)
        self.face.window.configure(cursor="hand2")
        self.face.window.bind("<ButtonPress-1>", self._press)
        self.face.window.bind("<B1-Motion>", self._move)
        self.face.window.bind("<ButtonRelease-1>", self._release)
        self.face.window.bind("<Button-3>", lambda _: self._open_menu())

        self.pointer = look.Picture(root)
        self.pointer_on = False
        self._clicked = 0.0
        root.update_idletasks()
        look.quiet(root)
        look.quiet(self.bubble)
        self.go_home()
        self._animate()

    def px(self, value: float) -> int:
        return round(value * self.scale)

    def _icon(self, text: str, command: Callable[[], object], color: str, size: int) -> tk.Label:
        label = tk.Label(self.root, text=text, font=("Segoe UI Symbol" if text != "🎤" else "Segoe UI Emoji", size), bg=look.CARD, fg=color, cursor="hand2", padx=self.px(5))
        label.bind("<Button-1>", lambda _: command())
        return label

    # ------------------------------------------------------------------- place

    def go_home(self) -> None:
        """To the top in the middle of the screen the user works on."""
        with winapi.physical_pixels():
            info = winapi.MonitorInfo(cbSize=ctypes.sizeof(winapi.MonitorInfo))
            near = winapi.foreground_window() or look.frame(self.root)
            winapi.user32.GetMonitorInfoW(winapi.user32.MonitorFromWindow(near, 2), ctypes.byref(info))
        self.work = info.rcWork
        self.at_top, self.moved = True, False
        self.middle, self.edge = (self.work.left + self.work.right) // 2, self.work.top + self.px(4)
        self.arrange()

    def arrange(self) -> None:
        """Put the parts below each other (or above, when the panel is at the bottom)."""
        px, size = self.px, self.face_size
        width, height = self.pill
        x = self.middle - width // 2
        if self.at_top:
            face, pill = self.edge, self.edge + size - px(6)
            bubble = pill + height + px(9)
        else:
            face = self.edge - size
            pill = face - height + px(6)
            bubble = pill - px(9)
        if self.hidden:
            self.pill_back.hide()
            self.root.withdraw()
        else:
            self.pill_back.show(look.card(width, height, height // 2, EDGE), x - EDGE, pill - EDGE)
            self.root.geometry(f"{width - px(28)}x{height - px(10)}+{x + px(16)}+{pill + px(5)}")
            self.root.deiconify()
        if self._talking:
            w, h = self.bubble.winfo_reqwidth() + px(34), self.bubble.winfo_reqheight() + px(26)
            top = bubble if self.at_top else bubble - h
            left = min(max(self.middle - w // 2, self.work.left + 4), self.work.right - w - 4)
            self.bubble_back.show(look.card(w, h, px(20), EDGE), left - EDGE, top - EDGE)
            self.bubble.geometry(f"{w - px(34)}x{h - px(26)}+{left + px(17)}+{top + px(13)}")
            self.bubble.deiconify()
            self.bubble.lift()
        self._face_at = (self.middle - size // 2, face)
        self._draw_face()
        self.root.lift()

    def area(self) -> list[Rect]:
        """What the panel covers, so that nothing is clicked or drawn beneath it."""
        parts = [Rect(self._face_at[0], self._face_at[1], self._face_at[0] + self.face_size, self._face_at[1] + self.face_size)]
        for window in (self.root, self.bubble):
            if window.winfo_ismapped():
                x, y = window.winfo_rootx(), window.winfo_rooty()
                pad = self.px(16)
                parts.append(Rect(x - pad, y - pad, x + window.winfo_width() + pad, y + window.winfo_height() + pad))
        return parts

    def make_way(self, x: int, y: int) -> None:
        """Go to the other end of the screen if the agent is about to work below the panel."""
        if any(r.contains(x, y) for r in self.area()):
            self.at_top = not self.at_top
            self.edge = self.work.top + self.px(4) if self.at_top else self.work.bottom - self.px(4)
            self.arrange()

    def _press(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        self._drag = (event.x_root, event.y_root, self.middle, self.edge)
        self._dragged = False

    def _move(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self._drag is None:
            return
        x, y, middle, edge = self._drag
        if self._dragged or abs(event.x_root - x) + abs(event.y_root - y) > self.px(6):
            self._dragged = self.moved = True
            self.middle, self.edge = middle + event.x_root - x, edge + event.y_root - y
            self.arrange()

    def _release(self, _: object) -> None:
        if self._drag and not self._dragged:
            if self.hidden:
                self.fold(False)
            else:
                self.on_mic()
        self._drag = None

    def fold(self, hidden: bool) -> None:
        """Only the symbol stays; a click on it brings the rest back."""
        self.hidden = hidden
        if hidden:
            self.hide_bubble()
        self.arrange()

    def _open_menu(self) -> None:
        x, y = self.root.winfo_rootx() + self.root.winfo_width() - self.px(40), self.root.winfo_rooty() + self.px(36)
        self.menu.tk_popup(x, y)

    # -------------------------------------------------------------------- words

    def focus(self) -> None:
        self.fold(False) if self.hidden else None
        self.root.focus_force()
        self.entry.focus_set()

    def _show_hint(self) -> None:
        if self.entry.get() or self.root.focus_get() is self.entry:
            self.hint.place_forget()
        else:
            self.hint.place(relx=0, rely=0, relwidth=1, relheight=1)

    def status(self, text: str) -> None:
        """One short line in the pill."""
        font = tkfont.Font(font=self.hint.cget("font"))
        room = self.pill[0] - self.px(28 + (112 if self.stop_button.winfo_ismapped() else 84))
        text = " ".join(text.split())
        if font.measure(text) > room:
            while text and font.measure(text + "…") > room:
                text = text[:-1]
            text += "…"
        self.hint.configure(text=text)
        self._show_hint()

    def say(self, text: str, said: str | None = None, bad: bool = False, seconds: float | None = None,
            buttons: Sequence[tuple[str, Callable[[], object], bool]] = ()) -> None:
        """Show words in the bubble. ``buttons``: text, action, main one; the bubble stays while they are there."""
        self._thinking = text == "…"
        if said is not None:
            self.said.configure(text=said)
        whole = text if buttons and (len(text) > 420 or text.count("\n") > 11) else ""  # what is approved is always shown in full
        if whole:
            text = "Please read all of it (scroll with the wheel):"
        elif len(text) > 700:
            text = text[:700].rsplit(" ", 1)[0] + " …"
        self.words.configure(text=DOTS[0] if self._thinking else text, fg="#c2334d" if bad else look.ACCENT if self._thinking else look.INK)
        for widget in (self.said, self.words, self.long, self.buttons):
            widget.pack_forget()
        for old in self.buttons.winfo_children():
            old.destroy()
        self._images.clear()
        if self.said.cget("text"):
            self.said.pack(fill="x", anchor="w")
        self.words.pack(fill="x", anchor="w")
        self.words.configure(width=6 if self._thinking else 0)
        if whole:
            self.long.configure(state="normal")
            self.long.delete("1.0", "end")
            self.long.insert("1.0", whole)
            self.long.configure(state="disabled")
            self.long.pack(fill="x", pady=(self.px(8), 0))
        if buttons:
            self.buttons.pack(fill="x", pady=(self.px(10), 0))
            for label, action, main in buttons:
                self._button(label, action, main)
        reading = 5 + len(text) / 14 if seconds is None else seconds
        self._hide_at = 0.0 if buttons or self._thinking or not reading else time.monotonic() + reading
        if self.hidden:
            self.hidden = False
        self.bubble.update_idletasks()
        self._talking = True
        self.arrange()

    def _button(self, label: str, action: Callable[[], object], main: bool) -> None:
        font = tkfont.Font(family="Segoe UI Semibold", size=10)
        width, height = font.measure(label) + self.px(34), self.px(32)
        image = ImageTk.PhotoImage(look.plate(width, height, look.ACCENT if main else "#ece9f8"))
        self._images.append(image)
        button = tk.Label(self.buttons, text=label, image=image, compound="center", font=font, bg=look.CARD, fg="white" if main else look.INK, cursor="hand2", bd=0)
        button.bind("<Button-1>", lambda _: action())
        button.pack(side="left", padx=(0, self.px(8)))

    def relabel(self, index: int, text: str) -> None:
        children = self.buttons.winfo_children()
        if index < len(children):
            children[index]["text"] = text

    def hide_bubble(self) -> None:
        self._thinking = self._talking = False
        self._hide_at = 0.0
        self.said.configure(text="")
        self.bubble.withdraw()
        self.bubble_back.hide()

    def _stay(self) -> None:
        if self._hide_at:
            self._hide_at = max(self._hide_at, time.monotonic() + 8)

    # --------------------------------------------------------------- symbol, pointer

    def set_state(self, state: str) -> None:
        self.state = state
        busy = state in (*ACTIVE, "paused", "confirm")
        if busy and not self.stop_button.winfo_ismapped():
            self.stop_button.pack(side="right", before=self.mic_button)
        elif not busy and self.stop_button.winfo_ismapped():
            self.stop_button.pack_forget()
        self._draw_face()

    def listening(self, on: bool) -> None:
        self.mic_button.configure(fg=look.ACCENT if on else look.SOFT)

    def _draw_face(self) -> None:
        loud = min(8, round(self.level() * 8))
        if self.state in ACTIVE:
            image = look.avatar(self.face_size, 0, self._turn % 24)
        else:
            image = look.avatar(self.face_size, loud, -1, self.state == "paused")
        self.face.show(image, *self._face_at)

    def click(self) -> None:
        """The agent's pointer clicks: a ring runs out from its tip."""
        self._clicked = time.monotonic()

    def _draw_pointer(self) -> None:
        if not self.pointer_on:
            self.pointer.hide()
            return
        size = self.px(46)
        age = time.monotonic() - self._clicked
        x, y = winapi.cursor_pos()
        self.pointer.show(look.pointer(size, int(age / 0.07) + 1 if age < 0.42 else 0), x - size // 4, y - size // 4)

    def _animate(self) -> None:
        """Fast only while something moves, so that it costs an old laptop nothing."""
        now = time.monotonic()
        active = self.state in ACTIVE
        if active:
            tick = int(now * 14)
            if tick != self._turn:
                self._turn = tick
                self._draw_face()
        elif self.state == "listening":
            self._draw_face()
        self._draw_pointer()
        if self._thinking:
            dots = DOTS[int(now * 3) % len(DOTS)]
            if self.words.cget("text") != dots:
                self.words.configure(text=dots)
        if self._hide_at and now > self._hide_at:
            self.hide_bubble()
        self.root.after(16 if self.pointer_on else 60 if active or self.state == "listening" or self._thinking else 250, self._animate)
