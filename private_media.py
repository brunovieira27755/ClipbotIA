"""Private media compatibility layer. Legacy Supabase paths remain unchanged.
Only an explicit missing key allows fallback, never auth or transport errors.
"""
import os
from contextlib import contextmanager
import hashlib
from urllib.parse import urlsplit
from uuid import UUID
from railway_upload import client, origin

BUCKETS = frozenset({'videos-originais', 'project-upload-parts', 'project-lower-media', 'project-soundtracks', 'videos-editados'})
S3_SOURCE = 'source-railway-v2.mp4'
S3_MULTIPART_SOURCE = 'source-railway-multipart-v3.mp4'


def enabled():
    return os.getenv('RABBIT_MEDIA_S3_READS') == '1'


def new_upload_enabled(uid):
    if os.getenv('RABBIT_MEDIA_S3_WRITES') != '1':
        return False
    allow = {x.strip() for x in os.getenv('RABBIT_MEDIA_S3_USERS', '').split(',') if x.strip()}
    return enabled() and (uid in allow or os.getenv('RABBIT_MEDIA_S3_ALL_USERS') == '1')


def direct_upload_enabled(uid):
    allow={x.strip() for x in os.getenv('RABBIT_MEDIA_2GB_USERS','').split(',') if x.strip()}
    return new_upload_enabled(uid) and os.getenv('RABBIT_MEDIA_2GB_ENABLED')=='1' and uid in allow


def legacy_read_enabled(uid):
    """Existing customer media stays in Supabase unless specifically migrated."""
    allow = {x.strip() for x in os.getenv('RABBIT_MEDIA_S3_MIGRATED_USERS', '').split(',') if x.strip()}
    return enabled() and uid in allow


def source_is_s3(uid, project, source):
    return source in (f'{uid}/{project}/{S3_SOURCE}',f'{uid}/{project}/{S3_MULTIPART_SOURCE}')


def output_identity(path):
    if not isinstance(path,str):raise ValueError('Invalid output key')
    key_for('videos-editados',path)
    fields=path.split('/')
    if len(fields)!=4 or not fields[3].endswith('.mp4'):
        raise ValueError('Invalid output location')
    owner,project,job,filename=fields
    if any(str(UUID(x))!=x for x in (owner,project,job)):
        raise ValueError('Invalid output identity')
    return owner,project,job


def output_on_s3(path, project_source):
    owner,pid,_=output_identity(path)
    required=source_is_s3(owner,pid,project_source)
    if required:
        if not enabled() or head('videos-editados',path) is None:
            raise RuntimeError('Required private media unavailable')
        return True
    # Only explicitly migrated legacy accounts are eligible for S3 fallback.
    return legacy_read_enabled(owner) and head('videos-editados',path) is not None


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
    url=s3.generate_presigned_url('get_object', Params={'Bucket': name, 'Key': key_for(bucket, path)}, ExpiresIn=expires)
    target=urlsplit(url)
    expected=urlsplit(origin())
    if target.scheme!='https' or target.netloc!=expected.netloc or target.fragment or target.username or target.password:
        raise RuntimeError('Unexpected private media host')
    return url
