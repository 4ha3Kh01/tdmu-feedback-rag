import unittest

from src.analytics import cluster_feedback, extract_keywords, semester_trends
from src.ingestion.splitter import recursive_split
from src.sentiment.classify import normalize_vi_text


class ProposalFeatureTests(unittest.TestCase):
    def test_normalize_vi_text_expands_abbreviations(self):
        out = normalize_vi_text('gv giang ko dc ro, sv lam bt nhieu wa')
        self.assertIn('giảng viên', out)
        self.assertIn('không', out)
        self.assertIn('được', out)
        self.assertIn('sinh viên', out)
        self.assertIn('bài tập', out)
        self.assertIn('quá', out)

    def test_recursive_split_keeps_short_and_splits_long(self):
        short = 'Giảng viên giảng bài rất dễ hiểu.'
        self.assertEqual(recursive_split(short, chunk_size=200), [short])

        long_text = '. '.join([f'Câu phản hồi số {i} về chất lượng phòng máy và tài liệu học tập' for i in range(25)])
        chunks = recursive_split(long_text, chunk_size=200, chunk_overlap=40)
        self.assertGreater(len(chunks), 2)
        for ch in chunks:
            self.assertLessEqual(len(ch), 260)

    def test_analytics_keywords_clusters_trends(self):
        rows = [
            {'id': '1', 'text': 'phòng máy wifi chậm thiết bị cũ', 'sentiment': 'negative', 'semester': 'HK1 2025-2026'},
            {'id': '2', 'text': 'wifi phòng máy hay mất kết nối', 'sentiment': 'negative', 'semester': 'HK1 2025-2026'},
            {'id': '3', 'text': 'giáo trình slide đầy đủ rõ ràng', 'sentiment': 'positive', 'semester': 'HK2 2025-2026'},
            {'id': '4', 'text': 'slide bài tập ví dụ rất hay', 'sentiment': 'positive', 'semester': 'HK2 2025-2026'},
            {'id': '5', 'text': 'phòng máy lạnh hỏng ghế cũ', 'sentiment': 'negative', 'semester': 'HK2 2025-2026'},
            {'id': '6', 'text': 'đề thi vừa sức chấm điểm công bằng', 'sentiment': 'positive', 'semester': 'HK2 2025-2026'},
        ]
        kws = extract_keywords(rows, top_n=5)
        self.assertTrue(any('phòng máy' in k['keyword'] or 'phòng' in k['keyword'] for k in kws))

        clusters = cluster_feedback(rows, n_clusters=2)
        self.assertEqual(len(clusters), 2)
        self.assertEqual(sum(c['count'] for c in clusters), len(rows))

        trends = semester_trends(rows)
        self.assertEqual(len(trends), 2)
        self.assertEqual(trends[0]['semester'], 'HK1 2025-2026')
        self.assertEqual(trends[0]['negative_pct'], 100.0)


if __name__ == '__main__':
    unittest.main()
