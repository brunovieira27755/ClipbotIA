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
from urllib.request import Request, urlopen
import json
import os
import re
import time

WIKIPEDIA = {'pt':'https://pt.wikipedia.org/w/api.php',
             'en':'https://en.wikipedia.org/w/api.php'}
COMMONS = 'https://commons.wikimedia.org/w/api.php'
CACHE_SECONDS = 24 * 3600
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_API_HOSTS = {'pt.wikipedia.org','en.wikipedia.org','commons.wikimedia.org'}
LICENSE_RE = re.compile(r'^(?:CC0|CC[ -]BY(?:[ -]SA)?|PUBLIC\s*DOMAIN|PD[- ])(?:[ \-]|$)', re.I)
STOPWORDS = set('a o e de da do das dos em no na nos nas um uma uns umas para por com sem que se um uma seja como quando este esta esse essa isso aquele mais menos video vídeo cortes corte editar edite encontre crie gere faça faca quero clipbot live gameplay jogo jogos imagem imagens pesquisa pesquise pesquisa pesquisar referências fonte fontes pra pro foi tinha esta tem são sao sou eles elas então sobre agora hoje ali mas muito realmente porque entre também voce você nove oito sete seis cinco quatro três tres dois duas um preserve preservar velocidade original pausa pausas sincronização sincronia abrir iniciar encontrar solicite criacao criação quero ajuste ajustar sem blur faça vc'.split())


class ResearchError(RuntimeError):
    pass


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__();self.parts=[]
    def handle_data(self, value):
        self.parts.append(value)


def safe_license_candidate(name):
    n=' '.join(str(name or '').upper().split())
    if any(blocked in n for blocked in ('-NC',' NC','-ND',' ND','NONCOMMERCIAL','NON-COMMERCIAL','NO DERIVATIVES','FAIR USE')):
        return False
    return bool(LICENSE_RE.match(n))


def plain_html(value):
    parser=_PlainText()
    parser.feed(str(value or ''))
    return ' '.join(unescape(''.join(parser.parts)).split())


def clean_query(value, max_words=8):
    text=' '.join(str(value or '').split())
    text=''.join(c for c in text if c.isprintable())[:180]
    text=re.sub(r'[\x00-\x1f<>\[\]{}|]', ' ', text)
    return ' '.join(text.split()[:max_words])


def contextual_queries(instruction='',segments=None,topic='',limit=3):
    """Conservative lexical cues; not claimed to be LLM semantics.

    Never look up generic terms like '9 cuts' as facts. Prefer explicit topic,
    then named entities from transcript, then content words from instruction.
    """
    if clean_query(topic):
        return [clean_query(topic)]
    text=' '.join(str(s.get('text','')) for s in (segments or [])[:55] if isinstance(s,dict))
    candidates=[]
    for match in re.finditer(r'\b[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ][\wÀ-ÿ-]{2,}(?:\s+[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ][\wÀ-ÿ-]{2,}){0,2}',text):
        q=clean_query(match.group(),max_words=4)
        if q and any(w.lower() not in STOPWORDS for w in q.split()):
            candidates.append(q)
    if not candidates:
        # For lower-cased transcripts, only use clear recurring content nouns.
        words=re.findall(r'\b[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9_-]{3,}\b',text.lower())
        frequent={w:words.count(w) for w in set(words) if w not in STOPWORDS}
        candidates.extend(w for w,n in sorted(frequent.items(),key=lambda kv:(-kv[1],kv[0])) if n>=2)
    if not candidates:
        request=str(instruction)
        request=re.sub(r'\b\d+\s*(?:cortes?|vídeos?|videos?|trechos?)\b','',request,flags=re.I)
        words=[w for w in re.findall(r'\b[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9_-]{3,}\b',request) if w.lower() not in STOPWORDS]
        # No external search if the user gave only editing instructions.
        candidates.extend(words[:4] if words else [])
    result=[];seen=set()
    for cand in candidates:
        key=cand.casefold()
        if key not in seen and cand:
            result.append(cand);seen.add(key)
        if len(result)>=max(1,min(3,int(limit))):break
    return result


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
        with urlopen(req,timeout=self.timeout) as response:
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
        query=clean_query(query)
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
            results.append({'title':title,'summary':snippet,
                            'url':p.get('fullurl',''),
                            'source':'Wikipedia '+language,'search_query':query,
                            'retrieved_at':datetime.now(timezone.utc).isoformat(),
                            'verified':False})
        return results[:int(limit)],cached

    def search_images(self,query,limit=5):
        query=clean_query(query)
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
            parsed=urlparse(url)
            if parsed.scheme!='https' or parsed.hostname!='upload.wikimedia.org':continue
            if not url.lower().split('?')[0].endswith(('.jpg','.jpeg','.png','.webp')):continue
            md=info.get('extmetadata') or {}
            def meta(k):return plain_html((md.get(k) or {}).get('value',''))
            license_name=meta('LicenseShortName') or meta('License')
            reuse_candidate=safe_license_candidate(license_name)
            title=str(p.get('title','')).removeprefix('File:')
            if not title or url in seen:continue
            seen.add(url)
            width=int(info.get('width') or 0);height=int(info.get('height') or 0)
            # Link/license metadata is necessary but is not a full legal review.
            result.append({'id':sha256(url.encode()).hexdigest()[:12],
                           'title':title,'url':url,
                           'page_url':info.get('descriptionurl',''),
                           'width':width,'height':height,
                           'license':license_name or 'não especificada',
                           'license_url':meta('LicenseUrl'),
                           'author':meta('Artist')[:300],
                           'attribution_required':meta('AttributionRequired'),
                           'usage_terms':meta('UsageTerms')[:300],
                           'reusable_candidate':reuse_candidate,
                           'requires_review':True,
                           'source':'Wikimedia Commons','search_query':query})
        tokens=set(w.casefold() for w in re.findall(r'\w+',query) if len(w)>2)
        result.sort(key=lambda item: (
            -len(tokens & set(w.casefold() for w in re.findall(r'\w+',item['title']))),
            -int(item['reusable_candidate']),
            -(item['width']>=640 and item['height']>=360)))
        return result[:int(limit)],cached

    def research(self,instruction='',segments=None,topic='',language='pt',max_queries=2):
        qs=contextual_queries(instruction,segments,topic,limit=max_queries)
        out={'engine':'free_wikimedia_v1','queries':qs,'facts':[],'images':[],
             'warnings':[],'sources_used':[],
             'searched_at':datetime.now(timezone.utc).isoformat(),
             'images_inserted':False,'automatic_publication':False,
             'note':'Pesquisa por palavras-chave; fontes requerem verificação humana e imagens exigem licença válida.'}
        if not qs:
            out['warnings'].append('Sem assunto identificável: informe um tema ou ative a transcrição.')
            return out
        for q in qs:
            try:
                f,c=self.search_facts(q,language=language)
                out['facts']+=f
                if f:out['sources_used'].append('Wikipedia')
            except Exception as exc:
                out['warnings'].append('Pesquisa factual '+q+': '+type(exc).__name__+' — '+str(exc)[:110])
            try:
                imgs,c=self.search_images(q)
                out['images']+=imgs
                if imgs:out['sources_used'].append('Wikimedia Commons')
            except Exception as exc:
                out['warnings'].append('Pesquisa de imagens '+q+': '+type(exc).__name__+' — '+str(exc)[:110])
        # Deduplicate and avoid retaining excessive provider content.
        out['facts']=list({x['url']:x for x in out['facts'] if x['url']}.values())[:6]
        out['images']=list({x['id']:x for x in out['images']}.values())[:10]
        out['sources_used']=sorted(set(out['sources_used']))
        return out


