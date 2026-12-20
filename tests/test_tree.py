import unittest
from collections import Counter
from miaunoteblock.fractal.logic.phrase_tree import decompose
from miaunoteblock.fractal.logic.tree_layout import compile_tree


def melody():
    score=Counter()
    for start in (8,520):
        for t in range(96):
            i=t%32 if t<64 else t
            score[start+4*t,0,34+(i*i+7*i+i//3)%23]+=1
            score[start+4*t,1,35+i%7]+=1
    score[8+76,2,40]+=1
    return score


class TreeTest(unittest.TestCase):
    def test_nested(self):
        score=melody();root=decompose(score,920,depth=2,siblings=1)
        self.assertEqual(root.expand(),score)
        parent,=root.children
        self.assertEqual(parent.starts,(8,520))
        self.assertEqual(parent.span,381)
        self.assertEqual(len(parent.branches),1)
        self.assertEqual(parent.children[0].starts,(0,128))
        w,m=compile_tree(root)
        self.assertEqual(m['ports'][-1]['starts'],[8,136,520,648])
        self.assertEqual(sum(len(s[3]) for s in m['sites']),score.total())
