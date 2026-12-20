#!/usr/bin/env python3
"""Stub sidecar for checking the native HUD panel without a real server."""
from __future__ import annotations

import argparse
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
from ui_ipc import UIMailbox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ui-dir', type=pathlib.Path, default=ROOT / 'data/runtime/ui')
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    mailbox = UIMailbox(args.ui_dir)
    messages = ['Stub sidecar connected.', 'Type a message in game and press Enter.']
    mailbox.publish(status_state='connected', status_text='Connected as Stub (Esc pauses and opens chat)',
                    login=False, default_server='ws://localhost:38281', default_slot='Kirin', messages=messages)
    print('Stub state written to', mailbox.state_path, flush=True)
    if args.once:
        return
    while True:
        for request in mailbox.read_requests():
            if request[0] == 'say':
                messages.append('You: ' + request[1])
                print('say:', request[1], flush=True)
            elif request[0] == 'connect':
                print('connect request for slot', request[2], flush=True)
        mailbox.publish(status_state='connected', status_text='Connected as Stub (Esc pauses and opens chat)',
                        login=False, default_server='ws://localhost:38281', default_slot='Kirin', messages=messages[-20:])
        time.sleep(0.2)


if __name__ == '__main__':
    main()
