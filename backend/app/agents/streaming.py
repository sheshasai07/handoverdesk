"""Bounded SSE bridge; the chat worker exclusively owns its DB lease."""
import asyncio
from concurrent.futures import TimeoutError as FutureTimeout
import json
from threading import Event, Thread
from .events import StreamCancelled
from .openrouter import OpenRouterError


async def stream_chat(body, *, actor_id, pool):
    queue = asyncio.Queue(maxsize=128)
    loop = asyncio.get_running_loop()
    cancelled = Event()

    def emit(event):
        if cancelled.is_set():
            raise StreamCancelled()
        future = asyncio.run_coroutine_threadsafe(queue.put(event), loop)
        try:
            while not cancelled.is_set():
                try:
                    future.result(timeout=.2)
                    return
                except FutureTimeout:
                    continue
            raise StreamCancelled()
        finally:
            if not future.done():
                future.cancel()

    def work():
        connection = None
        try:
            from .chat import run_chat
            connection = pool.acquire()
            result = run_chat(body, connection=connection, actor_id=actor_id, on_event=emit, cancelled=cancelled.is_set)
            emit({"type":"result","result":result})
        except StreamCancelled:
            pass
        except Exception as exc:
            if not cancelled.is_set():
                try:
                    missing_agents = isinstance(exc, ModuleNotFoundError) and exc.name in ("crewai", "requests")
                    message = "Install backend chat dependencies with pip install -e .[agents]" if missing_agents else str(exc) if isinstance(exc, OpenRouterError) else "Chat could not complete this request. Check the relevant section before retrying a change."
                    emit({"type":"error","message":message})
                except StreamCancelled:
                    pass
        finally:
            if connection is not None:
                pool.release(connection)
            if not cancelled.is_set():
                try:
                    emit({"type":"done"})
                except StreamCancelled:
                    pass

    Thread(target=work, name="handoverdesk-chat", daemon=True).start()
    try:
        yield 'event: start\ndata: {"type":"start"}\n\n'
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=10)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield "event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n"
            if event["type"] == "done":
                break
    finally:
        cancelled.set()
