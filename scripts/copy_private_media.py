"""Copy an explicit, reviewed legacy-media manifest; never delete or update rows.
Run from an isolated authorized environment, with cutover flags OFF. Default dry run.
Each source and target is SHA-256 checked, even on retry. No secret or object key logged.
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from urllib.parse import urlsplit, quote
from urllib.request import Request, HTTPRedirectHandler, build_opener
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import private_media


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError('Unexpected redirect')


def validate(rows):
    if not isinstance(rows,list) or len(rows)>10000:
        raise ValueError('Invalid manifest')
    seen=set()
    for row in rows:
        if set(row)!={'bucket','path','bytes','content_type'}:
            raise ValueError('Invalid manifest row')
        private_media.key_for(row['bucket'],row['path'])
        if (type(row['bytes']) is not int or not 0<row['bytes']<=200_000_000 or
            not isinstance(row['content_type'],str) or row['content_type'] not in ('video/mp4','audio/mpeg','image/jpeg','image/png','image/webp','application/octet-stream')):
            raise ValueError('Invalid media metadata')
        item=(row['bucket'],row['path'])
        if item in seen:raise ValueError('Duplicate manifest item')
        seen.add(item)
    return rows


def digest_stream(stream, limit, dest=None):
    sha=hashlib.sha256(); count=0
    while chunk:=stream.read(1024*1024):
        count+=len(chunk)
        if count>limit:raise ValueError('Source or target exceeds manifest')
        sha.update(chunk)
        if dest is not None:dest.write(chunk)
    if count!=limit:raise ValueError('Source or target incomplete')
    return sha.hexdigest()


def copy(row, source, key):
    bucket,path,n=row['bucket'],row['path'],row['bytes']
    req=Request(source+'/storage/v1/object/'+bucket+'/'+quote(path,safe='/'),headers={'apikey':key,'Authorization':'Bearer '+key})
    with tempfile.TemporaryFile() as data:
        with build_opener(NoRedirect).open(req,timeout=120) as response:
            source_hash=digest_stream(response,n,data)
        data.seek(0)
        private_media.put_new(bucket,path,data,n,row['content_type'])
        with private_media.open_object(bucket,path) as target:
            target_hash=digest_stream(target,n)
    if source_hash!=target_hash:raise ValueError('SHA-256 mismatch')
    return {**row,'sha256':source_hash}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--copy',action='store_true')
    parser.add_argument('--verified',type=Path,help='New local private JSON manifest; required for --copy')
    args=parser.parse_args()
    rows=validate(json.loads(args.manifest.read_text()))
    print(json.dumps({'objects':len(rows),'bytes':sum(r['bytes'] for r in rows),'copy':args.copy}))
    if not args.copy:return
    if private_media.enabled() or os.getenv('RABBIT_MEDIA_S3_WRITES')=='1':
        raise SystemExit('Run copy in an isolated environment with media flags disabled')
    if not args.verified or args.verified.exists():raise SystemExit('Choose a new private verified-manifest file')
    source=os.environ['SUPABASE_URL'].rstrip('/'); u=urlsplit(source)
    if (u.scheme!='https' or not u.hostname or not u.hostname.endswith('.supabase.co') or u.username or u.password or u.port or u.path or u.query or u.fragment):
        raise SystemExit('Invalid source project URL')
    key=os.environ['SUPABASE_SERVICE_ROLE_KEY']
    # fsync each verified record; resume using a new file, never overwrite a manifest.
    fd=os.open(args.verified,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as result:
        for index,row in enumerate(rows,1):
            try: verified=copy(row,source,key)
            except Exception as exc:raise SystemExit(f'Object {index} failed ({type(exc).__name__}); originals preserved') from None
            result.write(json.dumps(verified)+'\n'); result.flush(); os.fsync(result.fileno())
            print(f'{index}/{len(rows)} verified',flush=True)

if __name__=='__main__':main()
