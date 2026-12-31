"""Small things people ask for all day: pause the music, what song is this, a brighter screen, a word on the page, two windows side by side."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from . import apps, files, inputs, media, names, screen, sound, winapi
from .safety import Unverified

if TYPE_CHECKING:
    from typing import Any as _Base

    from .inputs import Control
else:
    _Base = object

_KEYS = {"pause": "playpause", "play": "playpause", "next": "nexttrack", "previous": "prevtrack"}
_DID = {"pause": "paused", "play": "playing", "next": "went on to the next one", "previous": "went back to the one before"}


def called(one: sound.Playing) -> str:
    return f"“{one.title[:80]}”" + (f" by {one.by[:50]}" if one.by and names.plain(one.by) not in names.plain(one.title) else "")


class Daily(_Base):
    """Mixed into the agent."""

    _played: tuple[str, str, list[str]]
    _opened: int
    _expected: int
    _apart: bool

    def _do_media(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """The player is told exactly what is wanted. The key for it only turns "playing" round, and would start what is paused."""
        control.checkpoint()
        do = str(args.get("do") or "pause")
        every = sound.players()
        now = next((p for p in every or [] if p.plays), None)
        if do == "name":
            if now is None:
                return "I cannot see that anything is playing" if every is None or sound.is_playing() else "nothing is playing now"
            return f"this is {called(now)}" if now.title else "something is playing, but it does not say what"
        if every is None or not every and sound.is_playing():  # a player that does not tell Windows about itself
            inputs.press(_KEYS[do], control)
            if do == "pause" and self._quiet_now(control) is False:
                raise Unverified("I pressed the pause key, but something still plays.")
            return _DID[do]
        if do == "pause" and now is None:
            return "nothing is playing now"
        if do == "play" and now is not None:
            return f"{called(now) if now.title else 'it'} is playing already"
        if not every:
            if do == "play" and self._played[0] and not args.get("aside"):
                return str(self._do_play({"what": self._played[0], "site": self._played[1]}, None, control))
            raise LookupError("no music or video is open. Say, for example, “play some relaxing music”")
        one = now or every[0]
        if do == "next" and not one.can_next:
            if self._played[0] and not args.get("aside"):  # this player knows no next one, but I know what was asked for
                return str(self._do_play({"another": True}, None, control))
            raise LookupError("this player has no next one. Say what you want to hear")
        if do == "previous" and not one.can_previous:
            raise LookupError("this player cannot go back to the one before")
        sound.media(do)
        ends = time.monotonic() + 3
        while time.monotonic() < ends:
            control.sleep(0.2)
            after = sound.players() or []
            plays = next((p for p in after if p.plays), None)
            if do == "pause" and plays is None:
                return _DID[do]
            if do == "play" and plays is not None:
                return f"playing {called(plays)}" if plays.title else _DID[do]
            if do in ("next", "previous") and plays is not None and plays.title and plays.title != one.title:
                return f"now playing {called(plays)}"
        if do in ("next", "previous"):
            return f"I asked the player for the {do} one; it still says {called(one)}" if one.title else _DID[do]
        raise Unverified(f"I told the player to {do}, but it did not.")

    @staticmethod
    def _quiet_now(control: Control) -> bool | None:
        """False: the PC still makes sound. None: it cannot be known."""
        if sound.volume() is None:
            return None
        control.sleep(0.6)
        return not sound.is_playing(0.5)

    def _do_mute(self, args: dict[str, Any], _: Any, control: Control) -> str:
        control.checkpoint()
        on = bool(args.get("on"))
        if (now := sound.mute(on)) is None:
            inputs.press("volumemute", control)
            return "pressed the mute key"
        if now != on:
            raise Unverified("I could not change that.")
        return "muted" if on else "the sound is on"

    def _do_volume(self, args: dict[str, Any], _: Any, control: Control) -> str:
        control.checkpoint()
        percent = min(max(int(args.get("percent") or 0), 0), 100)
        if (now := sound.set_volume(percent)) is None:
            # Each press is 2 %; from zero the result is exact on every sound card.
            inputs.tap("volumedown", 50, control)
            inputs.tap("volumeup", round(percent / 2), control)
            now = percent
        elif percent and sound.mute():
            sound.mute(False)  # who sets a volume wants to hear something
        return f"set the volume to {now}%"

    def _do_brightness(self, args: dict[str, Any], _: Any, control: Control) -> str:
        control.checkpoint()
        to = args.get("to")
        now = sound.brightness(int(args.get("change") or 0), int(to) if to is not None else None)
        if now is None:
            raise LookupError("this screen does not let itself be made brighter or darker from the PC. Please use its own buttons")
        return f"the screen is at {now}% brightness"

    def _do_screenshot(self, _: dict[str, Any], __: Any, control: Control) -> str:
        """The whole screen, at once: the cutting tool of Windows waits for a mouse."""
        control.checkpoint()
        pictures = files.place("pictures")
        place = pictures / "Screenshots" if pictures else None

        def there() -> set[str]:
            try:
                return {p.name for p in place.iterdir() if p.suffix.lower() in (".png", ".jpg") and p.stat().st_size} if place else set()
            except OSError:
                return set()

        before = there()
        inputs.press("win+printscreen", control)
        ends = time.monotonic() + 4
        while not (new := there() - before):
            if time.monotonic() > ends:
                raise Unverified("I pressed the keys for a picture of the screen, but no new picture has appeared in your Pictures folder.")
            control.sleep(0.1)
        return f"took a picture of the whole screen: “{max(new)}” in Pictures → Screenshots. You can also paste it"

    def _do_full_video(self, _: dict[str, Any], __: Any, control: Control) -> str:
        """The player's own button for it. F11 would only make the window larger, not the video."""
        observation = self._observe()
        self._expected = self._expected or observation.window.hwnd
        if button := media._button(observation, r"(?:view |play |enter )?full[ -]?screen\b"):
            self._click_element(button, media._seen(observation), control)
            return "the video fills the screen"
        self._ensure_target()
        inputs.press("f" if observation.window.process in screen.BROWSER_PROCESSES else "f11", control)
        return "pressed the key for full screen; the page shows no button for it"

    def _do_find_on_page(self, args: dict[str, Any], context: Any, control: Control) -> str:
        words = str(args.get("text") or "").strip()
        observation = context.observation if context else self._observe()
        shown = names.plain("\n".join([observation.page_text, *(t for _, t in observation.texts), *(e.name for e in observation.elements)]))
        self._ensure_target()
        inputs.press("ctrl+f", control)
        control.sleep(0.35)
        inputs.press("ctrl+a", control)
        inputs.type_text(words, control)
        inputs.press("enter", control)
        count = shown.count(names.plain(words))
        return f"found “{words}” {count} time{'s' if count != 1 else ''} in what I can read here; Enter goes to the next one" if count else f"searched this page for “{words}”; I do not see it in the part that I can read"

    def _do_side_by_side(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """Two programs or sites, each in its own window, one on each half of the screen."""
        opened: list[tuple[int, str]] = []
        if not args.get("left") and not args.get("right"):  # "these two windows": the two in front
            opened = [(w.hwnd, w.title.rsplit(" - ", 1)[-1][:40]) for w in self._windows()[:2]]
            if len(opened) < 2:
                raise LookupError("I see only one window. Name the two: “put Word and Excel side by side”")
        for side in ("left", "right") if not opened else ():
            name = str(args.get(side) or "").strip()
            control.checkpoint()
            hwnd = self._window_for(name, {h for h, _ in opened}, control)
            if not hwnd:
                raise LookupError(f"I cannot open {name}")
            opened.append((hwnd, name))
        for (hwnd, _name), side in zip(opened, ("left", "right"), strict=True):
            winapi.focus_window(hwnd, timeout=1)
            winapi.show_window(hwnd, side)
            control.sleep(0.2)
        self._opened = opened[-1][0]
        return f"{opened[0][1]} is on the left and {opened[1][1]} on the right"

    def _window_for(self, name: str, taken: set[int], control: Control) -> int:
        site = apps.site_name(name)
        if site and not self.app_index.find(name):
            before, was = self._apart, None
            self._apart = True  # a window of its own
            try:
                was = self._open_page(apps.WEB_APPS[site], None, control).hwnd
            finally:
                self._apart = before
            return was or 0
        window = apps.find_window(name, [w for w in self._windows() if w.hwnd not in taken], 0.8)
        if window is not None:
            return int(window.hwnd)
        self._do_open_app({"name": name}, None, control)
        return int(self._opened)
