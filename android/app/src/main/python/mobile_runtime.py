"""Android-only embedded workbench and isolated worker IPC."""
import os,sys,socket,threading,time,json,subprocess,io,runpy,secrets,hmac
from pathlib import Path
from http.cookies import SimpleCookie
ROOT=MARKER=SERVER=None
LOCK=threading.Lock()

def recvline(s,limit=262144):
    buf=bytearray()
    while len(buf)<limit:
        ch=s.recv(1)
        if not ch:raise OSError("worker channel closed")
        if ch==b"\n":return bytes(buf)
        buf+=ch
    raise OSError("worker header too long")

def setup(root):
    global ROOT,MARKER
    ROOT=Path(root).resolve();MARKER=ROOT/"android-python";MARKER.touch(exist_ok=True)
    core=ROOT/"engine/core"
    for p in (ROOT,core):
        if str(p) not in sys.path:sys.path.insert(0,str(p))
    import requests,Crypto
    deps=Path(requests.__file__).resolve().parent.parent
    if not (deps/"requests").is_dir() or not (deps/"Crypto").is_dir():raise RuntimeError("Android dependencies missing")
    os.environ.update(LANYUE_ENGINE_PYTHON=str(MARKER),LANYUE_CORE_DIR=str(core),LANYUE_DEPS_DIR=str(deps),
        LANYUE_REAL_ONLY="1",LANYUE_INVENTORY_LIVE_WRITE="1",LANYUE_MARKET_LIVE_WRITE="1",PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
    (ROOT/"data").mkdir(exist_ok=True);(ROOT/"ipc").mkdir(exist_ok=True);os.chdir(ROOT)

class Input:
    def __init__(self,s,text,encoding,errors):
        self.sock=s;raw=s.makefile("wb")
        self.file=io.TextIOWrapper(raw,encoding=encoding,errors=errors,write_through=True) if text else raw
    def write(self,v):return self.file.write(v)
    def flush(self):return self.file.flush()
    def close(self):
        if self.file.closed:return
        try:self.file.close()
        finally:
            try:self.sock.shutdown(socket.SHUT_WR)
            except OSError:pass
    @property
    def closed(self):return self.file.closed
    def __enter__(self):return self
    def __exit__(self,*_):self.close()

def reader(s,text,encoding,errors):
    raw=s.makefile("rb")
    return io.TextIOWrapper(raw,encoding=encoding,errors=errors) if text else raw

def start_worker(root,job,port,secret):
    from java import jclass
    jclass("com.lanyue.workbench.WorkerBridge").start(root,job,int(port),secret)
def cancel_worker(job):
    from java import jclass
    jclass("com.lanyue.workbench.WorkerBridge").cancel(job)

class MobileProcess:
    def __init__(self,args,stdin=None,stdout=None,stderr=None,cwd=None,env=None,text=False,encoding=None,errors=None,
                 universal_newlines=None,bufsize=0,creationflags=0,**kw):
        if not isinstance(args,(list,tuple)) or not args or str(args[0])!=str(MARKER):raise OSError("仅允许内置 Python 工作者")
        self.args=list(map(str,args));self.returncode=None;self.stdin=self.stdout=self.stderr=None
        self._sockets=[];self._lock=False;self._cancel=False;self._threads=[];self._output=[None,None];self._launched=False
        if not LOCK.acquire(timeout=1):raise OSError("已有工作者正在运行")
        self._lock=True
        try:
            self.job=secrets.token_hex(16);secret=secrets.token_hex(32)
            ipc=ROOT/"ipc";self.status=ipc/(self.job+".exit");self.pidfile=ipc/(self.job+".pid");self.pid=None
            argv=list(self.args[1:])
            while argv and argv[0] in ("-u","-X"):
                if argv.pop(0)=="-X":
                    if not argv or argv.pop(0)!="utf8":raise OSError("无效参数")
            if not argv:raise OSError("缺少工作者")
            script=Path(argv[0]).resolve();workdir=Path(cwd or ROOT).resolve()
            if not script.is_relative_to(ROOT) or script.suffix!=".py" or not script.is_file() or not workdir.is_relative_to(ROOT) or not workdir.is_dir():raise OSError("无效工作目录")
            text=bool(text or universal_newlines or encoding or errors);encoding=encoding or "utf-8";errors=errors or "replace";self._text=text
            cfg={"argv":[str(script),*argv[1:]],"cwd":str(workdir),"env":dict(env or os.environ),"stdin":stdin==subprocess.PIPE,
                 "stdout":stdout==subprocess.PIPE,"stderr":"pipe" if stderr==subprocess.PIPE else "merge" if stderr==subprocess.STDOUT else "discard"}
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
                listener.bind(("127.0.0.1",0));listener.listen(4);listener.settimeout(35)
                start_worker(str(ROOT),self.job,listener.getsockname()[1],secret);self._launched=True
                def accept(role):
                    until=time.monotonic()+35
                    while time.monotonic()<until:
                        c,_=listener.accept();c.settimeout(2)
                        try:
                            if hmac.compare_digest(recvline(c,256).decode("ascii"),secret+":"+role):
                                c.settimeout(None);self._sockets.append(c);return c
                        except (OSError,UnicodeError):pass
                        c.close()
                    raise OSError("工作者未连接")
                sock=accept("io");sock.sendall(json.dumps(cfg,ensure_ascii=False).encode()+b"\n")
                self.stdin=Input(sock,text,encoding,errors) if cfg["stdin"] else None
                if self.stdin is None:sock.shutdown(socket.SHUT_WR)
                self.stdout=reader(sock,text,encoding,errors) if cfg["stdout"] else None
                if cfg["stderr"]=="pipe":self.stderr=reader(accept("err"),text,encoding,errors)
                try:self.pid=int(self.pidfile.read_text())
                except (OSError,ValueError):pass
        except BaseException:
            if self._launched:
                try:cancel_worker(self.job)
                except Exception:pass
            for s in self._sockets:s.close()
            self._release();raise
    def _release(self):
        if self._lock:self._lock=False;LOCK.release()
    def poll(self):
        if self.returncode is not None:return self.returncode
        try:code=int(self.status.read_text())
        except (OSError,ValueError):code=None
        if code is None and self.pid and os.name!="nt":
            try:os.kill(self.pid,0)
            except ProcessLookupError:code=-15 if self._cancel else 1
            except PermissionError:pass
        if code is not None:
            if not hasattr(self,"_finished_at"):self._finished_at=time.monotonic()
            if time.monotonic()-self._finished_at<.45:return None
            self.returncode=code
            # socket.makefile holds its own reference, so closing only the base
            # sockets here releases an otherwise leaked descriptor while allowing
            # any remaining buffered stdout/stderr to be consumed.
            for chan in self._sockets:
                try:chan.close()
                except OSError:pass
            self._release()
        return self.returncode
    def wait(self,timeout=None):
        end=None if timeout is None else time.monotonic()+timeout
        while self.poll() is None:
            if end is not None and time.monotonic()>=end:raise subprocess.TimeoutExpired(self.args,timeout)
            time.sleep(.05)
        return self.returncode
    def terminate(self):
        if self.poll() is None:self._cancel=True;cancel_worker(self.job)
    kill=terminate
    def communicate(self,input=None,timeout=None):
        start=time.monotonic()
        if not self._threads:
            for i,stream in enumerate((self.stdout,self.stderr)):
                if stream is not None:
                    def read(n=i,src=stream):
                        try:self._output[n]=src.read()
                        except (OSError,ValueError):self._output[n]="" if self._text else b""
                    t=threading.Thread(target=read,daemon=True);t.start();self._threads.append(t)
        if self.stdin and not self.stdin.closed:
            if input is not None:self.stdin.write(input);self.stdin.flush()
            self.stdin.close()
        self.wait(timeout)
        for t in self._threads:
            t.join(None if timeout is None else max(0,timeout-(time.monotonic()-start)))
            if t.is_alive():raise subprocess.TimeoutExpired(self.args,timeout)
        return tuple(self._output)
    def __enter__(self):return self
    def __exit__(self,*exc):
        if self.stdin:self.stdin.close()
        self.wait()
        for stream in (self.stdout,self.stderr):
            if stream:stream.close()
        for s in self._sockets:s.close()

def worker(root,job,port,secret):
    root=Path(root).resolve();ipc=root/"ipc";ipc.mkdir(exist_ok=True)
    pidfile=ipc/(job+".pid");status=ipc/(job+".exit");pidfile.write_text(str(os.getpid()))
    code=1;conns=[];streams=[]
    try:
        setup(root)
        def connect(role):
            s=socket.create_connection(("127.0.0.1",int(port)),timeout=20);s.sendall((secret+":"+role+"\n").encode("ascii"));s.settimeout(None);conns.append(s);return s
        sock=connect("io");cfg=json.loads(recvline(sock).decode("utf-8"))
        script=Path(cfg["argv"][0]).resolve();cwd=Path(cfg["cwd"]).resolve()
        if not script.is_relative_to(root) or script.suffix!=".py" or not script.is_file() or not cwd.is_relative_to(root):raise ValueError("worker path")
        es=connect("err") if cfg["stderr"]=="pipe" else None
        inp=io.TextIOWrapper(sock.makefile("rb"),encoding="utf-8",errors="replace") if cfg["stdin"] else open(os.devnull,"r",encoding="utf8")
        out=io.TextIOWrapper(sock.makefile("wb"),encoding="utf-8",errors="replace",line_buffering=True,write_through=True) if cfg["stdout"] else open(os.devnull,"w",encoding="utf8")
        err=out if cfg["stderr"]=="merge" else io.TextIOWrapper(es.makefile("wb"),encoding="utf-8",errors="replace",line_buffering=True,write_through=True) if es else open(os.devnull,"w",encoding="utf8")
        streams=[inp,out,err];sys.stdin,sys.stdout,sys.stderr=inp,out,err
        for k,v in cfg["env"].items():
            if isinstance(k,str) and isinstance(v,str) and k not in ("HOME","PYTHONHOME"):os.environ[k]=v
        for p in reversed(str(os.environ.get("PYTHONPATH","")).split(os.pathsep)):
            if p and p not in sys.path:sys.path.insert(0,p)
        sys.path.insert(0,str(script.parent));os.chdir(cwd);sys.argv=cfg["argv"]
        try:runpy.run_path(str(script),run_name="__main__");code=0
        except SystemExit as exc:code=exc.code if type(exc.code) is int else (0 if exc.code is None else 1)
        except BaseException as exc:print("Android 工作者异常："+type(exc).__name__,file=sys.stderr);code=1
    except BaseException:code=1
    finally:
        for s in set(streams):
            try:s.flush();s.close()
            except Exception:pass
        for s in conns:
            try:s.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            s.close()
        tmp=status.with_suffix(".tmp");tmp.write_text(str(code));os.replace(tmp,status)
    return code

def protect_secret(raw,profile,protect):
    try:
        from java import jclass
        vault=jclass("com.lanyue.workbench.Vault")
        return bytes(vault.encrypt(bytes(raw),profile) if protect else vault.decrypt(bytes(raw),profile))
    except Exception as exc:
        from lanyue.secondary import VaultError
        raise VaultError("Android 凭据保护失败，请重新保存。") from exc

def start(root,secret):
    global SERVER
    if SERVER is not None:return SERVER.server_port
    setup(root);subprocess.Popen=MobileProcess
    os.environ["LANYUE_PLAY_SESSION_ENABLED"]="1"
    from lanyue import secondary
    secondary._dpapi=protect_secret
    check=ROOT/"data"/"android-runtime-10304.ok"
    if not check.exists():
        probe=subprocess.run([str(MARKER),"-u",str(ROOT/"lanyue/mobile_worker_probe.py")],
                             input="LANYUE_ANDROID_PROBE",capture_output=True,text=True,timeout=48)
        if probe.returncode!=0 or probe.stdout.strip()!="LANYUE_ANDROID_PROBE:OK" or probe.stderr.strip()!="LANYUE_WORKER_STDERR:OK":
            raise RuntimeError("Android worker execution probe failed")
        # Verify a second fresh process after the first exits, including binary
        # IPC for the inventory/station adapters.
        binary=subprocess.run([str(MARKER),"-u",str(ROOT/"lanyue/mobile_worker_probe.py")],
                              input=b"LANYUE_ANDROID_PROBE",capture_output=True,timeout=48)
        if binary.returncode!=0 or binary.stdout.strip()!=b"LANYUE_ANDROID_PROBE:OK" or binary.stderr.strip()!=b"LANYUE_WORKER_STDERR:OK":
            raise RuntimeError("Android binary worker probe failed")
        # Verify stopping an actually running harmless worker and then starting
        # another job. The network/game is never used in these probes.
        stopped=subprocess.Popen([str(MARKER),"-u",str(ROOT/"lanyue/mobile_worker_probe.py")],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        stopped.stdin.write("LANYUE_STOP_PROBE");stopped.stdin.close()
        if stopped.stdout.readline().strip()!="STOP_READY":raise RuntimeError("Android stop probe not ready")
        stopped.terminate()
        if stopped.wait(timeout=12)!=-15:raise RuntimeError("Android stop probe failed")
        if stopped.stdout:stopped.stdout.close()
        again=subprocess.run([str(MARKER),"-u",str(ROOT/"lanyue/mobile_worker_probe.py")],
                             input="LANYUE_ANDROID_PROBE",capture_output=True,text=True,timeout=48)
        if again.returncode!=0 or again.stdout.strip()!="LANYUE_ANDROID_PROBE:OK":raise RuntimeError("Android worker restart probe failed")
        payload=b"lanyue-vault-probe"
        if protect_secret(protect_secret(payload,"android-probe",True),"android-probe",False)!=payload:
            raise RuntimeError("Android vault probe failed")
        check.write_text("worker IPC and Android Keystore verified",encoding="utf8")
        print("LANYUE_ANDROID_WORKER_STOP_RESTART_VAULT_OK",flush=True)
    from lanyue.server import create_server,WorkbenchHandler
    original=WorkbenchHandler._check_host
    def private_host(self):
        original(self)
        from lanyue.service import WorkbenchError
        try:
            jar=SimpleCookie(self.headers.get("Cookie",""));v=jar.get("lanyue_app")
            if v is not None and hmac.compare_digest(v.value,secret):return
        except Exception:pass
        raise WorkbenchError("请从懒月安卓应用进入")
    WorkbenchHandler._check_host=private_host
    SERVER=create_server("127.0.0.1",0,ROOT/"data")
    threading.Thread(target=SERVER.serve_forever,daemon=True,name="android-lanyue-http").start()
    from lanyue.updater import ensure_in_background
    ensure_in_background();SERVER.workbench.release_monitor.start_background()
    return SERVER.server_port
