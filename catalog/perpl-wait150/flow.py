import time

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

say('WAIT START')
time.sleep(150)
say('WAIT END')
print('RC 0')
