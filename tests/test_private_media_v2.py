import io, os, unittest
from contextlib import contextmanager
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from app.main import app
from app import projects
import private_media

UID='11111111-1111-4111-8111-111111111111'
PID='22222222-2222-4222-8222-222222222222'
OID='33333333-3333-4333-8333-333333333333'
SOURCE=f'{UID}/{PID}/{private_media.S3_SOURCE}'
AUTH={'Authorization':'Bearer test'}
ROW={'id':PID,'status':'draft','source_path':SOURCE,'source_size_bytes':4096}

class MediaTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app);self.addCleanup(self.client.close)
        p=patch.object(projects,'customer',return_value=({'id':UID},{'subscription_active':True}));p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'RABBIT_MEDIA_S3_READS':'1','RABBIT_MEDIA_S3_WRITES':'1','RABBIT_MEDIA_S3_USERS':UID});p.start();self.addCleanup(p.stop)
    def test_create_new_draft_and_exact_parts(self):
        with patch.object(private_media,'origin',return_value='https://bucket.t3.storageapi.dev'),patch.object(projects,'service') as service:
            r=self.client.post('/api/projects',headers=AUTH,json={'title':'Test','source_size_bytes':70_000_000})
        self.assertEqual(r.status_code,201,r.text);data=r.json()
        self.assertTrue(data['source_path'].endswith('/'+private_media.S3_SOURCE))
        self.assertEqual([p['size'] for p in data['source_parts']],[32_000_000,32_000_000,6_000_000])
        self.assertTrue(all(p['url'].startswith('/api/projects/') for p in data['source_parts']))
        self.assertEqual(service.call_args.kwargs['payload']['source_path'],data['source_path'])
    def test_non_allowlisted_stays_legacy(self):
        with patch.dict(os.environ,{'RABBIT_MEDIA_S3_USERS':''}),patch.object(projects,'service'):
            r=self.client.post('/api/projects',headers=AUTH,json={'title':'Test','source_size_bytes':4096})
        self.assertEqual(r.status_code,201);self.assertTrue(r.json()['storage_url'].startswith(projects.SUPA))
    def test_exact_owned_file_upload_and_denial(self):
        endpoint=f'/api/projects/{PID}/private-media/{private_media.S3_SOURCE}/whole'
        with patch.object(projects,'service',return_value=[]) as service,patch.object(private_media,'put_new') as put:
            r=self.client.post(endpoint,headers=AUTH,content=b'x'*4096)
            self.assertEqual(r.status_code,404);put.assert_not_called()
            self.assertEqual(service.call_args.args[1]['user_id'],'eq.'+UID)
        with patch.object(projects,'service',return_value=[ROW]),patch.object(private_media,'put_new') as put:
            self.assertEqual(self.client.post(endpoint,headers=AUTH,content=b'x'*3).status_code,422);put.assert_not_called()
            r=self.client.post(endpoint,headers=AUTH,content=b'x'*4096)
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(put.call_args.args[:2],('videos-originais',SOURCE));self.assertEqual(put.call_args.args[3],4096)
        with patch.object(projects,'service',return_value=[{**ROW,'status':'uploaded'}]),patch.object(private_media,'put_new') as put:
            self.assertEqual(self.client.post(endpoint,headers=AUTH,content=b'x'*4096).status_code,409);put.assert_not_called()
    def test_finalize_size_mismatch_does_not_patch(self):
        path=f'/api/projects/{PID}/upload-complete'
        with patch.object(projects,'service',return_value=[ROW]) as service,patch.object(private_media,'size',return_value=12):
            self.assertEqual(self.client.post(path,headers=AUTH,json={'source_size_bytes':4096}).status_code,422);self.assertEqual(service.call_count,1)
        with patch.object(projects,'service',side_effect=[[ROW],[ROW]]) as service,patch.object(private_media,'size',return_value=4096):
            self.assertEqual(self.client.post(path,headers=AUTH,json={'source_size_bytes':4096}).status_code,200);self.assertEqual(service.call_count,2)
    def test_private_download_owner_only_and_legacy_fallback(self):
        path=f'/api/outputs/{OID}/download'; obj=f'{UID}/{PID}/{OID}/cut_1.mp4'
        with patch.object(projects,'service',return_value=[]),patch.object(private_media,'head') as head:
            self.assertEqual(self.client.get(path,headers=AUTH).status_code,404);head.assert_not_called()
        with patch.object(projects,'service',return_value=[{'storage_path':obj}]),patch.object(private_media,'head',return_value={}),patch.object(private_media,'signed_download',return_value='https://private.invalid/signed'):
            self.assertEqual(self.client.get(path,headers=AUTH).json()['url'],'https://private.invalid/signed')
        with patch.object(projects,'service',side_effect=[[{'storage_path':obj}],{'signedURL':'/object/sign/old'}]),patch.object(private_media,'head',return_value=None):
            self.assertEqual(self.client.get(path,headers=AUTH).json()['url'],projects.SUPA+'/storage/v1/object/sign/old')
        with patch.object(projects,'service',return_value=[{'storage_path':obj}]) as service,patch.object(private_media,'head',side_effect=RuntimeError('network')):
            self.assertEqual(self.client.get(path,headers=AUTH).status_code,502);self.assertEqual(service.call_count,1)
    def test_key_namespace_and_path_validation(self):
        self.assertEqual(private_media.key_for('videos-originais',SOURCE),'media-v2/videos-originais/'+SOURCE)
        for path in ('../escape','a//b','/bad','a\\b'):
            with self.assertRaises(ValueError):private_media.key_for('videos-originais',path)

class LocalS3Tests(unittest.TestCase):
    def test_immutable_and_hash_verified_retry(self):
        try:
            import boto3
            from moto import mock_aws
        except ImportError:self.skipTest('optional local S3 emulator not installed')
        with mock_aws():
            s3=boto3.client('s3',region_name='us-east-1');s3.create_bucket(Bucket='rabbit-synthetic-qa')
            with patch.object(private_media,'client',return_value=(s3,'rabbit-synthetic-qa')):
                self.assertIsNone(private_media.size('videos-originais',SOURCE))
                payload=b'x'*4096
                private_media.put_new('videos-originais',SOURCE,io.BytesIO(payload),len(payload))
                self.assertEqual(private_media.size('videos-originais',SOURCE),len(payload))
                private_media.put_new('videos-originais',SOURCE,io.BytesIO(payload),len(payload))
                with self.assertRaises(RuntimeError):private_media.put_new('videos-originais',SOURCE,io.BytesIO(b'y'*4096),4096)
                with private_media.open_object('videos-originais',SOURCE) as body:self.assertEqual(body.read(),payload)
