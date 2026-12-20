"""Authorized, key-free Reddit HTML import. No account, API, or gate bypass."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from . import connectors, public_import as public
from .safe_http import NetworkError, validate_public_url

HOSTS = {'reddit.com', 'www.reddit.com'}
CDNS = {'i.redd.it', 'v.redd.it'}
ROOT = re.compile(r'/((?:r)|(?:u)|(?:user))/([A-Za-z0-9_-]{2,32})(?:/(?:new|submitted|hot|top))?/?', re.I)
POST = re.compile(r'/(r|user|u)/([A-Za-z0-9_-]{2,32})/comments/([a-z0-9]+)(?:/[^/]+)?/?', re.I)
MAX_POSTS = 60


def normalize_source(raw):
    raw = raw.strip()
    if re.fullmatch(r'/?(?:r|u|user)/[\w-]+/?', raw, re.I):
        raw = 'https://www.reddit.com/' + raw.lstrip('/')
    if '#' in raw:
        raise ValueError('Remove URL fragments.')
    url = validate_public_url(raw)
    p = urlsplit(url)
    m = ROOT.fullmatch(p.path)
    if p.scheme != 'https' or p.hostname not in HOSTS or p.port is not None or p.query or p.fragment or not m:
        raise ValueError('Use r/community, u/username, or the equivalent public Reddit HTTPS URL.')
    category, name = m.groups()
    category = 'r' if category.lower() == 'r' else 'user'
    return f'https://www.reddit.com/{category}/{name.lower()}/' + ('new/' if category == 'r' else 'submitted/')


def _parts(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.port is not None or p.username or p.password or p.fragment:
        return None
    return p


def _post_url(value, base):
    try:
        p = _parts(validate_public_url(urljoin(base, str(value))))
        if not p or p.hostname not in HOSTS or not POST.fullmatch(p.path):
            return None
        return 'https://www.reddit.com' + p.path.rstrip('/') + '/'
    except ValueError:
        return None


def _file(value, base):
    try:
        url = public._checked(urljoin(base, str(value)), durable=True)
        p = _parts(url)
        if not p or p.hostname not in CDNS or p.query:
            return None
        kind = public._extension_kind(url)
        if kind == 'image' and p.hostname == 'i.redd.it' or kind == 'video' and p.hostname == 'v.redd.it':
            return url, kind
    except ValueError:
        pass
    return None


def _soup(html):
    if html.count('<') > 50000:
        raise NetworkError('Reddit page is too complex. Use a saved media archive.')
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else ''
    if public._GATE_TITLE.search(title) or soup.find('input', type='password') or soup.find('meta', attrs={'name':'robots','content':re.compile(r'\bnoimageindex\b', re.I)}):
        raise NetworkError('Reddit restricts this page. Import permitted saved files instead.')
    return soup


def _cards(soup):
    return soup.select('shreddit-post, article[data-post-id], div.thing.link')[:250]


def _card_url(card, base):
    for value in [card.get('permalink'), card.get('post-link'), card.get('data-permalink')]:
        if value and (url := _post_url(value, base)):
            return url
    for link in card.select('a[slot="title"][href], a.title[href], a[data-click-id="body"][href]')[:20]:
        if url := _post_url(link['href'], base):
            return url
    return None


def _author(card):
    return str(card.get('author') or card.get('data-author') or '').removeprefix('u/').lower()


def _matches(card, post, root):
    group, name = ROOT.fullmatch(urlsplit(root).path).groups()
    m = POST.fullmatch(urlsplit(post).path)
    if group == 'r':
        return m[1].lower() == 'r' and m[2].lower() == name
    return _author(card) == name or m[1].lower() in {'u','user'} and m[2].lower() == name


def _adult(card):
    return card.get("over-18") not in (None, "false", "0") or card.get("nsfw") not in (None, "false", "0")


def _media(card, post):
    title = card.get('post-title') or card.get('data-title') or 'Reddit post'
    heading = card.select_one('h1, h2, h3, a.title')
    if heading and title == 'Reddit post':
        title = heading.get_text(' ', strip=True)
    if _adult(card):
        return
    refs = [card.get('content-href'), card.get('data-url')]
    for node in card.select('img[src], img[data-src], video[src], source[src], a[href], shreddit-player[src], shreddit-player[preview]')[:300]:
        if node.find_parent(['shreddit-comment', 'nav', 'footer', 'aside']) or node.find_parent('video', controlslist=re.compile('nodownload', re.I)) or node.name == 'video' and 'nodownload' in str(node.get('controlslist','')).lower():
            continue
        if node.find_parent('shreddit-post') not in (None, card):
            continue
        refs.extend(node.get(k) for k in ('src','data-src','href'))
    for raw in refs:
        if raw and (media := _file(raw, post)):
            yield dict(url=media[0], kind=media[1], title=str(title)[:300], source_url=post, name_hints=[])


def _next(soup, page, root):
    for node in soup.select('a[rel="next"][href], span.next-button a[href], a[aria-label="Next"][href]')[:10]:
        try:
            p = _parts(validate_public_url(urljoin(page, node['href'])))
            if not p or p.hostname not in HOSTS or p.path.rstrip('/') != urlsplit(root).path.rstrip('/'):
                continue
            q = parse_qsl(p.query, max_num_fields=4)
            if not q or not all(k in {'after','count'} and re.fullmatch(r'[A-Za-z0-9_]{1,80}', v) for k,v in q) or not any(k=='after' for k,v in q):
                continue
            return urlunsplit(('https','www.reddit.com',p.path,p.query,''))
        except ValueError:
            continue
    return None


def load(ctx, session):
    """Discover only scoped post cards and direct Reddit-hosted media."""
    p = ctx.payload
    root = normalize_source(p['url'])
    if p.get('reddit_agreement') is not True or p.get('rights_confirmed') is not True:
        raise NetworkError('Written Reddit authorization and media rights are required.')
    result = connectors._empty('reddit', 'Reddit bulk import')
    seen_files, seen_posts, seen_pages = set(), set(), set()
    approved = {root}
    def target_ok(url):
        return url in approved or _file(url, root) is not None
    session.target_check = target_ok
    page = root
    def read(url):
        ctx.check()
        response = session.request(url, 3*1024**2, durable=True)
        if public._mime(response) not in {'text/html', 'application/xhtml+xml'}:
            raise NetworkError('Reddit did not return HTML. Use a saved archive.')
        if 'noimageindex' in response.headers.get('x-robots-tag','').lower():
            raise NetworkError('Reddit restricts indexing of this page.')
        return _soup(response.text)
    def collect(card, post):
        for item in _media(card, post):
            if len(result['media']) >= p['limit']:
                break
            if item['url'] not in seen_files and p['kind'] in {'all', item['kind']}:
                seen_files.add(item['url'])
                result['media'].append(item)
    for _ in range(p['max_pages']):
        if not page or page in seen_pages or len(seen_posts) >= MAX_POSTS or len(result['media']) >= p['limit']:
            break
        seen_pages.add(page)
        try:
            soup = read(page)
            for card in _cards(soup):
                post = _card_url(card, page)
                if not post or post in seen_posts or _adult(card) or not _matches(card, post, root):
                    continue
                if len(seen_posts) >= MAX_POSTS or len(result['media']) >= p['limit']:
                    break
                seen_posts.add(post)
                collect(card, post)
                # Gallery/post detail is only fetched when its listing contains no direct files.
                if not any(item['source_url'] == post for item in result['media']):
                    approved.add(post)
                    detail = read(post)
                    for sub in _cards(detail):
                        if _card_url(sub, post) == post and _matches(sub, post, root):
                            collect(sub, post)
                            break
            page = _next(soup, page, root)
            if page:
                approved.add(page)
        except NetworkError as exc:
            if not result['media'] or session.halted:
                raise
            result['warnings'].append(str(exc)[:200])
            break
    result['warnings'].append(f'Visited {len(seen_pages)} listing page(s), inspected {len(seen_posts)} post(s). Only directly exposed media is supported.')
    return result
