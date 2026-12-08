"""Free, bounded research for ClipBot AI Studio.

Sources: pt/en Wikipedia MediaWiki Action API + Wikimedia Commons (File namespace).
Only fixed official HTTPS API endpoints are queried; zero paid APIs, no arbitrary
URL fetch, no silent use of licensed assets. Research is *evidence retrieval*,
not authoritative fact verification, semantic scene understanding, or publishing.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
import json
import math
import os
import re
import time
import unicodedata

WIKIPEDIA = {'pt':'https://pt.wikipedia.org/w/api.php',
             'en':'https://en.wikipedia.org/w/api.php'}
COMMONS = 'https://commons.wikimedia.org/w/api.php'
CACHE_SECONDS = 24 * 3600
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_API_HOSTS = {'pt.wikipedia.org','en.wikipedia.org','commons.wikimedia.org'}
LICENSE_RE = re.compile(r'^(?:CC0(?: 1\.0)?|CC BY(?:-SA)? (?:[1-4]\.0|2\.5)(?: [A-Z]{2})?|PUBLIC DOMAIN|PD[- ][A-Z0-9-]+)$', re.I)
IMAGE_SUFFIXES = ('.jpg','.jpeg','.png','.webp')
VIDEO_SUFFIXES = ('.webm','.ogv','.mp4')
STOPWORDS = set('a o e de da do das dos em no na nos nas um uma uns umas para por com sem que se um uma seja como quando este esta esse essa isso aquele mais menos video vídeo cortes corte editar edite encontre crie gere faça faca quero clipbot live gameplay jogo jogos imagem imagens pesquisa pesquise pesquisa pesquisar referências fonte fontes pra pro foi tinha esta tem são sao sou eles elas então sobre agora hoje ali mas muito realmente porque entre também voce você nove oito sete seis cinco quatro três tres dois duas um preserve preservar velocidade original pausa pausas sincronização sincronia abrir iniciar encontrar solicite criacao criação quero ajuste ajustar sem blur faça vc'.split())


class ResearchError(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Check before an intermediary can receive any portion of the topic.
        raise ResearchError('Redirecionamento não autorizado')


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__();self.parts=[]
    def handle_data(self, value):
        self.parts.append(value)


def safe_license_candidate(name):
    n=' '.join(str(name or '').upper().split())
    if any(blocked in n for blocked in ('-NC',' NC','-ND',' ND','NONCOMMERCIAL','NON-COMMERCIAL','NO DERIVATIVES','FAIR USE')):
        return False
    return bool(LICENSE_RE.fullmatch(n))


def plain_html(value):
    parser=_PlainText()
    parser.feed(str(value or ''))
    return ' '.join(unescape(''.join(parser.parts)).split())


def approved_topic(value):
    """Only the explicitly entered public subject may become an outbound query."""
    if not isinstance(value, str):
        return ''
    value = value.strip()
    if not 1 <= len(value) <= 180 or any(not c.isprintable() for c in value):
        return ''
    if any(c in '<>[]{}|' for c in value):
        return ''
    return value


def _term_tokens(value):
    chars = unicodedata.normalize('NFKD', value.casefold())
    return re.findall(r'\w+', ''.join(c for c in chars if not unicodedata.combining(c)))


def _aligned_word_bounds(segment, expected_tokens, start, end):
    words = segment.get('words')
    if not isinstance(words, list):
        return []
    tokens, bounds = [], []
    for word in words:
        if not isinstance(word, dict) or not isinstance(word.get('text'), str):
            return []
        try:
            word_start, word_end = float(word['start']), float(word['end'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return []
        if not math.isfinite(word_start) or not math.isfinite(word_end) or word_end<=word_start:
            return []
        word_start, word_end = max(start, word_start), min(end, word_end)
        if word_end<=word_start or (bounds and word_start<bounds[-1][0]):
            return []
        word_tokens = _term_tokens(word['text'])
        tokens.extend(word_tokens)
        bounds.extend([(word_start, word_end)] * len(word_tokens))
    return bounds if tokens == expected_tokens else []


def matching_cues(segments, topic):
    """Match complete terms in transcript locally; never send the cue or quote."""
    needle = _term_tokens(approved_topic(topic))
    if not needle or not any(len(word) >= 3 and word not in STOPWORDS for word in needle):
        return []
    out = []
    previous = None
    for segment in segments or ():
        if not isinstance(segment, dict) or not isinstance(segment.get('text'), str):
            previous = None
            continue
        try:
            start, end = float(segment['start']), float(segment['end'])
        except (KeyError, TypeError, ValueError, OverflowError):
            previous = None
            continue
        if not (math.isfinite(start) and math.isfinite(end) and 0<=start<end):
            previous = None
            continue
        passage = ' '.join(segment['text'].split())
        current = _term_tokens(passage)
        bounds = _aligned_word_bounds(segment, current, start, end)
        size = len(needle)
        if previous is not None and 0<=start-previous[1]<=0.6:
            # A compound name can cross a nearby Whisper segment boundary.
            left = previous[3]
            for n in range(1, min(len(left), size-1)+1):
                if left[-n:]+current[:size-n] == needle:
                    precise = bool(previous[4] and bounds)
                    out.append({'start':previous[4][-n][0] if precise else previous[0],
                                'end':bounds[size-n-1][1] if precise else end,
                                'text':(previous[2]+' '+passage)[:320], 'match':'exact',
                                'timing':'word' if precise else 'segment'})
                    break
        for i in range(len(current)-size+1):
            if current[i:i+size] != needle:
                continue
            out.append({'start':bounds[i][0] if bounds else start,
                        'end':bounds[i+size-1][1] if bounds else end,
                        'text':passage[:320], 'match':'exact',
                        'timing':'word' if bounds else 'segment'})
            if not bounds or len(out)>=12:
                break
        previous = (start, end, passage, current, bounds)
        if len(out)>=12:
            return out[:12]
    return out



_MENTION = re.compile(
    r"\b(?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\w-]+(?:\s+(?:d[aeos]|das|dos)\s+|\s+)"
    r"[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9][\w-]*(?:\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9][\w-]*){0,2}|[A-Z]{3,9})\b"
)


def local_topics(segments, clip_start, clip_end):
    """Suggest public-topic candidates for human editing; this does no I/O."""
    visible = [s for s in segments
               if clip_start <= s["start"] < s["end"] <= clip_end][:160]
    names = []
    seen = set()
    for seg in visible:
        for found in _MENTION.finditer(seg["text"]):
            name = found.group(0)
            key = tuple(_term_tokens(name))
            if not key or key in seen or all(w in STOPWORDS for w in key):
                continue
            seen.add(key)
            nearby=[t for t in visible if t["end"]>=seg["start"]-.65 and t["start"]<=seg["end"]+.65]
            matches=matching_cues(nearby,name)
            cue=next((m for m in matches if seg["start"]<=m["start"]<m["end"]<=seg["end"]),None)
            if cue:
                names.append({"topic":name,"start":cue["start"],"end":cue["end"],
                              "context":cue["text"][:180],"timing":cue["timing"]})
            if len(names)==4:
                return names
    return names


def _allowed_https_url(value, hosts):
    if not isinstance(value, str):
        return False
    try:
        parsed = urlparse(value)
        return (parsed.scheme == 'https' and parsed.hostname in hosts
                and not (parsed.username or parsed.password)
                and parsed.port in (None, 443))
    except ValueError:
        return False


def _license_review_status(name, url, author, source_url):
    """A reuse candidate is never permission to publish automatically."""
    if not safe_license_candidate(name) or not source_url:
        return 'uncertain'
    normalized = ' '.join(name.upper().split())
    if normalized.startswith(('CC BY', 'CC0')):
        if not _allowed_https_url(url, {'creativecommons.org', 'www.creativecommons.org'}):
            return 'uncertain'
        path = urlparse(url).path.rstrip('/').casefold()
        if normalized.startswith('CC BY'):
            identifier = 'by-sa' if normalized.startswith('CC BY-SA') else 'by'
            version = normalized.split()[2]
            if not author or author.casefold() in {'unknown','desconhecido','n/a','-'}:
                return 'uncertain'
            if not (path == f'/licenses/{identifier}/{version}' or
                    path.startswith(f'/licenses/{identifier}/{version}/')):
                return 'uncertain'
        elif path != '/publicdomain/zero/1.0' and not path.startswith('/publicdomain/zero/1.0/'):
            return 'uncertain'
        return 'metadata_present'
    # Public-domain status may vary by jurisdiction; attribution metadata still helps.
    return 'verify_public_domain'


class ResearchEngine:
    def __init__(self,cache_dir,fetch_json=None,clock=None,timeout=8):
        self.cache_dir=Path(cache_dir)
        self.cache_dir.mkdir(parents=True,exist_ok=True)
        self.fetch_json=fetch_json or self._network_json
        self.clock=clock or time.time
        self.timeout=max(2,min(15,int(timeout)))
        self.calls=0
        self.max_calls=6
        self.min_gap=.35
        self.last_call=0.

    def _network_json(self,url):
        parsed=urlparse(url)
        if parsed.scheme!='https' or parsed.hostname not in ALLOWED_API_HOSTS or parsed.path!='/w/api.php':
            raise ResearchError('Endpoint externo não autorizado')
        contact=os.getenv('CLIPBOT_RESEARCH_CONTACT','contato-nao-configurado')[:110]
        ua=f'ClipBotAIResearch/4.3.1 (Rabbit Design; contact: {contact}) Python-urllib'
        req=Request(url,headers={'User-Agent':ua,'Accept':'application/json'})
        with build_opener(_NoRedirect()).open(req,timeout=self.timeout) as response:
            actual=urlparse(response.geturl())
            if actual.scheme!='https' or actual.hostname not in ALLOWED_API_HOSTS:
                raise ResearchError('Redirecionamento não autorizado')
            data=response.read(MAX_RESPONSE_BYTES+1)
            if len(data)>MAX_RESPONSE_BYTES:raise ResearchError('Resposta da API excedeu limite de 2MB')
            return json.loads(data.decode('utf-8'))

    def _request(self,endpoint,params):
        url=endpoint+'?'+urlencode(params)
        key=sha256(url.encode()).hexdigest()
        path=self.cache_dir/(key+'.json')
        if path.is_file():
            try:
                cache=json.loads(path.read_text(encoding='utf-8'))
                if self.clock()-float(cache['timestamp'])<CACHE_SECONDS:
                    return cache['data'],True
            except (ValueError,KeyError,OSError,TypeError):pass
        if self.calls>=self.max_calls:raise ResearchError('Limite de seis consultas por pesquisa atingido')
        now=self.clock()
        if self.last_call and now-self.last_call<self.min_gap:
            time.sleep(self.min_gap-(now-self.last_call))
        self.calls+=1
        self.last_call=self.clock()
        result=self.fetch_json(url)
        if not isinstance(result,dict) or result.get('error'):
            raise ResearchError('API retornou erro: '+str(result.get('error') if isinstance(result,dict) else '')[:160])
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'timestamp':self.clock(),'data':result},ensure_ascii=False),encoding='utf-8')
        os.replace(tmp,path)
        return result,False

    def search_facts(self,query,language='pt',limit=3):
        query=approved_topic(query)
        if not query: return [],False
        endpoint=WIKIPEDIA.get(language,WIKIPEDIA['pt'])
        params={'action':'query','format':'json','formatversion':'2',
                'generator':'search','gsrsearch':query,'gsrnamespace':'0',
                'gsrlimit':min(5,int(limit)), 'prop':'extracts|info',
                'exintro':'1','explaintext':'1','exchars':'750','inprop':'url','maxlag':'5'}
        data,cached=self._request(endpoint,params)
        pages=data.get('query',{}).get('pages',[])
        results=[]
        for p in pages:
            if p.get('missing') or not isinstance(p.get('title'),str):continue
            title=p['title']
            snippet=' '.join(str(p.get('extract','')).split())[:750]
            if not snippet:continue
            page_url=p.get('fullurl','')
            if not _allowed_https_url(page_url, {'pt.wikipedia.org','en.wikipedia.org'}):
                continue
            results.append({'title':title,'summary':snippet,
                            'url':page_url,
                            'source':'Wikipedia '+language,'search_query':query,
                            'retrieved_at':datetime.now(timezone.utc).isoformat(),
                            'verified':False})
        return results[:int(limit)],cached

    def search_assets(self,query,limit=5):
        query=approved_topic(query)
        if not query:return [],False
        params={'action':'query','format':'json','formatversion':'2',
                'generator':'search','gsrnamespace':'6','gsrsearch':query,
                'gsrlimit':min(12,max(3,int(limit)*2)),
                'prop':'imageinfo','iiprop':'url|size|extmetadata','iiextmetadatalanguage':'en',
                'maxlag':'5'}
        data,cached=self._request(COMMONS,params)
        pages=data.get('query',{}).get('pages',[])
        result=[];seen=set()
        for p in pages:
            info=(p.get('imageinfo') or [{}])[0]
            if not isinstance(info,dict):continue
            url=str(info.get('url',''))
            # Never download arbitrary URLs as a result of a search.
            if not _allowed_https_url(url, {'upload.wikimedia.org'}):continue
            path=urlparse(url).path.casefold()
            kind=('image' if path.endswith(IMAGE_SUFFIXES) else
                  'video' if path.endswith(VIDEO_SUFFIXES) else None)
            if kind is None:continue
            md=info.get('extmetadata') or {}
            def meta(k):return plain_html((md.get(k) or {}).get('value',''))
            license_name=meta('LicenseShortName') or meta('License')
            title=str(p.get('title','')).removeprefix('File:')
            if not title or url in seen:continue
            seen.add(url)
            try:
                width=max(0,int(info.get('width') or 0))
                height=max(0,int(info.get('height') or 0))
            except (ValueError, TypeError, OverflowError):
                width=height=0
            page_url=info.get('descriptionurl','')
            if not _allowed_https_url(page_url, {'commons.wikimedia.org'}) or not urlparse(page_url).path.startswith('/wiki/File:'):
                page_url=''
            license_url=meta('LicenseUrl')
            if not _allowed_https_url(license_url, {'creativecommons.org','www.creativecommons.org'}):
                license_url=''
            author=meta('Artist')[:300]
            license_status=_license_review_status(license_name,license_url,author,page_url)
            description=meta('ImageDescription')[:600]
            try:
                quality = min(width * 16//9, height) if width>0 and height>0 else 0
            except ArithmeticError:
                quality=0
            tokens=set(_term_tokens(query))-STOPWORDS
            similarity=len(tokens & set(_term_tokens(title+' '+description))) / max(1,len(tokens))
            # Link/license metadata is necessary but is not a full legal review.
            result.append({'id':sha256(url.encode()).hexdigest()[:12],
                           'title':title,'url':url,'kind':kind,
                           'page_url':page_url,
                           'width':width,'height':height,
                           'license':license_name or 'não especificada',
                           'license_url':license_url,
                           'author':author,
                           'attribution_required':meta('AttributionRequired'),
                           'usage_terms':meta('UsageTerms')[:300],
                           'reusable_candidate':license_status=='metadata_present',
                           'license_status':license_status,
                           'match_score':round(similarity,3),
                           'potential_crop_height':quality,
                           'usage':'unverified_match' if similarity>=0.6 else 'illustration_only',
                           'requires_review':True,
                           'automatic_placement':False,
                           'source':'Wikimedia Commons','search_query':query})
        result.sort(key=lambda item: (-int(item['reusable_candidate']), -item['match_score'],
                                      -min(1920,item['potential_crop_height']),item['title'].casefold()))
        return result[:int(limit)],cached

    def search_images(self,query,limit=5):
        assets,cached=self.search_assets(query,limit)
        return [asset for asset in assets if asset['kind']=='image'],cached

    def research(self,instruction='',segments=None,topic='',language='pt',max_queries=2):
        # Keep the historical argument shape for callers, but never use the
        # instruction or transcript to decide what leaves the worker.
        topic=approved_topic(topic)
        qs=[topic] if topic else []
        out={'engine':'approved_wikimedia_v2','queries':qs,'facts':[],'images':[],'assets':[],
             'cues':matching_cues(segments,topic),
             'warnings':[],'sources_used':[],
             'searched_at':datetime.now(timezone.utc).isoformat(),
             'images_inserted':False,'automatic_publication':False,
             'note':'Pesquisa por palavras-chave; fontes requerem verificação humana e imagens exigem licença válida.'}
        if not qs:
            out['warnings'].append('Nenhum termo foi enviado. As sugestões locais não saem do Rabbit.')
            return out
        for q in qs:
            try:
                f,c=self.search_facts(q,language=language)
                out['facts']+=f
                if f:out['sources_used'].append('Wikipedia')
            except Exception as exc:
                out['warnings'].append('Não foi possível consultar a Wikipédia ('+type(exc).__name__+').')
            try:
                assets,c=self.search_assets(q)
                out['assets']+=assets
                if assets:out['sources_used'].append('Wikimedia Commons')
            except Exception as exc:
                out['warnings'].append('Não foi possível consultar o Wikimedia Commons ('+type(exc).__name__+').')
        # Deduplicate and avoid retaining excessive provider content.
        out['facts']=list({x['url']:x for x in out['facts'] if x['url']}.values())[:6]
        out['assets']=list({x['id']:x for x in out['assets']}.values())[:10]
        out['images']=[asset for asset in out['assets'] if asset['kind']=='image']
        out['sources_used']=sorted(set(out['sources_used']))
        return out


