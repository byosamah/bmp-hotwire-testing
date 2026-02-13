"""
Background task runner -- no Celery needed.
Uses asyncio.create_task() with simple in-memory tracking.

For a platform this size, this is the right level of complexity.
When you need Redis + Celery, you'll know. Today is not that day.
"""
import asyncio
from typing import Callable

_tasks: dict[str, asyncio.Task] = {}


async def run_background(task_id: str, coro: Callable, *args, **kwargs) -> str:
    """
    Run a coroutine in the background, tracked by task_id.

    Usage:
        await run_background("brain-brand:123", generate_brain, brand_id)
    """

    async def wrapper():
        try:
            await coro(*args, **kwargs)
        except Exception as e:
            print(f"[Background] Task {task_id} failed: {e}")
            raise

    # Cancel existing task with same ID if still running
    existing = _tasks.get(task_id)
    if existing and not existing.done():
        existing.cancel()

    task = asyncio.create_task(wrapper())
    _tasks[task_id] = task
    return task_id


def get_task_status(task_id: str) -> str:
    """
    Check if a background task is still running.

    Returns: "running", "completed", "failed", or "unknown"
    """
    task = _tasks.get(task_id)
    if not task:
        return "unknown"
    if task.done():
        try:
            exc = task.exception()
            if exc:
                return "failed"
        except asyncio.CancelledError:
            return "failed"
        return "completed"
    return "running"


def cleanup_task(task_id: str) -> None:
    """Remove a completed task from tracking."""
    _tasks.pop(task_id, None)
