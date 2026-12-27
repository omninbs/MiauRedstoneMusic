"""Generic dispatch intermediate representation.

The IR in this module deliberately contains no Minecraft geometry.  A dispatch
program is a set of named modules and calls (absolute 10-TPS ticks); the copper
scheduler can turn the calls into a physical schedule later.  Keeping this
layer pure makes it useful for offline tests and for alternative emitters.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple, Union


# ---------------------------------------------------------------------------
# Gray-code helpers


def gray_encode(value: int) -> int:
    """Return the reflected binary Gray code for a non-negative integer."""
    if type(value) is not int or value < 0:
        raise ValueError("Gray address must be a non-negative integer")
    return value ^ (value >> 1)


def gray_decode(value: int) -> int:
    """Decode a reflected binary Gray code into a binary integer."""
    if type(value) is not int or value < 0:
        raise ValueError("Gray code must be a non-negative integer")
    result = 0
    while value:
        result ^= value
        value >>= 1
    return result


def gray_bits(value: int, width: Optional[int] = None, *, lsb_first: bool = True) -> Tuple[int, ...]:
    """Encode ``value`` as a fixed-width tuple of Gray bits.

    Redstone decoder cells are conventionally wired least-significant bit first,
    hence that is the default.  ``width`` is inferred from the value when omitted
    and a zero address is represented by one bit.
    """
    if type(value) is not int or value < 0:
        raise ValueError("address must be a non-negative integer")
    if width is None:
        width = max(1, value.bit_length())
    if type(width) is not int or width < 1:
        raise ValueError("width must be a positive integer")
    if value >= (1 << width):
        raise ValueError("address does not fit width")
    encoded = gray_encode(value)
    bits = tuple((encoded >> i) & 1 for i in range(width))
    return bits if lsb_first else tuple(reversed(bits))


# Friendly aliases used by callers that call this operation an address encoder.
gray_code = gray_encode
encode_gray = gray_encode
address_gray = gray_bits


# ---------------------------------------------------------------------------
# IR data classes


def _freeze(value: Any) -> Any:
    """Convert common mutable containers to deterministic immutable values."""
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in value.items()))
    if isinstance(value, set):
        return tuple(sorted(_freeze(v) for v in value))
    return value


@dataclass(frozen=True)
class ModuleSpec:
    """A named dispatch target.

    ``payload`` is intentionally opaque to the IR (usually note events or a
    branch blueprint).  ``duration`` is measured in redstone ticks and is used
    when calculating the final reset tick.  ``address`` can pin a module to a
    decoder address; otherwise the program assigns its sequence index.
    """

    name: str
    payload: Any = ()
    duration: int = 0
    address: Optional[int] = None
    metadata: Any = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("module name must be a non-empty string")
        if type(self.duration) is not int or self.duration < 0:
            raise ValueError("module duration must be a non-negative integer")
        if self.address is not None and (type(self.address) is not int or self.address < 0):
            raise ValueError("module address must be a non-negative integer")
        object.__setattr__(self, "payload", _freeze(self.payload))
        object.__setattr__(self, "metadata", _freeze(self.metadata))

    @property
    def empty(self) -> bool:
        """Whether this module has no payload (an explicit empty branch)."""
        return self.payload in ((), None, "", tuple())


@dataclass(frozen=True)
class DispatchCall:
    """One absolute-time invocation of a module.

    ``module`` accepts either a module name or a :class:`ModuleSpec`; retaining
    the name keeps serialized schedules compact while still allowing convenient
    direct construction in tests.
    """

    tick: int
    module: Union[str, ModuleSpec, int]
    address: Optional[int] = None
    duration: Optional[int] = None
    reset: bool = False
    metadata: Any = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if type(self.tick) is not int or self.tick < 0:
            raise ValueError("call tick must be a non-negative integer")
        if self.address is not None and (type(self.address) is not int or self.address < 0):
            raise ValueError("call address must be a non-negative integer")
        if self.duration is not None and (type(self.duration) is not int or self.duration < 0):
            raise ValueError("call duration must be a non-negative integer")
        if not isinstance(self.module, (str, int, ModuleSpec)):
            raise TypeError("module must be a name, index, or ModuleSpec")
        object.__setattr__(self, "metadata", _freeze(self.metadata))

    @property
    def module_name(self) -> str:
        if isinstance(self.module, ModuleSpec):
            return self.module.name
        return str(self.module)

    @property
    def effective_duration(self) -> int:
        return self.duration if self.duration is not None else (
            self.module.duration if isinstance(self.module, ModuleSpec) else 0)


@dataclass(frozen=True)
class DispatchProgram:
    """A complete, geometry-free dispatch program."""

    modules: Sequence[ModuleSpec] = field(default_factory=tuple)
    calls: Sequence[DispatchCall] = field(default_factory=tuple)
    address_bits: Optional[int] = None
    reset_tick: Optional[int] = None
    coarse_step: int = 4

    def __post_init__(self) -> None:
        modules = tuple(m if isinstance(m, ModuleSpec) else ModuleSpec(str(m)) for m in self.modules)
        calls = tuple(c if isinstance(c, DispatchCall) else DispatchCall(*c) for c in self.calls)
        if len({m.name for m in modules}) != len(modules):
            raise ValueError("module names must be unique")
        if self.address_bits is not None and (type(self.address_bits) is not int or self.address_bits < 1):
            raise ValueError("address_bits must be a positive integer")
        if type(self.coarse_step) is not int or self.coarse_step < 1:
            raise ValueError("coarse_step must be a positive integer")
        if self.reset_tick is not None and (type(self.reset_tick) is not int or self.reset_tick < 0):
            raise ValueError("reset_tick must be a non-negative integer")
        names = {m.name for m in modules}
        for call in calls:
            if isinstance(call.module, str) and names and call.module not in names:
                raise ValueError(f"unknown module {call.module!r}")
        object.__setattr__(self, "modules", modules)
        object.__setattr__(self, "calls", calls)

    @property
    def module_map(self) -> Mapping[str, ModuleSpec]:
        return {m.name: m for m in self.modules}

    @property
    def inferred_reset_tick(self) -> int:
        if self.reset_tick is not None:
            return self.reset_tick
        return max((c.tick + c.effective_duration for c in self.calls), default=0)

    @property
    def empty_branches(self) -> Tuple[ModuleSpec, ...]:
        return tuple(m for m in self.modules if m.empty)

    def address_for(self, module: Union[str, ModuleSpec, int]) -> int:
        if isinstance(module, ModuleSpec):
            if module.address is not None:
                return module.address
            module = module.name
        if isinstance(module, str):
            try:
                spec = self.module_map[module]
            except KeyError as exc:
                raise ValueError(f"unknown module {module!r}") from exc
            if spec.address is not None:
                return spec.address
            return tuple(self.modules).index(spec)
        if type(module) is int and module >= 0:
            return module
        raise ValueError("invalid module/address")

    def gray_address(self, module: Union[str, ModuleSpec, int]) -> int:
        return gray_encode(self.address_for(module))

    def gray_bits(self, module: Union[str, ModuleSpec, int], *, lsb_first: bool = True) -> Tuple[int, ...]:
        width = self.address_bits or max(1, (len(self.modules) - 1).bit_length())
        return gray_bits(self.address_for(module), width, lsb_first=lsb_first)


def sort_calls(calls: Iterable[DispatchCall]) -> Tuple[DispatchCall, ...]:
    """Stable chronological ordering (ties retain source order)."""
    return tuple(sorted(calls, key=lambda c: (c.tick, c.module_name, c.address if c.address is not None else -1)))


def ordered_calls(program_or_calls: Union[DispatchProgram, Iterable[DispatchCall]]) -> Tuple[DispatchCall, ...]:
    return sort_calls(program_or_calls.calls if isinstance(program_or_calls, DispatchProgram) else program_or_calls)


# Descriptive aliases retained for callers that prefer verb-oriented names.
sort_dispatch_calls = sort_calls
sort_program_calls = ordered_calls


def empty_branch_calls(program: DispatchProgram) -> Tuple[DispatchCall, ...]:
    """Return calls targeting explicit empty modules (no payload to emit)."""
    if not isinstance(program, DispatchProgram):
        raise TypeError("empty_branch_calls expects a DispatchProgram")
    empty = {module.name for module in program.empty_branches}
    return tuple(call for call in program.calls if call.module_name in empty)


def compute_reset_tick(program: DispatchProgram) -> int:
    """Return the explicit reset tick or the end of the latest call."""
    if not isinstance(program, DispatchProgram):
        raise TypeError("compute_reset_tick expects a DispatchProgram")
    return program.inferred_reset_tick


__all__ = [
    "DispatchProgram", "DispatchCall", "ModuleSpec", "gray_encode", "gray_decode",
    "gray_bits", "gray_code", "encode_gray", "address_gray", "sort_calls",
    "ordered_calls", "sort_dispatch_calls", "sort_program_calls", "empty_branch_calls",
    "compute_reset_tick",
]
