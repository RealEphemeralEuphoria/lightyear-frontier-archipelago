"""Bridge between the headless sidecar controller and the in-game HUD mailbox."""
from __future__ import annotations

import asyncio
from collections import deque

from archipelago_chat import redact_server_address
from sidecar import ChatEvent, StatusEvent
from ui_ipc import UIMailbox


class UIBridge:
    def __init__(self, controller, mailbox: UIMailbox, *, history: int = 40, poll_interval: float = 0.1,
                 default_server: str = '', default_slot: str = ''):
        self.controller = controller
        self.mailbox = mailbox
        self.messages = deque(maxlen=history)
        self.poll_interval = poll_interval
        self.login = False
        self.status_state = 'info'
        self.status_text = 'Starting Archipelago...'
        self.default_server = default_server
        self.default_slot = default_slot
        self.last_error = ''
        self.message_seq = 0
        self.ever_connected = False
        self._unsubscribe = controller.subscribe(self.handle_event)

    def close(self):
        self._unsubscribe()

    def publish(self):
        self.mailbox.publish(
            status_state=self.status_state,
            status_text=self.status_text,
            login=self.login,
            default_server=self.default_server,
            default_slot=self.default_slot,
            world_id=getattr(self.controller, 'world_id', '') or '',
            messages=list(self.messages),
            message_seq=self.message_seq,
        )

    def load_saved_defaults(self):
        settings = None
        world_id = getattr(self.controller, 'world_id', None)
        if world_id:
            try:
                settings = self.controller.settings_store.load(world_id)
            except ValueError:
                settings = None
        if settings is not None:
            self.default_server = redact_server_address(settings.server)
            self.default_slot = settings.slot
        else:
            self.default_server = ''
            self.default_slot = ''

    def handle_event(self, event):
        if isinstance(event, ChatEvent):
            text = str(event.text).replace('\t', ' ').replace('\r', ' ').replace('\n', ' ')
            self.messages.append(text)
            self.message_seq += 1
            self.publish()
            return
        if not isinstance(event, StatusEvent):
            return
        state = event.state
        text = str(event.text)
        self.status_state = state
        self.status_text = text
        if state == 'world_changed':
            self.messages.clear()
            self.message_seq = 0
            self.login = False
            self.default_server = ''
            self.default_slot = ''
            self.last_error = ''
            self.ever_connected = False
            self.status_state = 'connecting'
            self.mailbox.clear_requests()
        elif state == 'validation_error':
            self.login = True
            self.last_error = text
        elif state == 'needs_connection':
            self.login = True
            self.load_saved_defaults()
            if self.last_error:
                suffix = ' Check whether the room address changed.' if self.default_server else ''
                self.status_text = self.last_error + suffix
        elif state == 'connecting' or state == 'info':
            if text.startswith('Connecting to') or text.startswith('Preparing game gates'):
                self.login = False
        elif state == 'connected':
            self.ever_connected = True
            self.login = False
            self.last_error = ''
            self.load_saved_defaults()
        elif state == 'error':
            if self.controller.world_id is None:
                self.status_state = 'connecting'
                self.status_text = 'Waiting for game world...'
                self.login = False
            else:
                self.status_state = 'error'
                self.load_saved_defaults()
                if not self.ever_connected:
                    self.login = True
                    self.last_error = text
        elif state == 'stopped':
            self.login = False
        self.publish()

    def handle_request(self, request) -> None:
        kind = request[0]
        if kind == 'connect':
            _, server, slot, password = request[:4]
            self.last_error = ''
            ok = self.controller.request_connection(
                server, slot, password or None,
                checkpoint_seconds=30, manual_save=False,
            )
            if ok:
                self.login = False
                self.publish()
        elif kind == 'say':
            _, text = request[:2]
            self.controller.send_chat(text)

    def drain_requests(self) -> None:
        for request in self.mailbox.read_requests():
            self.handle_request(request)

    async def poll_requests(self):
        self.mailbox.ensure()
        while True:
            self.drain_requests()
            await asyncio.sleep(self.poll_interval)
