"""Full-length native-clock layouts; the original file owns the time grid."""
from .base import GenerationResult


class NativeLRGenerator:
    name = 'native-lr'

    def build(self, song, options=None):
        from ..logic.decks import select_decks
        try:
            world, meta = select_decks(song.path)
        except ValueError as exc:
            return GenerationResult(self.name, {}, meta={'error': str(exc)})
        return GenerationResult(self.name, world, [meta['lever']], meta)
