"""bro 训练管道的最小单测：不联网、不调模型。"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bro import corpus, vault, model  # noqa: E402


class TestCorpus(unittest.TestCase):
    def test_sources_have_license_and_url(self):
        for s in corpus.SOURCES:
            self.assertTrue(s["url"].startswith("http"))
            self.assertIn("license", s)
            self.assertIn(s["kind"], ("gutenberg", "wiki", "arxiv"))

    def test_topic_cover_three_subjects(self):
        topics = {s["topic"] for s in corpus.SOURCES}
        for t in ("算数", "二进制", "编程命令"):
            self.assertIn(t, topics)

    def test_strip_gutenberg(self):
        raw = "header\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\nbody text\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\ntail"
        self.assertEqual(corpus.strip_gutenberg(raw), "body text")


class TestVault(unittest.TestCase):
    def test_chunk_note_splits_sections(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.md")
            open(path, "w", encoding="utf-8").write(
                "---\ntitle: \"A\"\ntags: 算数\n---\n\n# A\n\n## 一\n"
                + "内容一，这是一段足够长的正文，用来验证按二级标题切段是否生效。" * 3 + "\n\n## 二\n"
                + "内容二，这也是一段够长的正文，同样够长，所以应该被切出来成为第二段。" * 3 + "\n")
            notes = vault.scan(tmp)
            self.assertEqual(len(notes), 1)
            chunks = vault.chunk_note(notes[0])
            self.assertGreaterEqual(len(chunks), 2)

    def test_stats_on_repo_vault(self):
        st = vault.stats(os.path.join(ROOT, "vault"))
        self.assertGreater(st["notes"], 10)
        self.assertGreater(st["chunks"], 500)


class TestModelfile(unittest.TestCase):
    def test_write_modelfile_uses_devagentbro_persona(self):
        path = os.path.join(ROOT, "models", "_test.Modelfile")
        model.write_modelfile(path, "qwen2.5:7b", 27, 3123)
        text = open(path, encoding="utf-8").read()
        os.remove(path)
        self.assertIn("FROM qwen2.5:7b", text)
        self.assertIn("DevAgentbro", text)


if __name__ == "__main__":
    unittest.main()
