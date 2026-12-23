import unittest

from rag import chunk, is_hit, page_url


class ChunkTests(unittest.TestCase):
    def test_title_is_added_and_comments_removed(self):
        chunks = chunk('---\ntitle: "Pods"\n---\n<!-- overview -->\nA pod.\n\n## Use\n\nText.\n', min_chars=0)
        self.assertEqual(chunks, ["Pods\n\nA pod.", "Pods\n\n## Use\n\nText."])

    def test_long_sections_are_split_between_paragraphs(self):
        chunks = chunk("a" * 60 + "\n\n" + "b" * 60, limit=100)
        self.assertEqual(chunks, ["a" * 60, "b" * 60])

    def test_tiny_chunks_join_a_neighbour(self):
        self.assertEqual(chunk("## A\n\n## B\n\nText."), ["## A\n\n## B\n\nText."])

    def test_code_blocks_are_not_split(self):
        code = "```bash\n# install\n\nkubectl apply -f x\n```"
        self.assertEqual(chunk(code), [code])

    def test_oversized_blocks_are_cut_and_stay_fenced(self):
        code = "```\n" + "\n".join(["x" * 40] * 4) + "\n```"
        chunks = chunk(code, limit=100)
        self.assertEqual(len(chunks), 2)
        self.assertTrue(all(c.startswith("```") and c.endswith("```") for c in chunks))


class UrlTests(unittest.TestCase):
    def test_pages_and_index_pages(self):
        base = "https://kubernetes.io/docs/concepts/"
        self.assertEqual(page_url("workloads\\pods\\_index.md"), base + "workloads/pods/")
        self.assertEqual(page_url("storage/volumes.md"), base + "storage/volumes/")
        self.assertEqual(page_url("_index.md"), base)


class HitTests(unittest.TestCase):
    def test_needs_right_page_and_phrase(self):
        results = [("u1", "A Pod is the\nsmallest unit")]
        self.assertTrue(is_hit(results, "u1", "is the smallest"))
        self.assertFalse(is_hit(results, "u2", "is the smallest"))
        self.assertFalse(is_hit(results, "u1", "largest"))


if __name__ == "__main__":
    unittest.main()
