"""Round trip each stack image, including the uneven final stripe."""
import unittest

import numpy as np

from layout import N, stripes


class Layout(unittest.TestCase):
    def test_all_pages(self):
        for per_layer in (432, 768):
            original = np.arange(3*per_layer*4096, dtype=np.uint32).reshape(-1,4096)
            result = np.zeros_like(original)
            for d in (0, 1):
                blocks = stripes(original, d)
                self.assertEqual(len(blocks), N)
                for channel, array in enumerate(blocks):
                    self.assertGreater(len(array), 0)
                    self.assertEqual(len(array)%4, 0)
                    for i, page in enumerate(array):
                        offset = (i//4*N + channel)*4 + i%4
                        if d or offset >= per_layer:
                            offset += per_layer
                        result[offset] = page
            np.testing.assert_array_equal(result, original)


if __name__ == "__main__":
    unittest.main()
