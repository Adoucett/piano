"""WebSocket bridge between the browser and the Nord MIDI I/O.

Incoming direction (Nord -> browser):
    The lifespan task subscribes a per-connection asyncio.Queue to the
    shared MidiHub. Every event the listener pushes (note_on/note_off/
    sustain/cc) is forwarded as JSON to the client.

Outgoing direction (browser -> Nord):
    The client can send JSON commands to dispatch through the output router.
    Recognized shapes:
        {"kind": "note_on", "pitch": 60, "velocity": 80, "channel": 0}
        {"kind": "note_off", "pitch": 60, "channel": 0}
        {"kind": "sustain", "pressed": true, "channel": 0}
        {"kind": "cc", "controller": 67, "value": 64, "channel": 0}
        {"kind": "all_notes_off", "channel": 0}
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect


log = logging.getLogger("nordlm.backend.midi_ws")

router = APIRouter()


@router.websocket("/ws/midi")
async def midi_websocket(ws: WebSocket) -> None:
    await ws.accept()

    hub = ws.app.state.midi_hub
    router_out = ws.app.state.midi_router

    queue = hub.subscribe()

    sender_task = asyncio.create_task(_drain(queue, ws))
    try:
        while True:
            try:
                raw = await ws.receive_text()
            except WebSocketDisconnect:
                break
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            _dispatch_outgoing(payload, router_out)
    finally:
        hub.unsubscribe(queue)
        sender_task.cancel()
        try:
            await sender_task
        except (asyncio.CancelledError, Exception):
            pass
        try:
            await ws.close()
        except Exception:
            pass


async def _drain(queue: asyncio.Queue, ws: WebSocket) -> None:
    """Pump events from the per-connection queue into the WebSocket."""
    try:
        while True:
            ev = await queue.get()
            try:
                await ws.send_text(json.dumps(ev))
            except Exception:
                # Connection broken - exit; the parent will clean up.
                return
    except asyncio.CancelledError:
        return


def _dispatch_outgoing(payload: dict, router_out) -> None:
    """Translate a JSON command into a router call. Silent on bad payloads."""
    kind = payload.get("kind")
    try:
        channel = int(payload.get("channel", 0))
    except (TypeError, ValueError):
        channel = 0

    if kind == "note_on":
        try:
            pitch = int(payload["pitch"])
            velocity = int(payload.get("velocity", 80))
        except (KeyError, TypeError, ValueError):
            return
        router_out.note_on(pitch, velocity, channel=channel)

    elif kind == "note_off":
        try:
            pitch = int(payload["pitch"])
        except (KeyError, TypeError, ValueError):
            return
        router_out.note_off(pitch, channel=channel)

    elif kind == "sustain":
        pressed = bool(payload.get("pressed", False))
        router_out.sustain(pressed, channel=channel)

    elif kind == "cc":
        try:
            controller = int(payload["controller"])
            value = int(payload.get("value", 0))
        except (KeyError, TypeError, ValueError):
            return
        router_out.control_change(controller, value, channel=channel)

    elif kind == "all_notes_off":
        router_out.all_notes_off(channel=channel)
