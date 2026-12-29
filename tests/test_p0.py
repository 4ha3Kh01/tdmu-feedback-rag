import unittest
import tempfile
from pathlib import Path

from src.sentiment.classify import classify_local, check_sensitive
from src import database


class P0Tests(unittest.TestCase):
    def test_classify_facility_negative(self):
        sentiment, topic = classify_local('Wifi phòng máy rất chậm và thiếu thiết bị')
        self.assertEqual(sentiment, 'negative')
        self.assertEqual(topic, 'facility')

    def test_classify_lecturer_positive(self):
        sentiment, topic = classify_local('Giảng viên giảng bài rất rõ ràng và nhiệt tình')
        self.assertEqual(sentiment, 'positive')
        self.assertEqual(topic, 'lecturer')

    def test_sensitive_data(self):
        self.assertTrue(check_sensitive('Liên hệ sinhvien@example.com'))
        self.assertTrue(check_sensitive('Số điện thoại 0901234567'))
        self.assertFalse(check_sensitive('Giảng viên giảng dễ hiểu'))

    def test_vector_feedback_can_sync_to_sqlite(self):
        original_path = database.DB_PATH
        original_connection = getattr(database._local, 'db', None)
        with tempfile.TemporaryDirectory() as folder:
            try:
                database._local.db = None
                database.DB_PATH = Path(folder) / 'feedback.db'
                database.init_db()
                database.sync_feedback([{
                    'id': 'sample_test',
                    'text': 'Ý kiến thử đồng bộ dữ liệu',
                    'topic': 'lecturer',
                    'sentiment': 'positive',
                    'source': 'test',
                }])
                self.assertEqual(database.get_feedback('sample_test')['topic'], 'lecturer')
            finally:
                test_connection = getattr(database._local, 'db', None)
                if test_connection:
                    test_connection.close()
                database.DB_PATH = original_path
                database._local.db = original_connection

    def test_replace_sync_removes_stale_feedback(self):
        original_path = database.DB_PATH
        original_connection = getattr(database._local, 'db', None)
        with tempfile.TemporaryDirectory() as folder:
            try:
                database._local.db = None
                database.DB_PATH = Path(folder) / 'feedback.db'
                database.init_db()
                database.sync_feedback([{
                    'id': 'old_sample',
                    'text': 'Dữ liệu mẫu cũ',
                    'topic': 'lecturer',
                    'sentiment': 'neutral',
                    'source': 'mau-minh-hoa',
                }])
                database.sync_feedback([{
                    'id': 'uit_real',
                    'text': 'Nội dung dữ liệu UIT thật',
                    'topic': 'training_program',
                    'sentiment': 'positive',
                    'source': 'UIT-VSFC',
                }], replace=True)
                self.assertIsNone(database.get_feedback('old_sample'))
                self.assertEqual(database.get_feedback('uit_real')['source'], 'UIT-VSFC')
            finally:
                test_connection = getattr(database._local, 'db', None)
                if test_connection:
                    test_connection.close()
                database.DB_PATH = original_path
                database._local.db = original_connection


if __name__ == '__main__':
    unittest.main()
