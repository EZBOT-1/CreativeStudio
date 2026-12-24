"""User-initiated online references for local chat."""
from urllib.parse import quote, urlsplit, urlunsplit

import requests

LOCAL_SEARXNG = 'http://127.0.0.1:8888'


def searxng_url(value):
    if not isinstance(value,str) or len(value)>500 or any(char.isspace() or ord(char)<32 or char=='\\' for char in value):
        raise ValueError('Enter the SearXNG server address.')
    url=urlsplit(value)
    if url.scheme not in {'http','https'} or not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment:
        raise ValueError('Use an HTTP or HTTPS server address without a password, query, or fragment.')
    path=url.path.rstrip('/')
    if path.endswith('/search'):
        path=path[:-7]
    return urlunsplit((url.scheme,url.netloc,path,'',''))


def search_searxng(question, server):
    endpoint=searxng_url(server or LOCAL_SEARXNG)+'/search'
    try:
        with requests.Session() as session:
            if urlsplit(endpoint).hostname in {'127.0.0.1','::1','localhost'}:
                session.trust_env=False
            response=session.get(endpoint,params={'q':' '.join(question.split())[:500],'format':'json','categories':'general'},
                                 timeout=(4,12),allow_redirects=False)
            if response.status_code==403:
                raise RuntimeError('SearXNG refused JSON. Enable json in search.formats on the server.')
            if response.is_redirect:
                raise RuntimeError('Use the final SearXNG server URL in Settings.')
            response.raise_for_status()
            data=response.json()
    except requests.exceptions.JSONDecodeError:
        raise RuntimeError('This server did not return SearXNG JSON results.') from None
    except requests.RequestException:
        raise RuntimeError('Could not reach SearXNG. Check its server address in Settings.') from None
    if not isinstance(data,dict) or not isinstance(data.get('results'),list):
        raise RuntimeError('This server did not return SearXNG JSON results.')
    sources=[]
    for row in data['results'][:12]:
        if not isinstance(row,dict):continue
        title,excerpt,address=(row.get(key) or '' for key in ('title','content','url'))
        if not all(isinstance(value,str) for value in (title,excerpt,address)) or not title.strip():continue
        try: target=urlsplit(address)
        except ValueError:continue
        if target.scheme in {'http','https'} and target.hostname and target.username is None and target.password is None:
            sources.append({'title':' '.join(title.split())[:200],'excerpt':' '.join(excerpt.split())[:500],'url':address})
        if len(sources)>=5:break
    return sources


def search_google(question, key):
    response = requests.post(
        'https://google.serper.dev/search',
        json={'q': ' '.join(question.split())[:500], 'num': 5},
        headers={'X-API-KEY': key},
        timeout=(5, 12), allow_redirects=False,
    )
    if response.status_code in (401, 403):
        raise RuntimeError('Serper rejected the API key. Replace it in Settings → Connected accounts, or check your Serper balance.')
    if response.status_code == 429:
        raise RuntimeError('Serper reached its search limit. Check your Serper balance or try again later.')
    response.raise_for_status()
    sources = []
    for result in response.json().get('organic', [])[:5]:
        title = ' '.join(result.get('title', '').split())[:200]
        excerpt = ' '.join(result.get('snippet', '').split())[:350]
        link = result.get('link', '')
        try:
            url = urlsplit(link)
        except ValueError:
            continue
        if (title and excerpt and url.scheme in ('http', 'https') and url.hostname
                and url.username is None and url.password is None):
            sources.append({'title': title, 'excerpt': excerpt, 'url': link})
    return sources


def search_wikipedia(question):
    query = ' '.join(question.split())[:500]
    response = requests.get(
        'https://en.wikipedia.org/w/api.php',
        params={
            'action': 'query', 'format': 'json', 'formatversion': 2,
            'generator': 'search', 'gsrsearch': query, 'gsrnamespace': 0, 'gsrlimit': 3,
            'prop': 'extracts', 'exintro': 1, 'explaintext': 1, 'exchars': 750, 'exlimit': 3,
        },
        headers={'User-Agent': 'CreativeStudio/0.7.3 (user-initiated desktop reference lookup)'},
        timeout=(5, 12), allow_redirects=False,
    )
    response.raise_for_status()
    data = response.json()
    if 'error' in data:raise RuntimeError('Wikipedia could not complete this search.')
    pages = sorted(data.get('query', {}).get('pages', []), key=lambda page: page.get('index', 0))
    sources = []
    for page in pages[:3]:
        title = page.get('title')
        excerpt = ' '.join(page.get('extract', '').split())[:750]
        if title and excerpt:
            sources.append({'title': title, 'excerpt': excerpt,
                            'url': 'https://en.wikipedia.org/wiki/' + quote(title.replace(' ', '_'))})
    return sources
