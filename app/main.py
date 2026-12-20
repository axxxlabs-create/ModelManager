import asyncio, ipaddress, re, sqlite3, threading, time, subprocess, shutil, json, queue, io, os, socket, hashlib
from modelmanager.crawl_queue import CrawlQueue
from modelmanager.connectors import _owned_descendants
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup
from flask import Flask, jsonify, request, send_file, abort
from app.upscaler import engine_status
try:
 from PIL import Image, ImageOps
except Exception:
 Image=None; ImageOps=None

BASE=Path(__file__).resolve().parent.parent
DATA=Path(os.environ.get('IMAGESPIDER_DATA_DIR', str(Path.home()/'.imagespider'))).expanduser(); DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/'imagespider.sqlite3'; ENHANCED=DATA/'enhanced'; ENHANCED.mkdir(parents=True,exist_ok=True); UA='ImageSpider/0.2 (local personal image indexer)'
EXT={'.jpg','.jpeg','.png','.webp','.gif','.bmp','.avif','.tif','.tiff','.svg'}
VIDEO_EXT={'.mp4','.m4v','.webm','.ogv','.ogg','.mov'}
app=Flask(__name__,static_folder=str(BASE/'app'/'static'),static_url_path='/static')
state={'running':False,'visited':0,'images':0,'errors':0,'message':'Idle'}
lock=threading.Lock()
tiktok_state={'running':False,'targets_total':0,'targets_done':0,'current':'','downloaded':0,'message':'Idle','log':[]}
tiktok_lock=threading.Lock()
tiktok_proc=None
tiktok_stop=threading.Event()
job_wakeup=threading.Event()
job_worker_started=False
job_worker_guard=threading.Lock()
def conn():
 c=sqlite3.connect(DB,timeout=30); c.row_factory=sqlite3.Row; c.execute('PRAGMA busy_timeout=30000'); c.execute('PRAGMA foreign_keys=ON'); return c
def strict_int(value):
 if isinstance(value,bool):raise ValueError('Boolean is not an integer input')
 if isinstance(value,float) and not value.is_integer():raise ValueError('Fractional values are not accepted')
 text=str(value).strip()
 if not re.fullmatch(r'[+-]?\d+',text):raise ValueError('Expected an integer')
 return int(text)

def fts_query(value):
 tokens=re.findall(r"[\w-]+",value or '',flags=re.UNICODE)
 return ' AND '.join('\"'+t.replace('\"','\"\"')+'\"' for t in tokens)
def init():
 with conn() as c:
  c.execute('PRAGMA journal_mode=WAL')
  c.execute('PRAGMA synchronous=NORMAL')
  image_fts_exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='image_fts'").fetchone()
  video_fts_exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_fts'").fetchone()
  c.execute('''CREATE TABLE IF NOT EXISTS images(id INTEGER PRIMARY KEY,url TEXT UNIQUE,source_page TEXT,title TEXT DEFAULT '',alt TEXT DEFAULT '',filename TEXT DEFAULT '',source TEXT DEFAULT 'web',local_path TEXT,added_at INTEGER,discovery_method TEXT DEFAULT 'img:src')''')
  cols={r['name'] for r in c.execute('PRAGMA table_info(images)')}
  if 'discovery_method' not in cols:c.execute("ALTER TABLE images ADD COLUMN discovery_method TEXT DEFAULT 'img:src'")
  c.execute('CREATE TABLE IF NOT EXISTS pages(url TEXT PRIMARY KEY,title TEXT,crawled_at INTEGER,status INTEGER)')
  c.execute('CREATE TABLE IF NOT EXISTS image_features(image_id INTEGER PRIMARY KEY,width INTEGER NOT NULL,height INTEGER NOT NULL,dhash TEXT NOT NULL,checked_at INTEGER NOT NULL,FOREIGN KEY(image_id) REFERENCES images(id) ON DELETE CASCADE)')
  c.execute('''CREATE TABLE IF NOT EXISTS videos(id INTEGER PRIMARY KEY,url TEXT UNIQUE,source_page TEXT,title TEXT DEFAULT '',filename TEXT DEFAULT '',source TEXT DEFAULT 'web',local_path TEXT,added_at INTEGER)''')
  c.execute('''CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'queued',progress TEXT DEFAULT '',message TEXT DEFAULT 'Waiting',created_at INTEGER NOT NULL,updated_at INTEGER NOT NULL)''')
  c.execute('CREATE TABLE IF NOT EXISTS service_heartbeats(service TEXT PRIMARY KEY,updated_at INTEGER NOT NULL,pid INTEGER)')
  c.execute("UPDATE jobs SET status='cancelled',message='Cancelled' WHERE status='cancelling' AND kind='crawl'")
  c.execute("UPDATE jobs SET status='queued',message='Requeued after app restart' WHERE status='running' AND kind!='upscale'")
  c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS image_fts USING fts5(title,alt,filename,source_page,content='images',content_rowid='id')")
  c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS video_fts USING fts5(title,filename,source_page,content='videos',content_rowid='id')")
  c.executescript('''CREATE TRIGGER IF NOT EXISTS images_ai AFTER INSERT ON images BEGIN INSERT INTO image_fts(rowid,title,alt,filename,source_page) VALUES(new.id,new.title,new.alt,new.filename,new.source_page); END;
  CREATE TRIGGER IF NOT EXISTS images_ad AFTER DELETE ON images BEGIN INSERT INTO image_fts(image_fts,rowid,title,alt,filename,source_page) VALUES('delete',old.id,old.title,old.alt,old.filename,old.source_page); END;
  CREATE TRIGGER IF NOT EXISTS images_au AFTER UPDATE ON images BEGIN INSERT INTO image_fts(image_fts,rowid,title,alt,filename,source_page) VALUES('delete',old.id,old.title,old.alt,old.filename,old.source_page); INSERT INTO image_fts(rowid,title,alt,filename,source_page) VALUES(new.id,new.title,new.alt,new.filename,new.source_page); END;
  CREATE TRIGGER IF NOT EXISTS videos_ai AFTER INSERT ON videos BEGIN INSERT INTO video_fts(rowid,title,filename,source_page) VALUES(new.id,new.title,new.filename,new.source_page); END;
  CREATE TRIGGER IF NOT EXISTS videos_ad AFTER DELETE ON videos BEGIN INSERT INTO video_fts(video_fts,rowid,title,filename,source_page) VALUES('delete',old.id,old.title,old.filename,old.source_page); END;
  CREATE TRIGGER IF NOT EXISTS videos_au AFTER UPDATE ON videos BEGIN INSERT INTO video_fts(video_fts,rowid,title,filename,source_page) VALUES('delete',old.id,old.title,old.filename,old.source_page); INSERT INTO video_fts(rowid,title,filename,source_page) VALUES(new.id,new.title,new.filename,new.source_page); END;''')
  if not image_fts_exists:c.execute("INSERT INTO image_fts(image_fts) VALUES('rebuild')")
  if not video_fts_exists:c.execute("INSERT INTO video_fts(video_fts) VALUES('rebuild')")
init()
from app.cms import init_cms
init_cms(app, conn, DATA)
def norm(u):
 try:
  p=urlparse(str(u).strip())
  if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:return None
  try:
   if not ipaddress.ip_address(p.hostname).is_global:return None
  except ValueError:
   if p.hostname.lower() in ('localhost','localhost.localdomain'):return None
  return p._replace(fragment='').geturl()
 except Exception:return None

def bounded_public_response(url, max_bytes=3*1024*1024, timeout=15, method='GET'):
 # Reuse the new transport: actual sockets are pinned to validated public IPs.
 # Keep an httpx response shape so the preserved discovery code stays unchanged.
 from modelmanager.safe_http import fetch
 result=fetch(url,method=method,max_bytes=max_bytes,timeout=timeout,max_redirects=0)
 return httpx.Response(result.status,headers=result.headers,content=result.body,request=httpx.Request(method,result.url))

async def bounded_public_response_async(url, max_bytes=3*1024*1024, timeout=15, method='GET'):
 return await asyncio.to_thread(bounded_public_response,url,max_bytes,timeout,method)

class CrawlRateLimited(RuntimeError):
 pass

async def crawl_response(url,**kwargs):
 response=await bounded_public_response_async(url,**kwargs)
 if response.status_code==429:
  raise CrawlRateLimited('The site requested fewer requests (HTTP 429). Wait before retrying the crawl.')
 return response

def public_host(url):
 try:
  parsed=urlparse(url);host=parsed.hostname
  if not host or host.lower().endswith(('.localhost','.local','.internal','.test')):return False
  port=parsed.port or (443 if parsed.scheme=='https' else 80)
  try:
   addresses={ipaddress.ip_address(host)}
  except ValueError:
   infos=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
   addresses={ipaddress.ip_address(info[4][0]) for info in infos}
  return bool(addresses) and all(address.is_global for address in addresses)
 except (OSError,ValueError,TypeError):
  return False

def parse_srcset(value):
 out=[]
 for part in (value or '').split(','):
  bits=part.strip().split()
  if bits:out.append(bits[0])
 return out

def image_candidates_from_page(soup, page_url, page_title=''):
 found=[]
 def add(raw, method, alt=''):
  if not isinstance(raw,str):return
  raw=raw.strip().strip(chr(34)+chr(39))
  if not raw or raw.startswith(('data:','blob:','javascript:','#')) or len(raw)>4096:return
  found.append((raw,method,str(alt or '')[:500]))
 for tag in soup.find_all('img'):
  try:
   w=int(tag.get('width') or 0);h=int(tag.get('height') or 0)
   if w and h and w<40 and h<40:continue
  except (TypeError,ValueError):pass
  alt=tag.get('alt') or tag.get('title') or ''
  for key in ('src','data-src','data-original','data-lazy-src','data-original-src','data-url','data-image','data-fallback-src'):
   add(tag.get(key),'img:'+key,alt)
  for raw in parse_srcset(tag.get('srcset') or tag.get('data-srcset')):add(raw,'img:srcset',alt)
 # One pass includes every picture's sources, even with nested markup.
 for src in soup.find_all('source'):
  if (src.get('type') or '').lower().startswith('video/'):continue
  for raw in parse_srcset(src.get('srcset') or src.get('data-srcset')):add(raw,'picture:srcset')
  if src.get('src') and Path(urlparse(src['src']).path.lower()).suffix not in VIDEO_EXT:add(src['src'],'source:src')
 for tag in soup.find_all('meta'):
  key=(tag.get('property') or tag.get('name') or tag.get('itemprop') or '').lower()
  if key in ('og:image','og:image:url','og:image:secure_url','twitter:image','twitter:image:src','image','thumbnail','thumbnailurl') or key.endswith(':image'):
   add(tag.get('content'),'meta:'+key)
 for tag in soup.find_all('link'):
  rel=' '.join(tag.get('rel') or []).lower()
  if 'image_src' in rel or ('preload' in rel and tag.get('as')=='image'):add(tag.get('href'),'link:'+rel)
 for tag in soup.find_all('a',href=True):
  path=urlparse(tag['href']).path.lower()
  if Path(path).suffix in EXT:add(tag['href'],'anchor:image')
  elif re.search(r'/(image|images|photo|photos|picture|media)(/|$)',path):add(tag['href'],'anchor:probe')
 for tag in soup.find_all(['amp-img','amp-anim','image']):
  for key in ('src','srcset','data-src','href','xlink:href'):
   value=tag.get(key)
   if key=='srcset':
    for raw in parse_srcset(value):add(raw,'custom-image:srcset')
   else:add(value,'custom-image:'+key)
 for tag in soup.find_all(attrs={'background':True}):add(tag.get('background'),'legacy:background')
 for tag in soup.find_all('input',type='image'):add(tag.get('src'),'input:image')
 for tag in soup.find_all('image'):
  add(tag.get('href') or tag.get('xlink:href'),'svg:image')
 for tag in soup.find_all(attrs={'itemprop':True}):
  if (tag.get('itemprop') or '').lower() in ('image','thumbnailurl','contenturl'):
   add(tag.get('content') or tag.get('src') or tag.get('href'),'microdata:'+tag.get('itemprop',''))
 def walk_json(obj):
  if isinstance(obj,dict):
   for k,v in obj.items():
    kl=str(k).lower()
    if kl in ('image','images','thumbnailurl','thumbnail_url','ogimage','imageurl','image_url','contenturl'):
     for val in (v if isinstance(v,list) else [v]):
      if isinstance(val,str):add(val,'json:'+kl)
      elif isinstance(val,dict):
       for kk in ('url','contentUrl','thumbnailUrl','src'):add(val.get(kk),'json:'+kl)
    walk_json(v)
  elif isinstance(obj,list):
   for v in obj:walk_json(v)
 for script in soup.find_all('script'):
  raw=script.string or script.get_text() or ''
  if not raw or len(raw)>2_000_000:continue
  typ=(script.get('type') or '').lower()
  if 'json' in typ or script.get('id') in ('__NEXT_DATA__','__NUXT_DATA__','__NUXT__','__APOLLO_STATE__'):
   try:walk_json(json.loads(raw))
   except Exception:
    pat = r"""["'](?:image|images|imageUrl|image_url|thumbnailUrl|thumbnail_url|ogImage)["']\s*:\s*["']([^"']{5,2048})["']"""
    for m in re.finditer(pat,raw,re.I):add(m.group(1),'embedded-json')
 css_chunks=[tag.get('style','') for tag in soup.find_all(style=True)]
 css_chunks += [tag.get_text() or '' for tag in soup.find_all('style')]
 for css in css_chunks:
  pat = r"""url\(\s*(['"]?)(.*?)\1\s*\)"""
  for m in re.finditer(pat,css,re.I|re.S):add(m.group(2),'css:background')
 for tag in soup.find_all(True):
  for key,val in tag.attrs.items():
   if key.startswith('data-') and any(t in key for t in ('image','photo','thumb','poster')) and isinstance(val,str):
    add(val,'attribute:'+key)
 priority=('meta','json','embedded-json','css','picture','source','link','microdata','anchor','img','attribute')
 result=[];seen=set()
 for raw,method,alt in found:
  url=norm(urljoin(page_url,raw))
  if not url or url in seen:continue
  path=urlparse(url).path.lower()
  if any(x in path for x in ('/pixel.','/spacer.','/tracking/','/beacon/')):continue
  if re.search(r'(?:1x1|pixel|spacer|tracking)',path) and Path(path).suffix not in EXT:continue
  seen.add(url);result.append((url,method,alt))
 result.sort(key=lambda x:next((i for i,k in enumerate(priority) if x[1].startswith(k)),99))
 return result


def image_candidates_from_json(payload, page_url, method='json:feed'):
 found=[]
 def walk(obj):
  if isinstance(obj,dict):
   for key,value in obj.items():
    k=str(key).lower()
    if k in ('image','images','thumbnailurl','thumbnail_url','ogimage','imageurl','image_url','contenturl','src'):
     values=value if isinstance(value,list) else [value]
     for v in values:
      if isinstance(v,str) and v.startswith(('http://','https://','/')):found.append((v,method+':'+k,''))
      elif isinstance(v,dict):
       for kk in ('url','contentUrl','thumbnailUrl','src'):
        if isinstance(v.get(kk),str):found.append((v[kk],method+':'+k,''))
    walk(value)
  elif isinstance(obj,list):
   for value in obj:walk(value)
 walk(payload)
 out=[];seen=set()
 for raw,how,alt in found:
  u=norm(urljoin(page_url,raw))
  if u and u not in seen:
   seen.add(u);out.append((u,how,alt))
 return out

def save(u,page,title='',alt='',source='web',local=None,method='img:src'):
 fn=unquote(urlparse(u).path.rsplit('/',1)[-1])[:240]
 with conn() as c:c.execute('INSERT OR IGNORE INTO images(url,source_page,title,alt,filename,source,local_path,added_at,discovery_method) VALUES(?,?,?,?,?,?,?,?,?)',(u,page,title[:500],alt[:500],fn,source,local,int(time.time()),method))
def save_video(u,page,title='',source='web',local=None):
 fn=unquote(urlparse(u).path.rsplit('/',1)[-1])[:240]
 with conn() as c:c.execute('INSERT OR IGNORE INTO videos(url,source_page,title,filename,source,local_path,added_at) VALUES(?,?,?,?,?,?,?)',(u,page,title[:500],fn,source,local,int(time.time())))
async def allowed(client,u,cache):
 if not public_host(u):return False
 # This cache belongs to one crawl, including its auxiliary pages and images.
 if 'ignore_robots' not in cache:
  from modelmanager.robots import legacy_snapshot
  cache['ignore_robots']=legacy_snapshot(app,DB)
 if cache['ignore_robots']:return True
 p=urlparse(u); origin=f'{p.scheme}://{p.netloc}'
 if origin not in cache:
  # An unlimited crawl may encounter many CDN hosts. Keep the current mode
  # and discard an old site policy so the in-memory cache stays small.
  if len(cache)>=65:
   del cache[next(k for k in cache if k!='ignore_robots')]
  try:
   r=await crawl_response(origin+'/robots.txt',max_bytes=256*1024,timeout=10)
   if r.status_code==404:cache[origin]=None
   elif r.status_code<400:
    rp=RobotFileParser(); rp.set_url(origin+'/robots.txt'); rp.parse(r.text.splitlines()); cache[origin]=rp
   else:cache[origin]=False
  except CrawlRateLimited:raise
  except Exception:cache[origin]=False
 policy=cache[origin]
 return True if policy is None else (False if policy is False else policy.can_fetch(UA,u))
async def download_discovered_image(client,u,page,title,alt,robots):
 """Optionally mirror a permitted crawled image into the shared local index."""
 if Image is None or not await allowed(client,u,robots):return False
 try:
  response=await crawl_response(u,max_bytes=20*1024*1024,timeout=25)
  if response.status_code>=400 or not response.headers.get('content-type','').lower().startswith('image/'):return False
  content=response.content
  if not content:return False
  digest=hashlib.sha256(u.encode()).hexdigest()[:24]
  ext={'.jpeg':'.jpg','.jpg':'.jpg','.png':'.png','.webp':'.webp','.gif':'.gif','.avif':'.avif','.tif':'.tif','.tiff':'.tiff','.bmp':'.bmp'}.get(Path(urlparse(u).path).suffix.lower(),'.img')
  folder=DATA/'discovered';folder.mkdir(parents=True,exist_ok=True);target=folder/(digest+ext)
  if not target.exists():target.write_bytes(content)
  try:
   with Image.open(target) as im:
    w,h=im.size
    if w<40 or h<40 or w*h>40_000_000:target.unlink(missing_ok=True);return False
    im.verify()
  except Exception:
   target.unlink(missing_ok=True);return False
  filename=target.name
  with conn() as db:
   db.execute("INSERT INTO images(url,source_page,title,alt,filename,source,local_path,added_at,discovery_method) VALUES(?,?,?,?,?,'local',?,?,?) ON CONFLICT(url) DO UPDATE SET source='local',local_path=excluded.local_path,filename=excluded.filename WHERE images.source!='local' OR images.local_path IS NULL",(u,page,title[:500],alt[:500],filename,str(target),int(time.time()),'crawl:download'))
  return True
 except (CrawlRateLimited,OSError,sqlite3.Error):
  raise
 except Exception:
  return False


class CrawlStopped(RuntimeError):
 pass


def crawl_progress():
 with lock:
  return (f"{state['visited']} pages · {state['pending']} pending · {state['images']} images"
          f" · {state['videos']} videos · {state['errors']} errors")


def crawl_checkpoint(jid):
 """Publish progress and observe cancellation with one short write."""
 next_update=0
 def check(force=False):
  nonlocal next_update
  if jid is None or (not force and time.monotonic()<next_update):return
  next_update=time.monotonic()+0.75
  with conn() as c:
   changed=c.execute("UPDATE jobs SET progress=?,updated_at=? WHERE id=? AND status='running'",
                     (crawl_progress(),int(time.time()),jid))
   if not changed.rowcount:raise CrawlStopped('Stopped by user')
 return check


async def crawl_image_candidates(soup,page,title,client,robots,unlimited,frontier,check):
 # Stream one stylesheet or feed at a time, even on pages with many feeds.
 for candidate in image_candidates_from_page(soup,page,title):
  yield candidate
 aux_urls=[]
 for link in soup.find_all('link',href=True):
  rel=' '.join(link.get('rel') or []).lower(); typ=(link.get('type') or '').lower()
  if 'stylesheet' in rel:aux_urls.append(('css',link['href']))
  elif 'alternate' in rel and ('json' in typ or 'api' in typ):aux_urls.append(('json',link['href']))
 for tag in soup.find_all(attrs={'data-api-url':True}):
  aux_urls.append(('json',tag.get('data-api-url')))
 for tag in soup.find_all('a',href=True):
  path=urlparse(tag['href']).path.lower()
  if re.search(r'(api|gallery|feed|photos|images|media)',path) and (path.endswith('.json') or any(k in path for k in ('/api/','/gallery/','/feed/'))):
   aux_urls.append(('json',tag['href']))
 for tag in soup.find_all('script',src=True):
  if 'json' in (tag.get('type') or '').lower():aux_urls.append(('json',tag['src']))
 for kind_aux,raw_aux in (aux_urls if unlimited else aux_urls[:8]):
  check()
  aux=norm(urljoin(page,raw_aux or ''))
  if not aux or urlparse(aux).hostname!=urlparse(page).hostname:continue
  if unlimited and not frontier.mark(aux,group=kind_aux):continue
  if not await allowed(client,aux,robots):continue
  check()
  try:
   ar=await crawl_response(aux,max_bytes=1_500_000,timeout=12)
   if ar.status_code>=400 or len(ar.content)>1_500_000:continue
   ctype=ar.headers.get('content-type','').lower()
   if kind_aux=='css' and ('text/css' in ctype or aux.lower().split('?')[0].endswith('.css')):
    for m in re.finditer(r"""url\(\s*(['\"]?)(.*?)\1\s*\)""",ar.text,re.I|re.S):
     iu=norm(urljoin(aux,m.group(2)))
     if iu:yield iu,'css:stylesheet',''
   elif kind_aux=='json' and ('json' in ctype or aux.lower().split('?')[0].endswith('.json')):
    for candidate in image_candidates_from_json(ar.json(),aux):
     yield candidate
  except (ValueError,TypeError,RecursionError,httpx.HTTPError):
   continue


async def crawl(url,pages,depth,delay,perpage,download_images=False,*,unlimited=False,jid=None):
 start=norm(url)
 if not start:
  with lock:state.update(running=False,message='Invalid or non-public HTTP(S) URL')
  return
 label='Unlimited crawl' if unlimited else 'Crawling'
 with lock:state.update(running=True,visited=0,pending=1,images=0,videos=0,errors=0,message=label,job_id=jid)
 check=crawl_checkpoint(jid)
 robots={}
 visited=0
 with CrawlQueue(DATA) as frontier:
  frontier.add(start)
  async with httpx.AsyncClient(timeout=httpx.Timeout(15,connect=8),limits=httpx.Limits(max_connections=2),headers={'User-Agent':UA},follow_redirects=False,trust_env=False) as client:
   while frontier.pending and (unlimited or visited<pages):
    check(True)
    if visited:
     # A request to cancel can interrupt even a long configured delay.
     remaining=max(1,min(float(delay),30))
     while remaining>0:
      step=min(remaining,0.5)
      await asyncio.sleep(step)
      remaining-=step
      check()
    if unlimited:frontier.check_space()
    u,d=frontier.pop()
    visited+=1
    with lock:state.update(visited=visited,pending=frontier.pending)
    if not u or urlparse(u).hostname!=urlparse(start).hostname or not await allowed(client,u,robots):continue
    check()
    try:
     r=await crawl_response(u,max_bytes=3*1024*1024,timeout=15)
     check(True)
     if r.status_code>=400 or 'text/html' not in r.headers.get('content-type','') or len(r.content)>3*1024*1024:continue
     soup=BeautifulSoup(r.text,'html.parser'); title=soup.title.get_text(' ',strip=True) if soup.title else ''
     with conn() as c:c.execute('INSERT OR REPLACE INTO pages VALUES(?,?,?,?)',(u,title[:500],int(time.time()),r.status_code))
     n=probed=0
     seen_on_page=set()
     async for iu,method,alt in crawl_image_candidates(soup,str(r.url),title,client,robots,unlimited,frontier,check):
      check()
      if not unlimited:
       if iu in seen_on_page:continue
       seen_on_page.add(iu)
      if method=='anchor:probe':
       if (not unlimited and probed>=8) or Path(urlparse(iu).path.lower()).suffix:continue
       if unlimited and not frontier.mark(iu,group='probe'):continue
       if not await allowed(client,iu,robots):continue
       probed+=1
       check()
       try:
        hr=await crawl_response(iu,max_bytes=256*1024,timeout=8,method='HEAD')
       except (ValueError,httpx.HTTPError):continue
       if hr.status_code>=400 or not hr.headers.get('content-type','').lower().startswith('image/'):continue
       method='anchor:http-image'
      if unlimited and not frontier.mark(iu,group='image'):continue
      save(iu,u,title,alt,method=method);n+=1
      with lock:state['images']+=1
      if download_images:
       check()
       frontier.check_space()
       await download_discovered_image(client,iu,u,title,alt,robots)
      if not unlimited and n>=perpage:break
     # Discover direct, browser-playable video files without downloading them.
     video_count=0
     candidates=[]
     typed_video_sources=set()
     for tag in soup.find_all('video'):
      check()
      if tag.get('poster') and (unlimited or n<perpage):
       poster=norm(urljoin(str(r.url),tag.get('poster')))
       if poster and (not unlimited or frontier.mark(poster,group='image')):
        save(poster,u,title,'video poster',method='video:poster');n+=1
        with lock:state['images']+=1
      if tag.get('src'):candidates.append(tag.get('src'))
      for source_tag in _owned_descendants(tag):
       if source_tag.name!='source':continue
       if source_tag.get('src'):
        candidates.append(source_tag.get('src'))
        if source_tag.get('type','').lower().startswith('video/'):typed_video_sources.add(source_tag.get('src'))
     for tag in soup.find_all('source'):
      if tag.get('src') and tag.get('type','').lower().startswith('video/'):
       candidates.append(tag.get('src'));typed_video_sources.add(tag.get('src'))
     for meta in soup.find_all('meta'):
      key=(meta.get('property') or meta.get('name') or '').lower()
      if key in ('og:video','og:video:url','og:video:secure_url','twitter:player:stream') and meta.get('content'):candidates.append(meta['content'])
     for a in soup.find_all('a',href=True):
      if Path(urlparse(a['href']).path.lower()).suffix in VIDEO_EXT:candidates.append(a['href'])
     for raw_video in candidates:
      check()
      vu=norm(urljoin(str(r.url),raw_video))
      if vu and (Path(urlparse(vu).path.lower()).suffix in VIDEO_EXT or raw_video in typed_video_sources):
       if unlimited and not frontier.mark(vu,group='video'):continue
       save_video(vu,u,title);video_count+=1
       with lock:state['videos']+=1
       if not unlimited and video_count>=20:break
     if unlimited or d<depth:
      for a in soup.find_all('a',href=True):
       check()
       if not unlimited and frontier.seen>=pages:break
       nxt=norm(urljoin(str(r.url),a['href']))
       if nxt and urlparse(nxt).hostname==urlparse(start).hostname:frontier.add(nxt,d+1)
      with lock:state['pending']=frontier.pending
    except (CrawlStopped,CrawlRateLimited,sqlite3.Error,OSError,MemoryError):
     raise
    except Exception:
     with lock:state['errors']+=1
 check(True)
 with lock:state.update(running=False,message='Finished')

def worker(args):
 try:asyncio.run(crawl(*args))
 except Exception as e:
  with lock:state.update(running=False,message='Crawler stopped: '+type(e).__name__)

def normalize_tiktok_profile(value):
 value=(value or '').strip()
 if not value:return None
 if value.startswith('@') or not value.lower().startswith(('http://','https://')):
  handle=value.lstrip('@')
  if re.fullmatch(r'[A-Za-z0-9._]{1,30}',handle):return (f'https://www.tiktok.com/@{handle}',handle)
  return None
 try:
  p=urlparse(value)
  if (p.hostname or '').lower() not in ('tiktok.com','www.tiktok.com') or p.username or p.password or p.port:return None
  m=re.fullmatch(r'/@([A-Za-z0-9._]{1,30})/?',p.path)
  if not m:return None
  handle=m.group(1)
  return (f'https://www.tiktok.com/@{handle}',handle)
 except Exception:return None

def tt_log(line):
 line=str(line).strip()
 if not line:return
 with tiktok_lock:
  tiktok_state['log'].append(line[:500]); tiktok_state['log']=tiktok_state['log'][-30:]
  if '[download] Destination:' in line or ('100%' in line and ('download' in line.lower() or 'jpg' in line.lower() or 'mp4' in line.lower())):tiktok_state['downloaded']+=1
  tiktok_state['message']=line[:180]

def tiktok_worker(targets,max_posts,outdir):
 global tiktok_proc
 if os.environ.get('MM_ENABLE_LEGACY_SOCIAL')!='1' or os.environ.get('MM_ENABLE_PROVIDER_APIS')!='1':
  with tiktok_lock:tiktok_state.update(running=False,message='Legacy social downloads are disabled. Choose Integrations → TikTok → Import URLs.')
  return
 gallery=shutil.which('gallery-dl')
 if not gallery:
  with tiktok_lock:tiktok_state.update(running=False,message='gallery-dl is not installed. Run: pip install -r requirements-legacy-social.txt')
  return
 with tiktok_lock:tiktok_state.update(running=True,targets_total=len(targets),targets_done=0,current='',downloaded=0,message='Starting TikTok batch',log=[])
 try:
  for profile,handle in targets:
   if tiktok_stop.is_set():break
   dest=outdir/re.sub(r'[^A-Za-z0-9._-]','_',handle); dest.mkdir(parents=True,exist_ok=True)
   with tiktok_lock:tiktok_state['current']='@'+handle; tiktok_state['message']='Downloading @'+handle
   # gallery-dl's TikTok extractor supports profile posts, videos and photo galleries.
   cmd=[gallery,'--no-mtime','-D',str(dest),'-o','extractor.tiktok.photos=true','-o','extractor.tiktok.videos=true','-o',f'extractor.tiktok.tiktok-range=1-{max_posts}','-o','extractor.tiktok.sleep-request=2',profile]
   tt_log('Starting @'+handle)
   try:
    tiktok_proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
    for line in tiktok_proc.stdout:
     if tiktok_stop.is_set():
      tiktok_proc.terminate(); break
     tt_log(line)
    code=tiktok_proc.wait(timeout=20)
    if code!=0:tt_log(f'@{handle}: gallery-dl exited with code {code}')
   except Exception as e:tt_log(f'@{handle}: {type(e).__name__}: {e}')
   finally:tiktok_proc=None
   with tiktok_lock:tiktok_state['targets_done']+=1
  with tiktok_lock:tiktok_state.update(running=False,current='',message='Stopped' if tiktok_stop.is_set() else 'Batch finished')
 finally:tiktok_proc=None

@app.get('/')
def home():return (BASE/'app'/'static'/'index.html').read_text()
@app.get('/search')
def search_page():return (BASE/'app'/'static'/'search.html').read_text()

@app.get('/api/status')
def status():
 with lock:return jsonify(dict(state))
@app.post('/api/crawl')
@app.post('/api/jobs/crawl')
def start_crawl():
 f=request.form;url=f.get('url','')
 if not norm(url):return jsonify(error='Enter a valid public HTTP(S) URL'),400
 flag=f.get('unlimited','0')
 if flag not in ('0','off','false','1','on','true') or len(f.getlist('unlimited'))>1:
  return jsonify(error='Choose whether to use Unlimited crawl.'),400
 unlimited=flag in ('1','on','true')
 payload={'url':url,'unlimited':unlimited,
          'max_pages':None if unlimited else max(1,min(f.get('max_pages',200,type=int),1000)),
          'max_depth':None if unlimited else max(0,min(f.get('max_depth',2,type=int),5)),
          'delay':max(1,min(f.get('delay',2,type=float),30)),
          'max_images':None if unlimited else max(1,min(f.get('max_images',40,type=int),100)),
          'download_images':f.get('download_images') in ('1','on','true')}
 jid=enqueue_job('crawl',payload)
 return jsonify(queued=True,job_id=jid,unlimited=unlimited)
def index_local_folder(folder):
 base=Path(folder).expanduser().resolve()
 roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve()]
 if not any(base==x or x in base.parents for x in roots):raise ValueError('Choose a folder inside shared storage or Termux home')
 if not base.is_dir():raise ValueError('Folder does not exist or is not a directory')
 added=0;videos_added=0;scanned=0
 for p in base.rglob('*'):
  try:
   if not p.is_file():continue
   scanned+=1
   if p.suffix.lower() in EXT:
    u='local://'+str(p)
    with conn() as c:exists=c.execute('SELECT 1 FROM images WHERE url=?',(u,)).fetchone()
    if not exists:save(u,'Phone storage',p.stem,'','local',str(p)); added+=1
   elif p.suffix.lower() in VIDEO_EXT:
    u='local://'+str(p)
    with conn() as c:exists=c.execute('SELECT 1 FROM videos WHERE url=?',(u,)).fetchone()
    if not exists:save_video(u,'Phone storage',p.stem,'local',str(p));videos_added+=1
  except (PermissionError,OSError):pass
 return {'indexed_new':added,'videos_indexed_new':videos_added,'scanned':scanned}

@app.post('/api/index-local')
def index_local():
 folder=request.form.get('folder','/storage/emulated/0/Pictures')
 try:
  base=Path(folder).expanduser().resolve(); roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve()]
  if not any(base==x or x in base.parents for x in roots):return jsonify(error='Choose a folder inside shared storage or Termux home'),400
  if not base.is_dir():return jsonify(error='Folder does not exist or is not a directory'),400
 except Exception:return jsonify(error='Invalid folder'),400
 jid=enqueue_job('index',{'folder':str(base)})
 return jsonify(queued=True,job_id=jid)
def allowed_local_path(value):
 try:
  p=Path(value).expanduser().resolve()
  roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve(),DATA.resolve()]
  if any(p==root or root in p.parents for root in roots):return p
 except (OSError,RuntimeError,TypeError):pass
 return None

@app.get('/api/local-browser')
def local_browser():
 roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve()]
 requested=request.args.get('path','').strip()
 if requested:
  folder=allowed_local_path(requested)
 else:
  folder=next((root for root in roots if root.is_dir()),Path.home().resolve())
 if not folder or not folder.is_dir():return jsonify(error='Folder is unavailable or outside allowed local storage'),400
 dirs=[];files=[]
 try:
  for entry in sorted(folder.iterdir(),key=lambda x:(not x.is_dir(),x.name.lower())):
   try:
    resolved=entry.resolve()
    if not any(resolved==root or root in resolved.parents for root in roots):continue
    if entry.is_dir() and len(dirs)<100:
     dirs.append({'name':entry.name,'path':str(resolved)})
    elif entry.is_file() and entry.suffix.lower() in (EXT-{'.svg'}) and len(files)<100:
     files.append({'name':entry.name,'path':str(resolved),'preview':'/api/local-file?path='+__import__('urllib.parse',fromlist=['quote']).quote(str(resolved),safe='')})
   except (OSError,PermissionError,RuntimeError):continue
 except (OSError,PermissionError):return jsonify(error='This folder cannot be read. Check Android storage permission.'),403
 parent=str(folder.parent) if any(folder==root or root in folder.parents for root in roots) and folder not in roots else None
 return jsonify(path=str(folder),parent=parent,roots=[{'name':'Shared storage','path':str(roots[0])} for _ in [0] if roots[0].is_dir()]+[{'name':'Termux home','path':str(roots[1])}],directories=dirs,images=files)

@app.get('/api/local-file')
def local_file_preview():
 p=allowed_local_path(request.args.get('path',''))
 if not p or not p.is_file() or p.suffix.lower() not in (EXT-{'.svg'}):abort(404)
 return send_file(p,conditional=True)

@app.get('/api/indexed-images')
def indexed_images():
 q=request.args.get('q','').strip();limit=max(1,min(request.args.get('limit',40,type=int),100));off=max(0,request.args.get('offset',0,type=int))
 with conn() as c:
  if q:
   like='%'+q.lower()+'%'
   rows=c.execute("SELECT * FROM images WHERE lower(title||' '||alt||' '||filename||' '||source_page) LIKE ? ORDER BY added_at DESC LIMIT ? OFFSET ?",(like,limit,off)).fetchall()
   total=c.execute("SELECT COUNT(*) FROM images WHERE lower(title||' '||alt||' '||filename||' '||source_page) LIKE ?",(like,)).fetchone()[0]
  else:
   rows=c.execute('SELECT * FROM images ORDER BY added_at DESC LIMIT ? OFFSET ?',(limit,off)).fetchall()
   total=c.execute('SELECT COUNT(*) FROM images').fetchone()[0]
 items=[]
 for row in rows:
  x=dict(row);x['preview']=f"/api/local/{x['id']}" if x['source'] in ('local','enhanced') else x['url']
  items.append({'id':x['id'],'title':x['title'] or x['filename'] or 'Untitled image','source':x['source'],'source_page':x['source_page'] or '', 'preview':x['preview'],'url':x['url']})
 return jsonify(results=items,total=total,offset=off,limit=limit)

@app.get('/api/local/<int:i>')
def local_image(i):
 with conn() as c:r=c.execute("SELECT local_path FROM images WHERE id=? AND source IN ('local','enhanced')",(i,)).fetchone()
 if not r or not r['local_path']:abort(404)
 p=Path(r['local_path']).resolve(); roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve(),DATA.resolve()]
 if not any(p==x or x in p.parents for x in roots) or not p.is_file():abort(404)
 return send_file(p)
@app.get('/api/local-video/<int:i>')
def local_video(i):
 with conn() as c:r=c.execute("SELECT local_path FROM videos WHERE id=? AND source IN ('local','enhanced')",(i,)).fetchone()
 if not r or not r['local_path']:abort(404)
 p=Path(r['local_path']).resolve();roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve()]
 if not any(p==x or x in p.parents for x in roots) or not p.is_file():abort(404)
 return send_file(p,conditional=True)

@app.get('/api/videos')
def video_search():
 q=request.args.get('q','').strip().lower();src=request.args.get('source','all');limit=max(1,min(request.args.get('limit',40,type=int),100));off=max(0,request.args.get('offset',0,type=int))
 with conn() as c:
  where="(?='all' OR source=?) AND (?='' OR lower(title || ' ' || filename || ' ' || source_page) LIKE ?)"
  args=(src,src,q,'%'+q+'%')
  rows=c.execute(f"SELECT * FROM videos WHERE {where} ORDER BY added_at DESC LIMIT ? OFFSET ?",args+(limit,off)).fetchall()
  total=c.execute(f"SELECT COUNT(*) FROM videos WHERE {where}",args).fetchone()[0]
 out=[]
 for row in rows:
  x=dict(row);x['play_url']=f"/api/local-video/{x['id']}" if x['source'] in ('local','enhanced') else x['url'];out.append(x)
 return jsonify(results=out,total=total)

@app.get('/api/search')
def search():
 q=request.args.get('q','').strip(); src=request.args.get('source','all'); limit=max(1,min(request.args.get('limit',60,type=int),100)); off=max(0,request.args.get('offset',0,type=int))
 with conn() as c:
  where="(?='all' OR source=?)"; args=(src,src)
  if q:
   match=fts_query(q); rows=[]
   if match:
    try: rows=c.execute(f"SELECT i.*,bm25(image_fts) score FROM image_fts JOIN images i ON i.id=image_fts.rowid WHERE image_fts MATCH ? AND {where} ORDER BY score,i.added_at DESC LIMIT ? OFFSET ?",(match,*args,limit,off)).fetchall()
    except sqlite3.OperationalError: rows=[]
   if not rows: rows=c.execute(f"SELECT *,0 score FROM images WHERE {where} AND lower(title||' '||alt||' '||filename||' '||source_page) LIKE ? ORDER BY added_at DESC LIMIT ? OFFSET ?",(*args,'%'+q.lower()+'%',limit,off)).fetchall()
  else: rows=c.execute(f"SELECT *,0 score FROM images WHERE {where} ORDER BY added_at DESC LIMIT ? OFFSET ?",(*args,limit,off)).fetchall()
  total=c.execute(f"SELECT COUNT(*) FROM images WHERE {where}",args).fetchone()[0]
 out=[]
 for r in rows:
  x=dict(r); x['preview']=f"/api/local/{x['id']}" if x['source'] in ('local','enhanced') else x['url']; x['media_type']='image'; out.append(x)
 return jsonify(results=out,total_in_source=total)


def image_feature(data):
 if Image is None: raise RuntimeError('Pillow is not installed')
 with Image.open(io.BytesIO(data)) as im:
  im=ImageOps.exif_transpose(im)
  width,height=im.size
  if width<1 or height<1 or width*height>40000000:raise ValueError('Image dimensions are unsupported')
  gray=im.convert('L').resize((9,8))
  px=list(gray.getdata()); bits=0
  for y in range(8):
   for x in range(8):
    if px[y*9+x]>px[y*9+x+1]:bits|=1<<(y*8+x)
  return width,height,f'{bits:016x}'

def image_bytes_for_row(row, client):
 if row['source'] in ('local','enhanced'):
  path=row['local_path']
  if not path:return None
  try:
   p=allowed_local_path(path)
   if not p or not p.is_file() or p.stat().st_size>4*1024*1024:return None
   return p.read_bytes()
  except (OSError,PermissionError):return None
 u=norm(row['url'])
 if not u or not public_host(u):return None
 try:
  r=bounded_public_response(u,max_bytes=4*1024*1024,timeout=8)
  if r.status_code>=400 or len(r.content)>4*1024*1024:return None
  if not norm(str(r.url)):return None
  ctype=r.headers.get('content-type','').lower()
  if ctype and not ctype.startswith('image/'):return None
  return r.content
 except Exception:return None

def reverse_matches(raw, query_width, query_height):
 qhash=image_feature(raw)[2]; qbits=int(qhash,16); matches=[]; checked=0; cached=0
 with conn() as c:
  rows=c.execute("SELECT i.*,f.width AS fw,f.height AS fh,f.dhash AS fdhash FROM images i LEFT JOIN image_features f ON f.image_id=i.id ORDER BY i.added_at DESC LIMIT 180").fetchall()
 try:
  with httpx.Client(timeout=httpx.Timeout(5,connect=3),follow_redirects=False,headers={'User-Agent':UA},limits=httpx.Limits(max_connections=3)) as client:
   for row in rows:
    if checked>=120:break
    checked+=1
    if row['fdhash']:
     w,h,dh=int(row['fw']),int(row['fh']),row['fdhash'];cached+=1
    else:
     data=image_bytes_for_row(row,client)
     if not data:continue
     try:w,h,dh=image_feature(data)
     except Exception:continue
     with conn() as c:c.execute("INSERT OR REPLACE INTO image_features(image_id,width,height,dhash,checked_at) VALUES(?,?,?,?,?)",(row['id'],w,h,dh,int(time.time())))
    distance=(qbits^int(dh,16)).bit_count()
    if distance<=26:
     item=dict(row); item.update(width=w,height=h,distance=distance,similarity=round((64-distance)*100/64,1),
       preview=f"/api/local/{item['id']}" if item['source'] in ('local','enhanced') else item['url'],quality_score=w*h,source_page=item.get('source_page') or '')
     matches.append(item)
 except Exception as e:
  raise RuntimeError(type(e).__name__) from e
 matches.sort(key=lambda x:(x['distance'],-x['quality_score']))
 return {'query_width':query_width,'query_height':query_height,'checked':checked,'cached':cached,
  'results':matches[:40],'total':len(matches),'partial':(checked<len(rows) or len(rows)>=180)}

@app.post('/api/reverse-search')
def reverse_image_search():
 if Image is None:
  return jsonify(error='Visual search needs Pillow. In Termux run: pkg install python-pillow -y, then restart ImageSpider.'),503
 raw=None
 upload=request.files.get('image')
 try:
  if upload and upload.filename:
   raw=upload.stream.read(8*1024*1024+1)
   if len(raw)>8*1024*1024:return jsonify(error='The query image must be 8 MB or smaller'),413
  elif request.form.get('local_path') or request.is_json and request.json.get('local_path'):
   selected=request.form.get('local_path') if not request.is_json else request.json.get('local_path')
   p=allowed_local_path(selected)
   if not p or not p.is_file() or p.suffix.lower() not in (EXT-{'.svg'}):return jsonify(error='Selected local image is unavailable or outside allowed storage'),404
   if p.stat().st_size>8*1024*1024:return jsonify(error='The query image must be 8 MB or smaller'),413
   raw=p.read_bytes()
  elif request.form.get('image_id') or request.is_json and request.json.get('image_id'):
   image_id=int((request.form.get('image_id') if not request.is_json else request.json.get('image_id')))
   with conn() as c:row=c.execute('SELECT * FROM images WHERE id=?',(image_id,)).fetchone()
   if not row:return jsonify(error='Selected indexed image was not found'),404
   if row['source'] in ('local','enhanced'):
    data=image_bytes_for_row(row,None)
   else:
    safe=norm(row['url'])
    if not safe or not public_host(safe):return jsonify(error='Selected image URL is not allowed'),400
    with httpx.Client(timeout=httpx.Timeout(8,connect=4),follow_redirects=False,headers={'User-Agent':UA}) as client:
     response=bounded_public_response(safe,max_bytes=8*1024*1024,timeout=10)
     if response.status_code>=400 or len(response.content)>8*1024*1024 or not response.headers.get('content-type','').lower().startswith('image/'):
      return jsonify(error='Could not retrieve the selected remote image'),400
     raw=response.content
    data=raw
   raw=data
  elif request.form.get('url') or request.is_json and request.json.get('url'):
   target=request.form.get('url') if not request.is_json else request.json.get('url')
   safe=norm(target)
   if not safe or not public_host(safe):return jsonify(error='Enter a valid public image URL'),400
   with httpx.Client(timeout=httpx.Timeout(8,connect=4),follow_redirects=False,headers={'User-Agent':UA}) as client:
    response=bounded_public_response(safe,max_bytes=8*1024*1024,timeout=10)
    if response.status_code>=400 or len(response.content)>8*1024*1024 or not response.headers.get('content-type','').lower().startswith('image/'):
     return jsonify(error='Could not retrieve that remote image'),400
    raw=response.content
  else:return jsonify(error='Choose an image, local_path, image_id, or public image URL'),400
  if not raw:return jsonify(error='Selected image is unavailable'),404
  qw,qh,_=image_feature(raw)
 except (ValueError,TypeError):return jsonify(error='Invalid image selection'),400
 except Exception:
  return jsonify(error='Could not read that image. Try a JPG, PNG, or WebP file.'),400
 try:return jsonify(reverse_matches(raw,qw,qh))
 except Exception as e:return jsonify(error='Visual search failed: '+str(e)),500

@app.get('/api/media')
def media_search():
 q=request.args.get('q','').strip(); src=request.args.get('source','all')
 kind=request.args.get('kind','all'); discovered=request.args.get('discovered','all')
 sort=request.args.get('sort','newest')
 limit=max(1,min(request.args.get('limit',60,type=int),100)); off=max(0,request.args.get('offset',0,type=int))
 fetch_limit=off+limit
 order_image={
  'oldest':'COALESCE(i.added_at,0) ASC,i.id ASC',
  'title':"lower(COALESCE(NULLIF(i.title,''),i.filename,'')) ASC,i.id DESC",
 }.get(sort,'COALESCE(i.added_at,0) DESC,i.id DESC')
 order_video={
  'oldest':'COALESCE(v.added_at,0) ASC,v.id ASC',
  'title':"lower(COALESCE(NULLIF(v.title,''),v.filename,'')) ASC,v.id DESC",
 }.get(sort,'COALESCE(v.added_at,0) DESC,v.id DESC')
 items=[];image_total=0;video_total=0
 with conn() as c:
  if kind in ('all','images'):
   clause="(?='all' OR source=?) AND (?='all' OR discovery_method LIKE ?)"
   args=(src,src,discovered,discovered+'%')
   if q:
    match=fts_query(q);rows=None
    if match:
     try:
      rows=c.execute(f"SELECT i.* FROM image_fts JOIN images i ON i.id=image_fts.rowid WHERE image_fts MATCH ? AND {clause} ORDER BY {order_image} LIMIT ?",(match,*args,fetch_limit)).fetchall()
      image_total=c.execute(f"SELECT COUNT(*) FROM image_fts JOIN images i ON i.id=image_fts.rowid WHERE image_fts MATCH ? AND {clause}",(match,*args)).fetchone()[0]
     except sqlite3.OperationalError:rows=None
    if rows is None or (not rows and image_total==0):
     like='%'+q.lower()+'%'
     where=f"{clause} AND lower(title||' '||alt||' '||filename||' '||source_page||' '||discovery_method) LIKE ?"
     rows=c.execute(f"SELECT i.* FROM images i WHERE {where} ORDER BY {order_image} LIMIT ?",(*args,like,fetch_limit)).fetchall()
     image_total=c.execute(f"SELECT COUNT(*) FROM images i WHERE {where}",(*args,like)).fetchone()[0]
   else:
    rows=c.execute(f"SELECT i.* FROM images i WHERE {clause} ORDER BY {order_image} LIMIT ?",(*args,fetch_limit)).fetchall()
    image_total=c.execute(f"SELECT COUNT(*) FROM images i WHERE {clause}",args).fetchone()[0]
   for r in rows:
    x=dict(r);x.update(media_type='image',preview=f"/api/local/{x['id']}" if x['source'] in ('local','enhanced') else x['url'],play_page=None);items.append(x)
  if kind in ('all','videos'):
   clause="(?='all' OR source=?)";args=(src,src)
   if q:
    match=fts_query(q);rows=None
    if match:
     try:
      rows=c.execute(f"SELECT v.* FROM video_fts JOIN videos v ON v.id=video_fts.rowid WHERE video_fts MATCH ? AND {clause} ORDER BY {order_video} LIMIT ?",(match,*args,fetch_limit)).fetchall()
      video_total=c.execute(f"SELECT COUNT(*) FROM video_fts JOIN videos v ON v.id=video_fts.rowid WHERE video_fts MATCH ? AND {clause}",(match,*args)).fetchone()[0]
     except sqlite3.OperationalError:rows=None
    if rows is None or (not rows and video_total==0):
     like='%'+q.lower()+'%';where=f"{clause} AND lower(title||' '||filename||' '||source_page) LIKE ?"
     rows=c.execute(f"SELECT v.* FROM videos v WHERE {where} ORDER BY {order_video} LIMIT ?",(*args,like,fetch_limit)).fetchall()
     video_total=c.execute(f"SELECT COUNT(*) FROM videos v WHERE {where}",(*args,like)).fetchone()[0]
   else:
    rows=c.execute(f"SELECT v.* FROM videos v WHERE {clause} ORDER BY {order_video} LIMIT ?",(*args,fetch_limit)).fetchall()
    video_total=c.execute(f"SELECT COUNT(*) FROM videos v WHERE {clause}",args).fetchone()[0]
   for r in rows:
    x=dict(r);x.update(media_type='video',preview=None,play_url=f"/api/local-video/{x['id']}" if x['source'] in ('local','enhanced') else x['url'],play_page=f"/player/video/{x['id']}");items.append(x)
 if sort=='oldest':items.sort(key=lambda x:(x.get('added_at') or 0,x['id']))
 elif sort=='title':items.sort(key=lambda x:((x.get('title') or x.get('filename') or '').lower(),-x['id']))
 else:items.sort(key=lambda x:(x.get('added_at') or 0,x['id']),reverse=True)
 return jsonify(results=items[off:off+limit],total=image_total+video_total,images=image_total,videos=video_total)

@app.get('/player/video/<int:video_id>')
def video_player_page(video_id):
 from markupsafe import escape
 with conn() as c: r=c.execute('SELECT * FROM videos WHERE id=?',(video_id,)).fetchone()
 if not r: abort(404)
 v=dict(r); play=f"/api/local-video/{video_id}" if v['source']=='local' else v['url']; title=escape(v['title'] or v['filename'] or 'Untitled video'); safe_play=escape(play); source=escape(v['source_page'] or 'Phone storage')
 return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#10131a"><title>{title} · ImageSpider Player</title><style>body{{margin:0;background:#10131a;color:#edf2fa;font:15px system-ui;padding:18px}}main{{max-width:1000px;margin:auto}}a{{color:#8ab4ff}}video{{width:100%;max-height:78vh;background:#05070b;border-radius:12px}}h1{{font-size:20px;overflow-wrap:anywhere}}p{{color:#9aa6b8;font-size:13px}}</style></head><body><main><p><a href="/">← Back to ImageSpider</a></p><h1>{title}</h1><video controls autoplay playsinline preload="metadata" src="{safe_play}"></video><p>{source}</p><p><a href="{safe_play}" target="_blank" rel="noopener">Open media URL</a></p></main></body></html>"""

@app.post('/api/tiktok/queue')
def tiktok_queue():
 if os.environ.get('MM_ENABLE_LEGACY_SOCIAL')!='1' or os.environ.get('MM_ENABLE_PROVIDER_APIS')!='1':
  return jsonify(error='Legacy social downloads require explicit MM_ENABLE_LEGACY_SOCIAL=1 on a local-only installation. Choose Integrations → TikTok → Import URLs.'),403
 raw_profiles=request.form.get('targets','').splitlines(); raw_tags=request.form.get('hashtags','').splitlines()
 if len(raw_profiles)>20 or len(raw_tags)>20:return jsonify(error='Maximum 20 profiles and 20 hashtags per submission'),400
 targets=[]; seen=set()
 for line in raw_profiles:
  if not line.strip() or line.strip().startswith('#'):continue
  item=normalize_tiktok_profile(line)
  if not item:return jsonify(error=f'Invalid profile: {line[:100]}. Enter @username or a TikTok profile URL.'),400
  if item[1].lower() not in seen:targets.append(('tiktok_profile',{'url':item[0],'label':'@'+item[1]}));seen.add(item[1].lower())
 tags=[]
 for line in raw_tags:
  tag=line.strip().lstrip('#')
  if not tag:continue
  if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',tag):return jsonify(error=f'Invalid hashtag: {line[:100]}'),400
  if tag.lower() not in seen:tags.append(('tiktok_hashtag',{'tag':tag,'label':'#'+tag}));seen.add(tag.lower())
 if not targets and not tags:return jsonify(error='Enter at least one profile or hashtag'),400
 if not shutil.which('gallery-dl'):return jsonify(error='gallery-dl is missing. Run pip install -r requirements-legacy-social.txt'),400
 limit=max(1,min(request.form.get('max_posts',50,type=int),500))
 try:out=Path(request.form.get('folder','/storage/emulated/0/Download/ImageSpider/TikTok')).expanduser().resolve()
 except Exception:return jsonify(error='Invalid output folder'),400
 roots=[Path('/storage/emulated/0').resolve(),Path.home().resolve()]
 if not any(out==r or r in out.parents for r in roots):return jsonify(error='Output must be inside shared storage or Termux home'),400
 out.mkdir(parents=True,exist_ok=True)
 ids=[]
 for kind,payload in targets+tags:
  payload.update(max_posts=limit,folder=str(out))
  ids.append(enqueue_job(kind,payload))
 return jsonify(queued=True,jobs=len(ids),job_ids=ids,profiles=len(targets),hashtags=len(tags))

@app.get('/api/tiktok/status')
def tiktok_status():
 with tiktok_lock:return jsonify(dict(tiktok_state))

@app.post('/api/tiktok/stop')
def tiktok_stop_route():
 global tiktok_proc
 tiktok_stop.set(); proc=tiktok_proc
 if proc and proc.poll() is None:
  try:proc.terminate()
  except Exception:pass
 return jsonify(stopping=True)

def enqueue_job(kind,payload):
 now=int(time.time())
 message='Unlimited crawl queued' if kind=='crawl' and payload.get('unlimited') is True else 'Waiting in queue'
 with conn() as c:
  cur=c.execute('INSERT INTO jobs(kind,payload,status,progress,message,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',(kind,json.dumps(payload), 'queued','', message,now,now))
  jid=cur.lastrowid
 job_wakeup.set()
 return jid

def update_job(jid,**fields):
 fields['updated_at']=int(time.time())
 cols=','.join(f"{k}=?" for k in fields)
 with conn() as c:c.execute(f'UPDATE jobs SET {cols} WHERE id=?',(*fields.values(),jid))

def extract_tiktok_video_urls(html,limit=50):
 # TikTok embeds links in HTML as literal URLs or JSON-escaped slash sequences.
 normalized=html.replace(chr(92)+'u002F','/').replace('\\/','/')
 found=re.findall(r'https?://www\.tiktok\.com/@[A-Za-z0-9._]+/video/[0-9]+',normalized)
 soup=BeautifulSoup(normalized,'html.parser')
 for a in soup.find_all('a',href=True):
  h=a['href']
  if re.fullmatch(r'/@[A-Za-z0-9._]+/video/[0-9]+/?',h):found.append('https://www.tiktok.com'+h.rstrip('/'))
 return list(dict.fromkeys(found))[:max(1,min(int(limit),500))]

def resolve_tiktok_hashtag(tag,limit):
 url='https://www.tiktok.com/tag/'+tag
 if not public_host(url):raise RuntimeError('TikTok hostname did not resolve to a public address')
 headers={'User-Agent':'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36'}
 with httpx.Client(timeout=20,follow_redirects=False,headers=headers) as client:
  response=bounded_public_response(url,max_bytes=3*1024*1024,timeout=20); response.raise_for_status()
 return extract_tiktok_video_urls(response.text,limit)

def execute_tiktok_job(jid,kind,payload):
 if os.environ.get('MM_ENABLE_LEGACY_SOCIAL')!='1' or os.environ.get('MM_ENABLE_PROVIDER_APIS')!='1':
  raise RuntimeError('Legacy social downloads are disabled; choose Integrations → TikTok → Import URLs')
 tiktok_stop.clear()
 gallery=shutil.which('gallery-dl')
 if not gallery:raise RuntimeError('gallery-dl is not installed')
 folder=Path(payload['folder']); limit=int(payload['max_posts']); label=payload['label']
 dest=folder/re.sub(r'[^A-Za-z0-9._-]','_',label.lstrip('@#'));dest.mkdir(parents=True,exist_ok=True)
 if kind=='tiktok_profile':urls=[payload['url']]
 else:
  update_job(jid,progress='Resolving hashtag page',message='Reading public hashtag results')
  urls=resolve_tiktok_hashtag(payload['tag'],limit)
  if tiktok_stop.is_set():raise RuntimeError('Stopped by user')
  if not urls:raise RuntimeError('No public video links found on the hashtag page; TikTok may block or change this page')
 update_job(jid,progress=f'0/{len(urls)} URLs',message=f'Downloading {label}')
 cmd=[gallery,'--no-mtime','-D',str(dest),'-o','extractor.tiktok.photos=true','-o','extractor.tiktok.videos=true','-o','extractor.tiktok.sleep-request=2']
 if kind=='tiktok_profile':cmd += ['-o',f'extractor.tiktok.tiktok-range=1-{limit}']
 cmd += urls
 proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
 global tiktok_proc
 tiktok_proc=proc
 tail=[]
 for line in proc.stdout:
  if tiktok_stop.is_set():
   proc.terminate();break
  tail.append(line.strip()[:300]);tail=tail[-8:]
  update_job(jid,progress='\n'.join(tail),message=line.strip()[:180] or f'Downloading {label}')
 code=proc.wait();tiktok_proc=None
 if tiktok_stop.is_set():raise RuntimeError('Stopped by user')
 if code!=0:raise RuntimeError(f'gallery-dl exited with code {code}; '+(' | '.join(tail[-3:])))


def run_crawl_job(jid,payload):
 unlimited=payload.get('unlimited') is True
 message='Unlimited crawl' if unlimited else 'Crawling'
 # Queue selection and claiming are separate. A cancelled job cannot be revived
 # by a worker that fetched it before the cancellation was committed.
 with conn() as c:
  if not c.execute("""UPDATE jobs SET status='running',progress='',message=?,updated_at=?
                      WHERE kind='crawl' AND id=? AND status='queued'""",
                   (message,int(time.time()),jid)).rowcount:return
 try:
  args=(payload['url'],payload['max_pages'],payload['max_depth'],payload['delay'],payload['max_images'],payload.get('download_images',False))
  asyncio.run(crawl(*args,unlimited=unlimited,jid=jid))
  if state.get('message','').startswith('Invalid'):raise RuntimeError(state['message'])
  status,message='completed','Unlimited crawl completed' if unlimited else 'Completed'
 except CrawlStopped:
  status,message='cancelled','Cancelled'
 except Exception as exc:
  status,message='failed',f'{type(exc).__name__}: {exc}'
 finally:
  with lock:state['running']=False
 # Cancellation wins if it arrives during the final page or job teardown.
 with conn() as c:
  c.execute("""UPDATE jobs SET status=CASE WHEN status='cancelling' THEN 'cancelled' ELSE ? END,
               message=CASE WHEN status='cancelling' THEN 'Cancelled' ELSE ? END,updated_at=?
               WHERE id=? AND status IN ('running','cancelling')""",(status,message,int(time.time()),jid))
  final=c.execute('SELECT message FROM jobs WHERE id=?',(jid,)).fetchone()
 with lock:state['message']=final['message'] if final else message


def run_job(job):
 jid=job['id'];kind=job['kind'];payload=json.loads(job['payload']);completion_message='Completed'
 if kind=='crawl':return run_crawl_job(jid,payload)
 update_job(jid,status='running',message='Starting',progress='')
 try:
  if kind=='index':
   update_job(jid,message='Scanning local media',progress=payload['folder'])
   result=index_local_folder(payload['folder'])
   update_job(jid,progress=json.dumps(result),message=f"Indexed {result['indexed_new']} images and {result['videos_indexed_new']} videos")
  elif kind in ('tiktok_profile','tiktok_hashtag'):
   execute_tiktok_job(jid,kind,payload)
  else:raise RuntimeError('Unknown job type')
  update_job(jid,status='completed',message=completion_message)
 except Exception as e:
  status='cancelled' if 'Stopped by user' in str(e) else 'failed'
  update_job(jid,status=status,message=f'{type(e).__name__}: {e}')

def queue_loop():
 while True:
  job=None
  try:
   with conn() as c:
    row=c.execute("SELECT * FROM jobs WHERE status='queued' AND kind!='upscale' ORDER BY id LIMIT 1").fetchone()
    if row:job=dict(row)
  except Exception as exc:
   with lock:state['message']='Queue database temporarily unavailable: '+type(exc).__name__
   job_wakeup.wait(2);job_wakeup.clear();continue
  if job:
   try:run_job(job)
   except Exception as exc:
    with lock:state['message']='Queue worker recovered from '+type(exc).__name__
   continue
  job_wakeup.wait(1);job_wakeup.clear()

@app.post('/api/upscale/batch')
def queue_upscale_batch():
 data=request.get_json(silent=True) or {}
 ids=data.get('image_ids')
 try:scale=strict_int(data.get('scale',4))
 except (TypeError,ValueError):return jsonify(error='Scale must be an integer'),400
 if not isinstance(ids,list) or not ids or len(ids)>50:return jsonify(error='Provide 1–50 image_ids'),400
 if scale not in (2,4):return jsonify(error='Scale must be 2 or 4'),400
 engine=str(data.get('engine','offline')).lower()
 if engine not in ('auto','offline','hybrid','local','remote','pillow','realesrgan'):return jsonify(error='Engine must be offline, hybrid, local, remote, pillow, or realesrgan'),400
 try: ids=list(dict.fromkeys(strict_int(x) for x in ids))
 except (TypeError,ValueError):return jsonify(error='Every image_id must be an integer'),400
 with conn() as c:
  rows=c.execute(f"SELECT id,source,local_path FROM images WHERE id IN ({','.join('?' for _ in ids)})",ids).fetchall()
 by_id={r['id']:r for r in rows}
 if len(by_id)!=len(ids):return jsonify(error='One or more selected images were not found'),404
 for image_id in ids:
  row=by_id[image_id]
  if row['source'] not in ('local','enhanced') or not row['local_path']:
   return jsonify(error=f'Image {image_id} is remote-only. Batch upscaling requires local indexed files.'),409
  path=allowed_local_path(row['local_path'])
  if not path or not path.is_file():return jsonify(error=f'Local source for image {image_id} is missing or not permitted'),404
 jobs=[enqueue_job('upscale',{'image_id':image_id,'scale':scale,'engine':engine}) for image_id in ids]
 return jsonify(queued=True,jobs=jobs,count=len(jobs),scale=scale),202

@app.get('/api/upscale/status')
def upscale_status():
 return jsonify({**engine_status(), 'output_dir':str(ENHANCED), 'supported_scales':[2,4], 'default_scale':4, 'default_engine':'offline'})

@app.post('/api/upscale')
def queue_upscale():
 data=request.get_json(silent=True) or request.form
 try:
  image_id=strict_int(data.get('image_id',data.get('id',0)))
  scale=strict_int(data.get('scale',4))
 except (TypeError,ValueError):return jsonify(error='image_id and scale must be integers'),400
 if image_id<1:return jsonify(error='Select a valid indexed image'),400
 if scale not in (2,4):return jsonify(error='Scale must be 2 or 4'),400
 engine=str(data.get('engine','offline')).lower()
 if engine not in ('auto','offline','hybrid','local','remote','pillow','realesrgan'):return jsonify(error='Engine must be offline, hybrid, local, remote, pillow, or realesrgan'),400
 with conn() as c:
  row=c.execute('SELECT id,source,local_path FROM images WHERE id=?',(image_id,)).fetchone()
 if not row:return jsonify(error='Image not found'),404
 if row['source'] not in ('local','enhanced') or not row['local_path']:
  return jsonify(error='This image is remote-only. Index/download it into local storage before upscaling.'),409
 path=allowed_local_path(row['local_path'])
 if not path or not path.is_file():return jsonify(error='Local source file is missing or not permitted'),404
 jid=enqueue_job('upscale',{'image_id':image_id,'scale':scale,'engine':engine})
 return jsonify(queued=True,job_id=jid,image_id=image_id,scale=scale),202

@app.get('/api/jobs')
def list_jobs():
 with conn() as c:
  rows=c.execute("""SELECT id,kind,status,progress,message,created_at,updated_at FROM jobs
                     ORDER BY status IN ('running','cancelling') DESC,id DESC LIMIT 60""").fetchall()
 return jsonify(jobs=[dict(r) for r in rows])

@app.post('/api/jobs/<int:jid>/cancel')
def cancel_crawl(jid):
 with conn() as c:
  changed=c.execute("""UPDATE jobs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancelling' END,
                       message=CASE WHEN status='queued' THEN 'Cancelled' ELSE 'Stopping crawl…' END,updated_at=?
                       WHERE kind='crawl' AND id=? AND status IN ('queued','running')""",(int(time.time()),jid))
  row=c.execute("SELECT status FROM jobs WHERE kind='crawl' AND id=?",(jid,)).fetchone()
  if not row:return jsonify(error='Crawl job not found'),404
  if not changed.rowcount and row['status'] not in ('cancelled','cancelling'):
   return jsonify(error='This crawl has already finished.'),409
 return jsonify(job_id=jid,status=row['status'])

@app.post('/api/jobs/<int:jid>/retry')
def retry_job(jid):
 with conn() as c:
  changed=c.execute("""UPDATE jobs SET status='queued',message='Queued for retry',progress='',updated_at=?
                       WHERE id=? AND status IN ('failed','cancelled')""",(int(time.time()),jid))
  if not changed.rowcount:
   if not c.execute('SELECT 1 FROM jobs WHERE id=?',(jid,)).fetchone():return jsonify(error='Job not found'),404
   return jsonify(error='Only failed or cancelled jobs can be retried.'),409
 job_wakeup.set();return jsonify(queued=True)

@app.post('/api/jobs/<int:jid>/remove')
def remove_job(jid):
 with conn() as c:
  if not c.execute("DELETE FROM jobs WHERE id=? AND status NOT IN ('running','cancelling')",(jid,)).rowcount:
   if not c.execute('SELECT 1 FROM jobs WHERE id=?',(jid,)).fetchone():return jsonify(error='Job not found'),404
   return jsonify(error='Cannot remove a running or stopping job'),409
 return jsonify(removed=True)

@app.get('/api/health')
def health():
 try:
  with conn() as c:
   db_check=c.execute('PRAGMA quick_check').fetchone()[0]
   heartbeat=c.execute("SELECT updated_at FROM service_heartbeats WHERE service='upscale'").fetchone()
  worker_alive=bool(heartbeat and int(time.time())-heartbeat['updated_at']<15)
 except Exception as exc:
  db_check='error: '+type(exc).__name__;worker_alive=False
 return jsonify(status='ok' if db_check=='ok' else 'degraded', database=db_check,
                sqlite=sqlite3.sqlite_version, pillow=bool(Image), queue_worker=job_worker_started,
                upscale_worker=worker_alive, upscaler=engine_status())

@app.get('/api/stats')
def stats():
 with conn() as c:
  total=c.execute('SELECT COUNT(*) FROM images').fetchone()[0]; web=c.execute("SELECT COUNT(*) FROM images WHERE source='web'").fetchone()[0]; local=c.execute("SELECT COUNT(*) FROM images WHERE source='local'").fetchone()[0]; pages=c.execute('SELECT COUNT(*) FROM pages').fetchone()[0]; videos=c.execute('SELECT COUNT(*) FROM videos').fetchone()[0]
 return jsonify(images=total,videos=videos,web_images=web,local_images=local,pages=pages)
def start_queue_worker():
 global job_worker_started
 with job_worker_guard:
  if job_worker_started:return
  queue_thread=threading.Thread(target=queue_loop,daemon=True,name='imagespider-job-queue')
  queue_thread.start();job_worker_started=True

@app.before_request
def ensure_queue_worker():
 start_queue_worker()

if __name__=='__main__':app.run(host='127.0.0.1',port=int(os.environ.get('PORT','8765')),debug=False,threaded=True)
