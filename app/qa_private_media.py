"""One-shot synthetic provider smoke. Never run in the production environment.
Only a randomly named QA object is created/deleted; no database or client media.
No keys or signed URLs are emitted, including on errors.
"""
import io
import os
from urllib.error import HTTPError
from urllib.request import Request,build_opener
from uuid import uuid4
from social_provider import NoRedirect
import private_media
from railway_upload import client


def run():
    if os.getenv('RABBIT_MEDIA_QA')!='1':raise RuntimeError('QA not authorized')
    s3,name=client()
    if not os.getenv('RABBIT_MEDIA_QA_EXPECTED_BUCKET') or name!=os.environ['RABBIT_MEDIA_QA_EXPECTED_BUCKET']:
        raise RuntimeError('QA bucket not verified')
    env=os.getenv('RAILWAY_ENVIRONMENT_ID',''); expected=os.getenv('RABBIT_MEDIA_QA_EXPECTED_ENVIRONMENT_ID','')
    if not env or env!=expected or os.getenv('RAILWAY_ENVIRONMENT_NAME','').lower() in ('production','prod'):
        raise RuntimeError('Verified non-production QA environment required')
    path=f'{uuid4()}/{uuid4()}/source-railway-v2.mp4'
    bucket='videos-originais'; key=private_media.key_for(bucket,path)
    payload=bytes(range(256))*16
    if private_media.head(bucket,path) is not None:raise RuntimeError('QA key collision')
    try:
        private_media.put_new(bucket,path,io.BytesIO(payload),len(payload))
        private_media.put_new(bucket,path,io.BytesIO(payload),len(payload))
        rejected=False
        try:private_media.put_new(bucket,path,io.BytesIO(b'z'*len(payload)),len(payload))
        except RuntimeError:rejected=True
        if not rejected:raise RuntimeError('Conditional write not honored')
        with private_media.open_object(bucket,path) as obj:
            if obj.read()!=payload:raise RuntimeError('Incorrect private bytes')
        url=private_media.signed_download(bucket,path,180)
        opener=build_opener(NoRedirect)
        try:
            with opener.open(Request(url.split('?',1)[0]),timeout=12) as response:
                response.read(1)
            raise RuntimeError('Unsigned object was accessible')
        except HTTPError as exc:
            if exc.code not in (401,403,404):raise
        with opener.open(Request(url),timeout=12) as response:
            if response.read(len(payload)+1)!=payload:raise RuntimeError('Signed GET mismatch')
        with opener.open(Request(url,headers={'Range':'bytes=10-19'}),timeout=12) as response:
            if response.status!=206 or response.read(11)!=payload[10:20]:raise RuntimeError('Range not supported')
    finally:
        # The UUID path is unique and known absent before the attempt. No prefix deletion.
        s3.delete_object(Bucket=name,Key=key)
        if private_media.head(bucket,path) is not None:raise RuntimeError('QA object not removed')
    print('PASS: private, immutable, exact bytes, signed GET, Range, synthetic cleanup.',flush=True)


if __name__=='__main__':
    try:run()
    except Exception as exc:
        print(f'FAIL: {type(exc).__name__}; no credentials or URLs printed.',flush=True)
        raise SystemExit(1) from None
