"""音符事件流：把 ``(tick, tone)`` 组压成「时间 / 音符」原子事件。

对应 ``nbs-fractal`` 的 ``layout::events::Events``。时间用无符号 32 位
回绕语义，第一组事件以 ``last`` 为基准计算等待（``0 - MAX`` 回绕成 1）。
"""

from __future__ import annotations

from typing import Iterator, List, Optional, Tuple

MASK32 = 0xFFFFFFFF


class Events:
    def __init__(self, notes: Iterator[Tuple[int, tuple]], last: int):
        self._it = iter(notes)
        self._peeked: Optional[Tuple[int, tuple]] = None
        self.last = last
        self.wait = 0
        self.cache: List[tuple] = []
        self.done = False
        self._refresh()

    def _peek(self) -> Optional[Tuple[int, tuple]]:
        if self._peeked is None and not self.done:
            try:
                self._peeked = next(self._it)
            except StopIteration:
                self.done = True
        return self._peeked

    def _refresh(self) -> None:
        item = self._peek()
        if item is None:
            return
        tick, note = item
        self._peeked = None
        self.cache.append(note)
        while True:
            nxt = self._peek()
            if nxt is None or nxt[0] != tick:
                break
            self._peeked = None
            self.cache.append(nxt[1])
        self.wait = (tick - self.last) & MASK32
        self.last = tick

    def pending(self) -> Optional[Tuple[int, int]]:
        if not self.cache:
            return None
        return self.wait, len(self.cache)

    def has_next_group(self) -> bool:
        return self._peek() is not None

    def take_waits(self, ticks: int) -> None:
        for _ in range(int(ticks)):
            if self.next() is not None:
                raise AssertionError("take_waits 遇到音符而不是空事件")

    def take_note(self) -> tuple:
        item = self.next()
        if item is None:
            raise AssertionError("take_note 在事件流末尾取音符")
        return item

    def take_notes(self, count: int) -> List[tuple]:
        result = []
        while len(result) < count:
            item = self.next()
            if item is None:
                break
            result.append(item)
        return result

    def next(self) -> Optional[tuple]:
        if self.done and not self.cache:
            return None
        if self.wait > 0:
            self.wait -= 1
            return None
        if not self.cache:
            return None
        note = self.cache.pop()
        if not self.cache:
            self._refresh()
        return note


MAX_TICK = MASK32
