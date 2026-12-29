import csv
import io
import tempfile
import unittest
import os
from pathlib import Path
from unittest import mock

from src import database
from src.config import BASE44_APP_URL, BASE44_CSV_COLUMNS, BASE44_TOPICS, to_base44_topic
from src.ingestion.index import normalize_dataframe
from src.sentiment.classify import anonymize_text, classify_local_base44


class Base44IntegrationTests(unittest.TestCase):
    def setUp(self):
        os.environ['ADMIN_TOKEN'] = ''
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_db_path = database.DB_PATH
        self._orig_local_db = getattr(database._local, 'db', None)
        database._local.db = None
        database.DB_PATH = Path(self._tmpdir.name) / 'test_feedback.db'
        database.init_db()

        import chromadb
        from chromadb.config import Settings
        from src.rag import store as store_module
        self._orig_chroma_client = store_module._client
        self._orig_chroma_colls = store_module._colls
        store_module._client = chromadb.PersistentClient(
            path=str(Path(self._tmpdir.name) / 'chroma'),
            settings=Settings(anonymized_telemetry=False),
        )
        store_module._colls = {}
        self.store_module = store_module

        from src.api import app as api_module
        self.api_module = api_module
        self.client = api_module.app.test_client()

    def tearDown(self):
        self.store_module._client = self._orig_chroma_client
        self.store_module._colls = self._orig_chroma_colls
        conn = getattr(database._local, 'db', None)
        if conn:
            conn.close()
        database.DB_PATH = self._orig_db_path
        database._local.db = self._orig_local_db
        self._tmpdir.cleanup()

    def test_anonymize_text_redacts_pii(self):
        raw = 'Liên hệ a@tdmu.edu.vn, SĐT 0901234567, MSSV 2124802010, xem https://example.com'
        cleaned, redactions, count = anonymize_text(raw)
        self.assertNotIn('a@tdmu.edu.vn', cleaned)
        self.assertNotIn('0901234567', cleaned)
        self.assertNotIn('2124802010', cleaned)
        self.assertNotIn('https://example.com', cleaned)
        self.assertEqual(count, 4)
        self.assertEqual({r['type'] for r in redactions}, {'email', 'phone', 'url', 'id_number'})

    def test_topic_mapping_and_base44_classifier(self):
        self.assertEqual(to_base44_topic('lecturer'), 'teaching_method')
        self.assertEqual(to_base44_topic('training_program'), 'course_content')
        self.assertEqual(to_base44_topic('facility'), 'facilities')
        self.assertEqual(to_base44_topic('other'), 'other')
        sent, topic = classify_local_base44('Giáo trình và slide học liệu còn thiếu ví dụ')
        self.assertEqual(sent, 'negative')
        self.assertEqual(topic, 'learning_materials')
        sent2, topic2 = classify_local_base44('Đề thi và cách chấm điểm chưa rõ ràng')
        self.assertEqual(sent2, 'negative')
        self.assertEqual(topic2, 'assessment')

    def test_normalize_base44_csv_dataframe(self):
        import pandas as pd
        df = pd.DataFrame([{
            'feedback_id': 'FB-9001',
            'content': 'Bài tập thực hành hữu ích, liên hệ test@tdmu.edu.vn',
            'course_id': 'CS301',
            'course_name': 'Hệ quản trị CSDL',
            'semester': 'HK1 2025-2026',
            'created_at': '2026-01-12',
            'source': 'end_of_course_survey',
            'sentiment': '',
            'topic': '',
            'aspect': 'practice',
            'anonymized': 'yes',
        }])
        rows = normalize_dataframe(df)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['id'], 'FB-9001')
        self.assertNotIn('test@tdmu.edu.vn', rows[0]['text'])
        self.assertIn(rows[0]['topic'], BASE44_TOPICS)
        self.assertEqual(rows[0]['course_id'], 'CS301')

    def test_cors_allows_base44_origin(self):
        resp = self.client.options('/api/v1/rag/query', headers={'Origin': BASE44_APP_URL})
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(resp.headers.get('Access-Control-Allow-Origin'), BASE44_APP_URL)
        resp2 = self.client.get('/api/v1/health', headers={'Origin': BASE44_APP_URL})
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.headers.get('Access-Control-Allow-Origin'), BASE44_APP_URL)

    def test_system_status_and_schema(self):
        status = self.client.get('/api/v1/system/status').get_json()
        self.assertIn('retrieval', status)
        self.assertIn('services', status)
        self.assertIn('index', status)
        self.assertIn('config', status)
        self.assertEqual(status['integration']['base44_app_url'], BASE44_APP_URL)

        schema = self.client.get('/api/v1/schema').get_json()
        self.assertEqual(schema['topics'], BASE44_TOPICS)
        self.assertEqual(schema['csv_columns'], BASE44_CSV_COLUMNS)

    def test_admin_token_validation_requires_configured_matching_token(self):
        with mock.patch.dict(os.environ, {'ADMIN_TOKEN': 'correct-token'}):
            wrong = self.client.get(
                '/api/v1/admin/token/validate',
                headers={'X-Admin-Token': 'wrong-token'},
            )
            correct = self.client.get(
                '/api/v1/admin/token/validate',
                headers={'X-Admin-Token': 'correct-token'},
            )
        with mock.patch.dict(os.environ, {'ADMIN_TOKEN': ''}):
            unconfigured = self.client.get(
                '/api/v1/admin/token/validate',
                headers={'X-Admin-Token': 'any-token'},
            )
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(correct.status_code, 200)
        self.assertEqual(unconfigured.status_code, 409)

    def test_export_template_matches_base44_schema(self):
        resp = self.client.get('/api/v1/feedbacks/export?template=1')
        self.assertEqual(resp.status_code, 200)
        text = resp.get_data(as_text=True).lstrip('\ufeff')
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0], BASE44_CSV_COLUMNS)
        self.assertGreaterEqual(len(rows), 4)

    def test_survey_accepts_legacy_and_base44_payloads(self):
        r1 = self.client.post('/api/v1/survey', json={
            'usefulness': 5, 'ease_of_use': 4, 'trust': 5, 'comment': 'Legacy OK',
        })
        self.assertEqual(r1.status_code, 201)

        r2 = self.client.post('/api/v1/survey', json={
            'usefulness_score': 5,
            'usability_score': 5,
            'trust_score': 4,
            'evidence_clarity_score': 5,
            'recommendation_relevance_score': 4,
            'comments': 'Base44 5-criteria OK',
            'course_id': 'CS301',
        })
        self.assertEqual(r2.status_code, 201)

        listing = self.client.get('/api/v1/survey').get_json()
        self.assertEqual(listing['summary']['total'], 2)
        self.assertEqual(listing['summary']['averages']['evidence_clarity_score'], 5.0)
        self.assertEqual(listing['summary']['averages']['recommendation_relevance_score'], 4.0)

    def test_courses_crud(self):
        r = self.client.post('/api/v1/courses', json={
            'course_id': 'CS301',
            'course_name': 'Hệ quản trị CSDL',
            'semester': 'HK1 2025-2026',
        })
        self.assertEqual(r.status_code, 201)
        items = self.client.get('/api/v1/courses').get_json()['courses']
        self.assertEqual(len(items), 1)
        u = self.client.put('/api/v1/courses/CS301', json={'department': 'CNTT'})
        self.assertEqual(u.status_code, 200)
        self.assertEqual(u.get_json()['department'], 'CNTT')
        d = self.client.delete('/api/v1/courses/CS301')
        self.assertEqual(d.status_code, 200)

    def test_rag_query_accepts_base44_fields_and_saves_conversation(self):
        fake_res = {
            'answer': 'Tóm tắt: phản hồi tích cực [sample_00]',
            'refused': False,
            'citations': [{'id': 'sample_00', 'text': 'thầy giảng hay', 'topic': 'lecturer', 'sentiment': 'positive'}],
            'mode': 'rag',
        }
        with mock.patch.object(self.api_module.generator, 'answer', return_value=fake_res) as m_ans:
            r = self.client.post('/api/v1/rag/query', json={
                'query': 'Sinh viên nói gì về CS301?',
                'filters': {'course_id': 'CS301', 'topic': 'teaching_method'},
                'mode': 'rag',
                'save_conversation': True,
            })
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertIn('conversation_id', body)
            self.assertIn('message_id', body)
            m_ans.assert_called_once()
            self.assertEqual(m_ans.call_args.kwargs['course_id'], 'CS301')
            self.assertEqual(m_ans.call_args.kwargs['topic'], 'teaching_method')

            rate = self.client.post('/api/v1/rag/rate', json={'message_id': body['message_id'], 'rating': 'helpful'})
            self.assertEqual(rate.status_code, 200)

            conv = self.client.get('/api/v1/conversations/' + body['conversation_id']).get_json()
            self.assertEqual(len(conv['messages']), 2)
            self.assertEqual(conv['messages'][1]['rating'], 'helpful')

    def test_anonymize_preview_endpoint(self):
        resp = self.client.post('/api/v1/feedbacks/anonymize', json={
            'text': 'Gọi em qua số 0912345678 hoặc mail sv@tdmu.edu.vn',
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data['redactionCount'], 2)
        self.assertNotIn('0912345678', data['anonymized_text'])

    def test_feedback_import_and_batch_delete_with_temp_store(self):
        csv_body = '\n'.join([
            ','.join(BASE44_CSV_COLUMNS),
            'FB-TEST1,"Bài giảng rõ ràng nhưng phòng máy hơi chậm, mail a@b.com",CS301,CSDL,HK1 2025-2026,2026-01-12,open_comment,negative,facilities,room,yes',
        ])
        with mock.patch.object(self.api_module.store, 'upsert_many') as m_upsert:
            r = self.client.post('/api/v1/feedbacks/import', json={'csv': csv_body})
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertEqual(body['imported_count'], 1)
            self.assertEqual(body['redactionCount'], 1)
            self.assertNotIn('a@b.com', m_upsert.call_args[0][0][0]['text'])


if __name__ == '__main__':
    unittest.main()
