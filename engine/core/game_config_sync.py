"""从 4399 资源服下载本周配置包并解包为 JSON 表。

版本规则：以 2026-10-26 为基准每 7 天递增，周内热更时文件名序号 1→2→3。
输出目录：cg_config_out_cg1_<日期>_<序号>
"""
import urllib.error
import hashlib,json,lzma,struct,urllib.request,zlib,re,tempfile,os,shutil
from datetime import date,datetime,timedelta
from pathlib import Path
from urllib.parse import urlsplit
from game_version import beijing_now,latest_config_folder,config_is_stale,BEIJING

ROOT=Path(__file__).resolve().parent
BASE='https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/assets/data/'
ANCHOR=date(2026,10,26);STEP=7
HEADERS={'User-Agent':'Mozilla/5.0','Referer':'https://www.4399.com/flash/zmhj.htm?g=5'}
KEY_TABLES=('Pet','Shop','Dungeon','Activity','Prop')
SWF_PREFIX='CG_CONFIG_SWF'
ENTRY_URL='https://www.4399.com/flash/zmhj.htm?g=5'
UPGRADER_UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) LanyueConfigUpdater/2.0'
STATE_FILE='config_sync_state.json'
MAX_HTML=2*1024*1024
MAX_SWF=8*1024*1024
MAX_XML=1024*1024
MAX_CONFIG=16*1024*1024


def _beijing_stamp():
    return beijing_now().isoformat(timespec='seconds')


def _validate_url(url, role):
    if (not isinstance(url, str) or not url or len(url) > 600
            or any(ord(ch) < 32 or ch in ' \\' for ch in url)):
        raise ValueError('官方资源地址格式异常')
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443)):
        raise ValueError('官方资源地址格式异常')
    if role == 'entry':
        if parsed.hostname != 'www.4399.com' or parsed.path != '/flash/zmhj.htm':
            raise ValueError('官方入口地址异常')
    elif parsed.hostname != 'sda.4399.com':
        raise ValueError('官方资源跳转到了不在白名单中的地址')
    if role == 'loader' and not re.fullmatch(
            r'/4399swf/upload_swf/[A-Za-z0-9_]+/[A-Za-z0-9_]+/\d{8}/\d+/v\d+[a-z]{0,2}\.htm', parsed.path):
        raise ValueError('官方入口没有指向预期的游戏加载页')
    if role == 'swf' and not re.fullmatch(r'/4399swf/.+/v\d+[a-z]{0,2}\.swf', parsed.path):
        raise ValueError('官方加载页没有指向预期的游戏 SWF')
    if role == 'assets' and not re.fullmatch(
            r'/4399swf/.+/assets/data/(?:gameresources_\d{8}_\d+\.xml|cg1_\d{8}_[1-9]\d*\.swf)', parsed.path):
        raise ValueError('官方资源地址格式异常')
    return url


def _http_get(url, role, opener=None, timeout=20, limit=MAX_HTML, referer=None):
    _validate_url(url, role)
    headers_out = {'User-Agent': UPGRADER_UA, 'Accept': '*/*'}
    if referer:
        headers_out['Referer'] = referer
    request = urllib.request.Request(url, headers=headers_out)
    try:
        http = (opener or urllib.request.urlopen)(request, timeout=timeout)
    except Exception as exc:
        raise RuntimeError('官方公开资源暂时无法连接') from exc
    try:
        final = http.geturl() if hasattr(http, 'geturl') else url
        _validate_url(final, role if role in ('entry', 'loader', 'swf') else 'assets')
        if getattr(http, 'status', 200) != 200:
            raise RuntimeError('官方公开资源没有返回成功状态')
        headers_out = getattr(http, 'headers', {}) or {}
        declared = headers_out.get('Content-Length')
        if declared is not None:
            try:
                declared_n = int(declared)
            except (TypeError, ValueError):
                declared_n = 0
            if declared_n > limit:
                raise RuntimeError('官方公开资源超出大小限制')
        data = http.read(limit + 1)
        if len(data) > limit:
            raise RuntimeError('官方公开资源超出大小限制')
        return data, headers_out
    finally:
        try:
            http.close()
        except Exception:
            pass


def _head_asset(url, opener=None, timeout=15):
    _validate_url(url, 'assets')
    try:
        http = (opener or urllib.request.urlopen)(
            urllib.request.Request(url, method='HEAD', headers=HEADERS), timeout=timeout)
        try:
            final = http.geturl() if hasattr(http, 'geturl') else url
            _validate_url(final, 'assets')
            if getattr(http, 'status', 200) != 200:
                return {}
            headers = getattr(http, 'headers', {}) or {}
            size = headers.get('Content-Length')
            return {'size': int(size) if str(size or '').isdigit() else None,
                    'last_modified': str(headers.get('Last-Modified') or '')[:80]}
        finally:
            try:
                http.close()
            except Exception:
                pass
    except Exception:
        return {}


def _parse_entry_document(document):
    if isinstance(document, bytes):
        document = document.decode('gb18030', 'ignore')
    if not isinstance(document, str) or len(document) > MAX_HTML:
        raise ValueError('官方入口页面格式异常')
    match = re.search(r"game_url_arr\s*\[\s*5\s*\]\s*=\s*['\"]([^'\"]+)['\"]", document)
    if not match:
        raise ValueError('官方入口页面未找到游戏 5 的加载入口')
    return _validate_url(match.group(1), 'loader')


def _parse_loader_document(document, loader_url):
    _validate_url(loader_url, 'loader')
    if isinstance(document, bytes):
        document = document.decode('gb18030', 'ignore')
    if not isinstance(document, str) or len(document) > MAX_HTML:
        raise ValueError('官方游戏加载页格式异常')
    match = None
    for tag in re.finditer(r'<param\b[^>]*>', document, re.I):
        if re.search(r'\bname\s*=\s*[\'"]movie[\'"]', tag.group(0), re.I):
            match = re.search(r'\bvalue\s*=\s*[\'"]([^\'"]+)[\'"]', tag.group(0), re.I)
            if match:
                break
    if not match:
        match = re.search(r'<embed\b[^>]*\bsrc\s*=\s*[\'"]([^\'"]+\.swf)[\'"]', document, re.I)
    if not match:
        raise ValueError('官方游戏加载页未找到版本化 SWF')
    name = match.group(1)
    if not re.fullmatch(r'v\d+[a-z]{0,2}\.swf', name):
        raise ValueError('官方游戏 SWF 文件名异常')
    return _validate_url(loader_url.rsplit('/', 1)[0] + '/' + name, 'swf')


def _parse_manifest_config(document):
    if isinstance(document, bytes):
        document = document.decode('utf-8-sig', 'replace')
    if not isinstance(document, str) or len(document) > MAX_XML or '<data' not in document.lower():
        raise ValueError('官方资源清单格式异常')
    for block in re.findall(r'<item\b[^>]*>(.*?)</item>', document, re.S | re.I):
        name = re.search(r'<name>\s*([^<]+?)\s*</name>', block, re.I)
        if not name or name.group(1).strip() != 'config':
            continue
        url = re.search(r'<url>\s*([^<]+?)\s*</url>', block, re.I)
        if not url:
            raise ValueError('官方资源清单缺少配置地址')
        value = url.group(1).strip()
        if not re.fullmatch(r'assets/data/(cg1_\d{8}_[1-9]\d*\.swf)', value):
            raise ValueError('官方资源清单中的配置文件名异常')
        return value.rsplit('/', 1)[1], value
    raise ValueError('官方资源清单未找到 config 项')


def _release_from_swf_file(swf_file):
    match = re.fullmatch(r'v(\d{3,8})[a-z]{0,2}\.swf', swf_file or '')
    if not match or match.group(1).startswith('0'):
        raise ValueError('官方游戏文件名中没有可识别的发布版本号')
    digits = match.group(1)
    literal = (digits[:-2] + '.' + digits[-2:]).rstrip('0').rstrip('.')
    if not literal:
        raise ValueError('官方游戏文件名中的发布版本号无法解析')
    return literal


def _expand_swf(raw):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 8 or len(raw) > MAX_SWF:
        raise ValueError('官方游戏 SWF 大小或文件头异常')
    raw = bytes(raw)
    signature = raw[:3]
    try:
        if signature == b'ZWS':
            if len(raw) < 17 or int.from_bytes(raw[8:12], 'little') != len(raw) - 17:
                raise ValueError('官方 LZMA SWF 压缩长度不一致')
            prop = raw[12:17]
            pb, remainder = divmod(prop[0], 45)
            lp, lc = divmod(remainder, 9)
            dict_size = int.from_bytes(prop[1:5], 'little')
            if pb > 4 or lp > 4 or lc > 8 or dict_size < 4096 or dict_size > (64 * 1024 * 1024):
                raise ValueError('官方 LZMA SWF 属性超出支持范围')
            decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[{
                'id': lzma.FILTER_LZMA1, 'dict_size': dict_size, 'lc': lc, 'lp': lp, 'pb': pb,
            }])
            body = decoder.decompress(raw[17:], max_length=32 * 1024 * 1024 + 1)
            if not decoder.eof or decoder.unused_data:
                raise ValueError('官方 LZMA SWF 展开结果异常')
            return body
        if signature == b'CWS':
            body = zlib.decompress(raw[8:])
            if len(body) > 32 * 1024 * 1024:
                raise ValueError('官方 SWF 超出大小限制')
            return body
        if signature == b'FWS':
            return raw[8:]
    except ValueError:
        raise
    except (lzma.LZMAError, zlib.error, MemoryError) as exc:
        raise ValueError('官方 SWF 容器无法安全展开') from exc
    raise ValueError('官方游戏文件不是受支持的 SWF 容器')


def _manifest_from_swf(expanded):
    hits = sorted(set(re.findall(rb'assets/data/(gameresources_\d{8}_\d+\.xml)', expanded)))
    if len(hits) != 1:
        raise ValueError('官方游戏文件未唯一指向资源清单')
    return hits[0].decode('ascii')


def _official_target(opener=None, timeout=20, cached=None):
    """按官方客户端链路确定当前配置：入口→加载页→SWF→资源清单→config."""
    cached = cached if isinstance(cached, dict) else {}
    entry, _ = _http_get(ENTRY_URL, 'entry', opener, timeout, MAX_HTML, 'https://www.4399.com/')
    loader_url = _parse_entry_document(entry)
    loader, _ = _http_get(loader_url, 'loader', opener, timeout, MAX_HTML, ENTRY_URL)
    swf_url = _parse_loader_document(loader, loader_url)
    swf_file = swf_url.rsplit('/', 1)[1]
    release = _release_from_swf_file(swf_file)
    base = swf_url.rsplit('/', 1)[0]
    swf_sha = swf_bytes = 0
    if (cached.get('swf_url') == swf_url and cached.get('swf_sha256')
            and cached.get('manifest_url') and cached.get('release') == release):
        manifest = str(cached.get('manifest') or '')
        manifest_url = str(cached.get('manifest_url') or '')
        swf_sha = str(cached.get('swf_sha256') or '')
        swf_bytes = int(cached.get('swf_bytes') or 0)
        document = None
        if re.fullmatch(r'gameresources_\d{8}_\d+\.xml', manifest):
            try:
                document, _ = _http_get(manifest_url, 'assets', opener, timeout, MAX_XML, swf_url)
            except Exception:
                document = None
        if document is None:
            raw, _ = _http_get(swf_url, 'swf', opener, timeout, MAX_SWF, loader_url)
            expanded = _expand_swf(raw)
            manifest = _manifest_from_swf(expanded)
            manifest_url = base + '/assets/data/' + manifest
            document, _ = _http_get(manifest_url, 'assets', opener, timeout, MAX_XML, swf_url)
            swf_sha = hashlib.sha256(raw).hexdigest()
            swf_bytes = len(raw)
    else:
        raw, _ = _http_get(swf_url, 'swf', opener, timeout, MAX_SWF, loader_url)
        expanded = _expand_swf(raw)
        manifest = _manifest_from_swf(expanded)
        manifest_url = base + '/assets/data/' + manifest
        document, _ = _http_get(manifest_url, 'assets', opener, timeout, MAX_XML, swf_url)
        swf_sha = hashlib.sha256(raw).hexdigest()
        swf_bytes = len(raw)
    config_name, config_rel = _parse_manifest_config(document)
    config_url = base + '/' + config_rel
    _validate_url(config_url, 'assets')
    return {'release': release, 'swf_file': swf_file, 'swf_url': swf_url,
            'swf_sha256': swf_sha, 'swf_bytes': swf_bytes,
            'manifest': manifest, 'manifest_url': manifest_url,
            'config_name': config_name, 'config_url': config_url,
            'source': 'official_manifest'}


def _state_path(root):
    return Path(root) / STATE_FILE


def read_state(root=None):
    """读取上次官方核对记录；仅本地 JSON，不联网。"""
    try:
        data = json.loads(_state_path(root or ROOT).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_state(root, state):
    path = _state_path(root)
    temp = path.with_name(path.name + '.' + str(os.getpid()) + '.tmp')
    try:
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temp, path)
    except OSError:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _folder_matches(folder, data):
    """Verify remote config tables equal the installed folder without touching it."""
    folder = Path(folder)
    with tempfile.TemporaryDirectory(prefix='.cg1_verify_') as tmp:
        stage = Path(tmp) / 'tables'
        header, names, skipped = unpack(data, stage)
        if any(not (stage / (key + '.json')).is_file() for key in KEY_TABLES):
            return False, 0
        existing = {p.name: p.read_bytes() for p in folder.glob('*.json')}
        fresh = {p.name: p.read_bytes() for p in stage.glob('*.json')}
        return existing == fresh, len(names)


class AMF:
    def __init__(self,data):self.data=data;self.pos=0;self.strings=[];self.objects=[];self.traits=[]
    def take(self,n):b=self.data[self.pos:self.pos+n];assert len(b)==n;self.pos+=n;return b
    def u29(self):
        v=0
        for i in range(4):
            b=self.take(1)[0]
            if i==3:return (v<<8)|b
            v=(v<<7)|(b&127)
            if b<128:return v
    def string(self):
        n=self.u29()
        if not n&1:return self.strings[n>>1]
        if n>>1==0:return ''
        s=self.take(n>>1).decode('utf-8');self.strings.append(s);return s
    def read(self):
        t=self.take(1)[0]
        if t in (0,1):return None
        if t in (2,3):return t==3
        if t==4:
            v=self.u29();return v-0x20000000 if v&0x10000000 else v
        if t==5:return struct.unpack('>d',self.take(8))[0]
        if t==6:return self.string()
        if t==12:
            n=self.u29()
            if not n&1:return self.objects[n>>1]
            b=self.take(n>>1);self.objects.append(b);return b
        if t==9:
            n=self.u29()
            if not n&1:return self.objects[n>>1]
            a={};idx=len(self.objects);self.objects.append(a)
            while True:
                k=self.string()
                if not k:break
                a[k]=self.read()
            values=[self.read() for _ in range(n>>1)]
            if a:
                a.update({str(i):v for i,v in enumerate(values)});return a
            self.objects[idx]=values;return values
        if t==10:
            n=self.u29()
            if not n&1:return self.objects[n>>1]
            if not n&2:trait=self.traits[n>>2]
            else:
                assert not n&4,'externalizable'
                trait=(self.string(),bool(n&8),[self.string() for _ in range(n>>4)]);self.traits.append(trait)
            a={};self.objects.append(a)
            for k in trait[2]:a[k]=self.read()
            if trait[1]:
                while True:
                    k=self.string()
                    if not k:break
                    a[k]=self.read()
            return a
        if t==17:
            n=self.u29()
            if not n&1:return self.objects[n>>1]
            self.take(1);a={};self.objects.append(a)
            for _ in range(n>>1):k=self.read();a[str(k)]=self.read()
            return a
        raise ValueError('AMF marker '+str(t)+' at '+str(self.pos))


def head(name,timeout=8):
    try:
        r=urllib.request.urlopen(urllib.request.Request(BASE+name,method='HEAD',headers=HEADERS),timeout=timeout)
        size=int(r.headers.get('Content-Length') or 0)
        return r.status,size
    except urllib.error.HTTPError as exc:
        return exc.code,0
    except Exception:
        return None,0


def discover(today=None,weeks=8):
    """兼容回退：按日期从今天向回逐日探测 cg1_YYYYMMDD_N.swf（最多回溯 weeks 周）。

    官方发布日常为周一、周二热更，节假日可能顺延；不再只检查固定锚点的 7 天倍数。
    """
    today=today or beijing_now().date()
    earliest=max(ANCHOR,today-timedelta(days=max(1,weeks)*STEP))
    day=today
    while day>=earliest:
        best=None
        for idx in range(1,8):
            name='cg1_%s_%d.swf'%(day.strftime('%Y%m%d'),idx)
            status,size=head(name)
            if status==404:break
            if status!=200:raise RuntimeError('资源服状态未确认，不回退到旧版本')
            best={'name':name,'size':size,'date':day,'index':idx}
        if best:return best
        day-=timedelta(days=1)
    return None

def fetch(name,timeout=90):
    r=urllib.request.urlopen(urllib.request.Request(BASE+name,headers=HEADERS),timeout=timeout)
    return r.read()


def unpack(data,out):
    out=Path(out);out.mkdir(exist_ok=True)
    reader=AMF(data);header=reader.read();names=[];skipped=[]
    for _ in range(header['fn']):
        meta=AMF(zlib.decompress(reader.read(),-15)).read()
        payload=lzma.decompress(meta['data']) if meta['ver']==2 else zlib.decompress(meta['data'])
        value=AMF(payload).read() if meta['ver']==2 else json.loads(payload)
        name=meta['prefixName'];assert '/' not in name and '\\' not in name
        try:
            (out/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
            names.append(name)
        except ValueError:
            skipped.append(name)
    return header,names,skipped


PAUSE_FILE='config_sync_pause.json'


def _config_key(name):
    """从 cg1_日期_序号.swf 或配置目录名提取 (日期, 序号)。"""
    match=re.search(r'(\d{8})_(\d+)',Path(name).name)
    return (match.group(1),int(match.group(2))) if match else None


def _pause_path(dest_root=None):
    return Path(dest_root or ROOT)/PAUSE_FILE


def paused_until(dest_root=None):
    """返回暂停自动检查的截止时间；未暂停或已到期返回 None。"""
    try:
        data=json.loads(_pause_path(dest_root).read_text(encoding='utf-8'))
        until=datetime.fromisoformat(data['until'])
    except (OSError,ValueError,KeyError,TypeError):
        return None
    if until.tzinfo is None:
        until=until.replace(tzinfo=BEIJING)
    return until if beijing_now()<until else None


def _clear_pause(dest_root=None):
    try:
        _pause_path(dest_root).unlink()
    except OSError:
        pass


def _next_check(item,local):
    """服务器没有新包时，最迟12小时后允许下次启动重查。"""
    today=beijing_now().date()
    dates=[]
    for name in (item.get('name'),local.name):
        key=_config_key(name)
        if key:
            dates.append(datetime.strptime(key[0],'%Y%m%d').date())
    base=max(dates) if dates else today
    check=ANCHOR
    while check<=base:
        check+=timedelta(days=STEP)
    while check<today:
        check+=timedelta(days=STEP)
    until=datetime(check.year,check.month,check.day,12,tzinfo=BEIJING)
    while until<=beijing_now():
        until+=timedelta(days=STEP)
    return min(until, beijing_now()+timedelta(hours=12))


def _write_pause(dest_root,until,item,local):
    data={'until':until.isoformat(),'checked_at':beijing_now().isoformat(),
          'server':item['name'],'local':local.name,
          'confirmed_latest':item['name']==local.name.removeprefix('cg_config_out_')+'.swf'}
    try:
        _pause_path(dest_root).write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    except OSError:
        pass


def install_config(data,name,dest_root=None,log=print,allow_replace=False):
    """完整解包和校验后才发布目录，失败不破坏已有可用配置。

    同名配置内容不同时：默认拒绝；allow_replace=True 时先移开旧目录再原子换入，
    换入失败自动恢复旧目录，成功后再清理备份。
    """
    if not re.fullmatch(r'cg1_\d{8}_[1-9]\d*\.swf',name):
        raise ValueError('请选择原名为 cg1_日期_序号.swf 的配置文件')
    root=Path(dest_root or ROOT);root.mkdir(parents=True,exist_ok=True)
    folder=root/('cg_config_out_'+name[:-4])
    replaced=False
    with tempfile.TemporaryDirectory(prefix='.cg1_unpack_',dir=root) as tmp:
        stage=Path(tmp)/'tables'
        header,names,skipped=unpack(data,stage)
        missing=[k for k in KEY_TABLES if not (stage/(k+'.json')).is_file()]
        if missing:raise RuntimeError('关键表缺失：'+'、'.join(missing))
        for key in KEY_TABLES:
            value=json.loads((stage/(key+'.json')).read_text(encoding='utf-8-sig'))
            if not isinstance(value,dict) or not value:
                raise RuntimeError('关键表无效：'+key)
        if folder.exists():
            old={p.name:p.read_bytes() for p in folder.glob('*.json')}
            new={p.name:p.read_bytes() for p in stage.glob('*.json')}
            if old!=new:
                if not allow_replace:
                    raise RuntimeError('同名配置内容不同，保留原目录；请核实热更序号')
                backup=root/(folder.name+'.bak')
                if backup.exists():shutil.rmtree(backup)
                folder.rename(backup)
                try:
                    stage.rename(folder)
                except Exception:
                    if folder.exists():shutil.rmtree(folder,ignore_errors=True)
                    if backup.exists():backup.rename(folder)
                    raise
                shutil.rmtree(backup,ignore_errors=True)
                replaced=True
        else:
            stage.rename(folder)
    log('解包完成：%d 张表（跳过非 JSON %d 张）→ %s'%(len(names),len(skipped),folder))
    log('关键表校验通过：'+'/'.join(KEY_TABLES))
    _clear_pause(root)
    return {'name':name,'folder':str(folder),'tables':len(names),'skipped':skipped,'replaced':replaced}

def import_config(path,dest_root=None,log=print):
    path=Path(path)
    return install_config(path.read_bytes(),path.name,dest_root,log)

def sync(dest_root=None,log=print,opener=None,timeout=20,force=False):
    """按官方客户端实际引用的资源清单核对/下载当前配置。

    链路：入口页→版本化加载页→当前 SWF→gameresources_*.xml→config (cg1_*.swf)。
    同名文件会用 SHA-256/Last-Modified 复核，不再只凭文件名判断“无更新”。
    官方清单解析失败时才回退到日期命名探测。
    """
    root=Path(dest_root or ROOT);root.mkdir(parents=True,exist_ok=True)
    state=read_state(root)
    target=None
    try:
        target=_official_target(opener=opener,timeout=timeout,cached=state)
    except Exception as exc:
        item=discover()
        if not item:raise RuntimeError('无法确认官方当前配置：'+str(exc)[:120])
        target={'release':'','swf_file':'','swf_url':'','swf_sha256':'','swf_bytes':0,
                'manifest':'','manifest_url':'','config_name':item['name'],
                'config_url':BASE+item['name'],'source':'discovery_fallback'}
        log('官方资源清单暂不可用（%s），回退按日期探测：%s'%(str(exc)[:80],item['name']))
    config_name=target['config_name']
    folder_name='cg_config_out_'+config_name[:-4]
    local=latest_config_folder(root)
    checked_at=_beijing_stamp()
    same_installed=(state.get('installed_folder')==folder_name and state.get('config_name')==config_name
                    and len(state.get('config_sha256') or '')==64)

    def finish(folder,sha,size,last_modified,tables,*,up_to_date,verified):
        new_state={'schema':1,'checked_at':checked_at,'release':target.get('release',''),
                   'swf_file':target.get('swf_file',''),'swf_url':target.get('swf_url',''),
                   'swf_sha256':target.get('swf_sha256',''),'swf_bytes':int(target.get('swf_bytes') or 0),
                   'manifest':target.get('manifest',''),'manifest_url':target.get('manifest_url',''),
                   'config_name':config_name,'config_url':target['config_url'],
                   'config_sha256':sha,'config_size':int(size or 0),
                   'config_last_modified':last_modified or '',
                   'installed_folder':folder.name,'source':target.get('source','')}
        _write_state(root,new_state)
        until=beijing_now()+timedelta(hours=12)
        _write_pause(root,until,{'name':config_name},folder)
        if up_to_date:
            log('官方配置已核对：%s（发布 v%s · 清单 %s）与本地 %s 一致'
                %(config_name,target.get('release') or '未知',target.get('manifest') or '回退探测',folder.name))
        else:
            log('官方配置已更新：%s（发布 v%s · 清单 %s）→ %s'
                %(config_name,target.get('release') or '未知',target.get('manifest') or '回退探测',folder.name))
        return {'name':config_name,'version':folder.name.removeprefix('cg_config_out_'),
                'folder':str(folder),'tables':int(tables or 0),'skipped':[],
                'up_to_date':bool(up_to_date),'updated':not up_to_date,'verified':bool(verified),
                'release':target.get('release',''),'manifest':target.get('manifest',''),
                'source':target.get('source',''),'checked_at':checked_at,
                'config_sha256':sha or '','paused_until':until.isoformat()}

    if local is not None and local.name==folder_name and same_installed and not force:
        info_head=_head_asset(target['config_url'],opener=opener,timeout=min(timeout,15))
        if (info_head.get('size')==state.get('config_size')
                and (not info_head.get('last_modified')
                     or info_head.get('last_modified')==state.get('config_last_modified'))):
            tables=sum(1 for _ in local.glob('*.json'))
            return finish(local,state.get('config_sha256',''),state.get('config_size',0),
                          state.get('config_last_modified',''),tables,up_to_date=True,verified=True)

    log('解析官方当前版本：v%s → %s → %s'
        %(target.get('release') or '未知',target.get('manifest') or '按日期探测',config_name))
    data,headers=_http_get(target['config_url'],'assets',opener,timeout,MAX_CONFIG,
                           target.get('manifest_url') or ENTRY_URL)
    log('下载完成：%d 字节'%len(data))
    sha=hashlib.sha256(data).hexdigest()
    last_modified=str((headers or {}).get('Last-Modified') or '')[:80]
    if local is not None and local.name==folder_name:
        if same_installed and sha==state.get('config_sha256'):
            tables=sum(1 for _ in local.glob('*.json'))
            return finish(local,sha,len(data),last_modified,tables,up_to_date=True,verified=True)
        matched,tables=_folder_matches(local,data)
        if matched:
            return finish(local,sha,len(data),last_modified,tables,up_to_date=True,verified=True)
        result=install_config(data,config_name,root,log,allow_replace=True)
    else:
        result=install_config(data,config_name,root,log,allow_replace=True)
    folder=Path(result['folder'])
    return finish(folder,sha,len(data),last_modified,result['tables'],up_to_date=False,verified=True)

def _recently_verified(folder,now=None):
    """最近24小时内是否已按官方资源清单核对过该配置（读本地状态文件）。"""
    if folder is None:return False
    folder=Path(folder)
    current=beijing_now(now)
    state=read_state(folder.parent)
    if (state.get('installed_folder')!=folder.name
            or state.get('config_name')!=folder.name.removeprefix('cg_config_out_')+'.swf'):
        return False
    try:
        checked=datetime.fromisoformat(str(state.get('checked_at')))
    except (TypeError,ValueError):
        return False
    if checked.tzinfo is None:checked=checked.replace(tzinfo=BEIJING)
    return 0<= (current-checked).total_seconds() < 24*3600


def _startup_log(text):
    try:print(text,flush=True)
    except Exception:pass


def ensure_config():
    """GUI 启动前确保配置表存在、未过期且近期按官方清单核对过；失败继续。"""
    if os.environ.get('ZM5_CONFIG_PREFLIGHT_DONE')=='1':return
    os.environ['ZM5_CONFIG_PREFLIGHT_DONE']='1'
    local=latest_config_folder()
    if local is not None and not config_is_stale(local) and _recently_verified(local):return
    _startup_log('正在按官方当前版本核对并更新配置表，请稍候...')
    try:
        result=sync(log=_startup_log)
    except Exception as exc:
        _startup_log('配置表更新失败：%s'%exc)
        _startup_log('继续启动，界面会在后台重试。')
        return
    os.environ['ZM5_CONFIG_PREFLIGHT']='1'
    if result.get('up_to_date'):
        _startup_log('官方配置已核对：%s（与本地一致）。'%result['name'])
    else:
        _startup_log('配置表已更新到 %s，启动程序。'%result['name'])


if __name__=='__main__':
    result=sync()
    print(json.dumps(result,ensure_ascii=False))
