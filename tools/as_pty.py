import os,sys,json,time,threading
import winpty
spec=json.load(open(sys.argv[1],'r',encoding='utf-8'))
env=dict(os.environ)
env['PATH']=r'C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64;C:\Perpl_onprem\releases\agentsecrets-cli;C:\Perpl_onprem\bin;'+env.get('PATH','')
env['USERPROFILE']=r'C:\Users\pplx_svc'
p=winpty.PtyProcess.spawn(spec['cmd'], env=env)
buf=[ ]
def rd():
    while True:
        try:
            d=p.read(4096)
        except Exception:
            return
        if not d:
            return
        buf.append(d)
threading.Thread(target=rd,daemon=True).start()
def snap():
    return ''.join(buf)
def waitfor(m,t=45):
    end=time.time()+t
    while time.time()<end:
        if m in snap():
            return True
        time.sleep(0.05)
    return False
ok=True
for marker,ans in spec.get('steps',[]):
    if not waitfor(marker):
        buf.append(chr(10)+'[MISS:'+marker+']')
        ok=False
        break
    cur=snap(); i=cur.index(marker)+len(marker)
    buf[:]=[cur[i:]]
    p.write(ans+chr(13)+chr(10))
    time.sleep(0.6)
time.sleep(spec.get('wait',20))
san=''.join(c if 32<=ord(c)<127 or c in chr(13)+chr(10) else '.' for c in snap())
open(sys.argv[2],'w',encoding='ascii',errors='replace').write(san[-3000:])
sys.stdout.write('DONE steps_ok='+str(ok))
sys.stdout.flush()
os._exit(0)
