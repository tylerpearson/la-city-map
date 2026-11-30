"""blocks: block faces from house parcels, and the per-ZIP split."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import blocks

KEY = "elm-st-100-odd-91101"


def house(no, key=KEY):
    return SimpleNamespace(props={"addr": f"{no} Elm St", "blk": key, "kind": "h", "tax": no})


class BlockFaces(unittest.TestCase):
    def test_drops_small_faces(self):
        parcels = [house(n) for n in (101, 103, 105)]
        self.assertEqual(blocks.block_faces(parcels), {})

    def test_face(self):
        parcels = [house(n) for n in (109, 101, 105, 103)] + [SimpleNamespace(props={"addr": "1 Oak"})]
        face = blocks.block_faces(parcels)[KEY]
        self.assertEqual(face["street"], "Elm St")
        self.assertEqual(face["hundred"], 100)
        self.assertEqual(face["side"], "odd")
        self.assertEqual([h["addr"] for h in face["houses"]], ["101 Elm St", "103 Elm St", "105 Elm St", "109 Elm St"])
        for h in face["houses"]:
            self.assertNotIn("blk", h)
            self.assertNotIn("kind", h)

    def test_direction_prefixed_key(self):
        key = "n-dianthus-st-200-odd-90266"
        parcels = [SimpleNamespace(props={"addr": f"{n} N Dianthus St", "blk": key, "kind": "h"})
                   for n in (201, 203, 205, 207)]
        face = blocks.block_faces(parcels)[key]
        self.assertEqual(face["hundred"], 200)
        self.assertEqual(face["side"], "odd")

    def test_by_zip(self):
        out = blocks.by_zip({KEY: 1, "elm-st-200-even-91101": 2, "oak-ave-0-even-90041": 3})
        self.assertEqual(out, {"91101": {KEY: 1, "elm-st-200-even-91101": 2},
                               "90041": {"oak-ave-0-even-90041": 3}})


if __name__ == "__main__":
    unittest.main()
