import os,sys,time
import winpty
pw=os.environ.get('AS_PW','')
cli=r'C:\Perpl_onprem\releases\agentsecrets-cli\agentsecrets.cmd'
cmd=['cmd.exe','/c',cli,'init','--server','http://127.0.0.1:8000','--storage-mode','1']
env=dict(os.environ)
env['PATH']=r'C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64;C:\Perpl_onprem\releases\agentsecrets-cli;C:\Perpl_onprem\bin;'+env.get('PATH','')
env['USERPROFILE']=r'C:\Users\pplx_svc'
p=winpty.PtyProcess.spawn(cmd, env=env)
buf=''
def waitfor(m,t=90):
    global buf
    end=time.time()+t
    while time.time()<end:
        if m in buf:
            return True
        try:
            d=p.read(4096)
            if d:
                buf+=d
        except EOFError:
            return False
        time.sleep(0.05)
    return False
steps=[('Enter a number','1'),('First name','Perpl'),('Last name','Prefect'),('Email','prefect@perpltech.online'),('Password',pw),('Confirm password',pw)]
for marker,ans in steps:
    if not waitfor(marker):
        print('MISS:'+marker)
        break
    i=buf.index(marker)+len(marker)
    buf=buf[i:]
    p.write(ans+chr(13)+chr(10))
    time.sleep(0.7)
end=time.time()+40
while time.time()<end and p.isalive():
    try:
        d=p.read(4096)
        if d:
            buf+=d
    except EOFError:
        break
    time.sleep(0.1)
out=buf
if pw:
    out=out.replace(pw,'***')
print('ALIVE='+str(p.isalive()))
print(out[-2000:])
