"""A row of compact, clickable buttons that run a view's actions.

Buttons never take keyboard focus, so clicking one doesn't pull focus away
from the list or editor you were using.
"""

from __future__ import annotations

import ast
import inspect

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button


class Toolbar(Horizontal):
    DEFAULT_CSS = """
    Toolbar { height: 1; margin: 0 0 1 0; }
    Toolbar Button { margin-right: 1; min-width: 0; }
    Toolbar .spacer { width: 1fr; }
    """

    def __init__(self, *items: tuple[str, ...] | None, **kwargs):
        """items: (label, action, tooltip[, short_label]). None pushes the rest right.

        When the toolbar is too narrow for the full labels, every button switches
        to its short label (if given).
        """
        super().__init__(**kwargs)
        self.items = [i for i in items if i is not None]
        self._layout = items

    def compose(self) -> ComposeResult:
        for item in self._layout:
            if item is None:
                yield Horizontal(classes="spacer")
                continue
            label, action, tip = item[:3]
            button = Button(label, name=action, tooltip=tip, compact=True)
            button.can_focus = False
            yield button

    def on_resize(self) -> None:
        # each button: label + 2 padding, plus 1 margin between buttons
        needed = sum(len(item[0]) + 2 for item in self.items) + len(self.items) - 1
        short = needed > self.size.width
        for button, item in zip(self.query(Button), self.items):
            label = item[3] if short and len(item) > 3 else item[0]
            if str(button.label) != label:
                button.label = label


async def run_action_on(target, action: str) -> None:
    """Call target.action_<name>(*args) for an action string like 'move(-1)'.

    Called directly (not via run_action) so clicks work even where a key binding
    is hidden by check_action, e.g. plain-letter shortcuts while typing.
    """
    name, _, rest = action.partition("(")
    args = ast.literal_eval(f"({rest[:-1]},)") if rest else ()
    result = getattr(target, f"action_{name}")(*args)
    if inspect.isawaitable(result):
        await result


class ToolbarHost:
    """Mixin: route Toolbar button presses to this widget's actions."""

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if isinstance(event.button.parent, Toolbar) and event.button.name:
            event.stop()
            await run_action_on(self, event.button.name)
