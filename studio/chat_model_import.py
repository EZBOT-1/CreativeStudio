"""Conservative no-I/O parser for reviewed model and workflow requests."""
import re
from urllib.parse import urlsplit

PART = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z')
SEND = re.compile(r'^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:add|install|import|find)\s+(?P<name>[^?\n]{2,230}?)[?!.]?\s*$',re.I)
SIZE = re.compile(r'(?<!\w)(\d+(?:\.\d+)?\s*[bm])\b',re.I)

def words(text):
    return ' '.join(re.findall(r'[a-z0-9]+',str(text).casefold()))

def public_source(value):
    if not isinstance(value,str) or len(value)>1200 or any(ord(ch)<33 for ch in value):return None
    try:
        u=urlsplit(value)
        if u.scheme!='https' or u.username is not None or u.password is not None or u.port is not None:return None
    except ValueError:return None
    host=(u.hostname or '').lower()
    if host not in ('huggingface.co','github.com','raw.githubusercontent.com'):return None
    path=u.path.strip('/').split('/')
    if len(path)<2 or any(not PART.fullmatch(x) or '..' in x for x in path):return None
    owner,repo,*extra=path
    if host=='huggingface.co':
        if not u.query and not u.fragment and u.path.rstrip('/').casefold()=='/collections/sandflow/dust':
            return {'kind':'model','repo':'Sandflow/dust-research-v1-comfyui','url':value}
        if owner.lower() in {'api','datasets','spaces','collections','organizations'}:return None
        if extra and (extra[0] not in {'tree','blob','resolve'} or len(extra)<2):return None
        return {'kind':'model','repo':owner+'/'+repo,'url':value}
    if host=='raw.githubusercontent.com':
        if len(extra)<2 or not extra[-1].lower().endswith('.json'):return None
    elif extra and not (extra[0]=='tree' and len(extra)>1 or extra[0]=='blob' and len(extra)>2 and extra[-1].lower().endswith('.json')):return None
    return {'kind':'workflow','repo':owner+'/'+repo.removesuffix('.git'),'url':value}

def model_link(row):
    for key in ('source_url','model_url','url','publisher_url'):
        link=public_source(row.get(key))
        if link:return link
    repo=row.get('repo')
    if isinstance(repo,str):return public_source('https://huggingface.co/'+repo)

def request(text,rows):
    if not isinstance(text,str) or len(text)>1200:return None
    stripped=text.strip()
    explicit=SEND.fullmatch(stripped)
    urls=re.findall(r'https://[^\s<>]+',stripped)
    if len(urls)==1 and (stripped==urls[0] or explicit):
        link=public_source(urls[0].rstrip(').,'))
        if link:
            repo=link['repo'].casefold()
            known=[row for row in rows if row.get('source_verified') is True and (src:=model_link(row)) and src['repo'].casefold()==repo]
            if not known and repo in {'sandflow/dust-research-v1-9b','sandflow/dust-research-v1-4b','sandflow/dust-research-v1-2b'}:
                size=repo[-2:]
                known=[row for row in rows if row.get('source_verified') is True and row.get('id')=='sandflow-dust-'+size]
            if known and not (link['kind']=='workflow' and '.json' in link['url'].lower()):return {'kind':'matches','query':repo,'rows':known[:8],'missing':[]}
            return link
        return None
    if not explicit:return None
    query=re.sub(r'\s+(?:to|into|in)\s+(?:my |the )?(?:central )?(?:models|model library|catalog|creative studio)\s*$','',explicit['name'],flags=re.I).strip()
    query=re.sub(r'^(?:the |my )?(?:models?\s+)(?=\w)','',query,flags=re.I)
    sizes=list(dict.fromkeys(size.lower().replace(' ','') for size in SIZE.findall(query)))
    family=words(SIZE.split(query,maxsplit=1)[0]).removesuffix(' models').removesuffix(' model')
    if not family or len(family)<3:return None
    def matches(row,size=None):
        if row.get('source_verified') is not True or not model_link(row):return False
        name=words(row.get('name',''))
        if not size:return name==family
        return f' {family} ' in f' {name} ' and size in {s.lower().replace(' ','') for s in SIZE.findall(str(row.get('name','')))}
    result=[]; missing=[]
    for size in sizes or [None]:
        candidates=[row for row in rows if matches(row,size)]
        if candidates:result.extend(candidates[:4])
        else:missing.append(size or query)
    if result:return {'kind':'matches','query':family if sizes else query,'rows':result[:12],'missing':missing}
    if not (sizes or re.search(r'\bmodels?\b',explicit['name'],re.I) or len(family.split())<4 and explicit[0].lower().lstrip().startswith('install ')):return None
    return {'kind':'model','repo':query,'url':None}

