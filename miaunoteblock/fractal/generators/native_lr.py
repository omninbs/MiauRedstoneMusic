"""Full-length native-clock layouts; the original file owns the time grid."""
from .base import GenerationResult


class NativeLRGenerator:
    name = 'native-lr'

    def build(self, song, options=None):
        from ..logic.native_lr import select_native
        try:
            world, meta = select_native(song.path)
        except ValueError as exc:
            return GenerationResult(self.name, {}, meta={'error': str(exc)})
        return GenerationResult(self.name, world, [meta['lever']], meta)
