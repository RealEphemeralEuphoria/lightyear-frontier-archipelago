"""Terminal adapter for the headless sidecar controller."""
from __future__ import annotations

import asyncio

from archipelago_chat import ChatInput
from sidecar import ChatEvent, StatusEvent


class TerminalSidecarAdapter:
    """Print controller events and forward stdin lines as chat input."""

    def __init__(self, controller, *, input_stream=None, output=print, show_chat=True):
        self.controller = controller
        self.input_stream = input_stream
        self.output = output
        self.show_chat = show_chat

    def handle_event(self, event) -> None:
        if isinstance(event, ChatEvent):
            if self.show_chat:
                self.output(event.text)
        elif isinstance(event, StatusEvent):
            self.output(event.text)

    async def run(self, settings=None):
        loop = asyncio.get_running_loop()
        unsubscribe = self.controller.subscribe(self.handle_event)
        reader = None
        input_task = None
        if self.show_chat:
            reader = ChatInput(stream=self.input_stream)
            reader.start(loop)

            async def pump():
                while True:
                    line = await reader.next_line()
                    if line is None:
                        self.controller.stop()
                        return
                    self.controller.send_chat(line)

            input_task = asyncio.create_task(pump())
        try:
            if settings is None:
                await self.controller.run()
            else:
                await self.controller.connect(settings)
        finally:
            if input_task is not None:
                input_task.cancel()
                await asyncio.gather(input_task, return_exceptions=True)
            if reader is not None:
                reader.close()
            unsubscribe()
