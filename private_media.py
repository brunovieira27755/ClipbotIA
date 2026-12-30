"""Private media compatibility layer. Legacy Supabase paths remain unchanged.
Only an explicit missing key allows fallback, never auth or transport errors.
"""
import os
from contextlib import contextmanager
import hashlib
from railway_upload import client, origin

BUCKETS = frozenset({'videos-originais', 'project-upload-parts', 'project-lower-media', 'project-soundtracks', 'videos-editados'})
S3_SOURCE = 'source-railway-v2.mp4'


def enabled():
    return os.getenv('RABBIT_MEDIA_S3_READS') == '1'


def new_upload_enabled(uid):
    if os.getenv('RABBIT_MEDIA_S3_WRITES') != '1':
        return False
    allow = {x.strip() for x in os.getenv('RABBIT_MEDIA_S3_USERS', '').split(',') if x.strip()}
    return enabled() and (uid in allow or os.getenv('RABBIT_MEDIA_S3_ALL_USERS') == '1')


def key_for(bucket, path):
    if bucket not in BUCKETS or not isinstance(path, str) or any(x in ('', '.', '..') for x in path.split('/')) or '\\' in path or any(ord(c) < 32 for c in path):
        raise ValueError('Invalid private media key')
    return 'media-v2/' + bucket + '/' + path


def _missing(exc):
    response = getattr(exc, 'response', {})
    return str(response.get('Error', {}).get('Code')) in ('404', 'NoSuchKey', 'NotFound')


def head(bucket, path):
    s3, name = client()
    try:
        return s3.head_object(Bucket=name, Key=key_for(bucket, path))
    except Exception as exc:
        if _missing(exc):
            return None
        raise


def size(bucket, path):
    item = head(bucket, path)
    if item is None:
        return None
    value = item.get('ContentLength')
    if type(value) is not int or value < 0:
        raise RuntimeError('Invalid private media size')
    return value


def put_new(bucket, path, body, length, content_type='application/octet-stream'):
    """Immutable keys: concurrent retry must never change previously stored bytes."""
    s3, name = client()
    try:
        s3.put_object(Bucket=name, Key=key_for(bucket, path), Body=body,
                      ContentLength=length, ContentType=content_type, IfNoneMatch='*')
    except Exception as exc:
        code = str(getattr(exc, 'response', {}).get('Error', {}).get('Code'))
        if code not in ('412', 'PreconditionFailed'):
            raise
        # A lost response may have created the exact object. A collision with
        # different bytes must not be accepted just because its size matches.
        body.seek(0)
        expected = hashlib.file_digest(body, 'sha256').digest()
        with open_object(bucket, path) as existing:
            digest = hashlib.sha256()
            while chunk := existing.read(1024 * 1024):
                digest.update(chunk)
        if digest.digest() != expected:
            raise RuntimeError('Immutable media key collision') from None
    if size(bucket, path) != length:
        raise RuntimeError('Storage did not confirm exact length')


@contextmanager
def open_object(bucket, path):
    s3, name = client()
    result = s3.get_object(Bucket=name, Key=key_for(bucket, path))
    body = result['Body']
    try:
        yield body
    finally:
        body.close()


def signed_download(bucket, path, expires):
    s3, name = client()
    return s3.generate_presigned_url('get_object', Params={'Bucket': name, 'Key': key_for(bucket, path)}, ExpiresIn=expires)
