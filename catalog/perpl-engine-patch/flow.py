import hashlib, shutil, time
p = "C:/Perpl_onprem/tools/watchdog-engine.ps1"
old = open(p, "rb").read()
print("BEFORE_SIZE=" + str(len(old)) + " SHA=" + hashlib.sha256(old).hexdigest().upper())
needle = b"if(Inside-Engine){ WLog 'REFUSE executor_inside_engine_tree'; exit 3 }"
repl = b"if((Inside-Engine) -and (-not ($Check -or $Simulate))){ WLog 'REFUSE executor_inside_engine_tree'; exit 3 }"
print("COUNT=" + str(old.count(needle)))
if old.count(needle) != 1:
    print("REFUSE needle count")
else:
    bak = p + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(p, bak)
    print("BACKUP=" + bak + " SHA=" + hashlib.sha256(open(bak, "rb").read()).hexdigest().upper()[:16])
    new = old.replace(needle, repl)
    open(p, "wb").write(new)
    back = open(p, "rb").read()
    print("AFTER_SIZE=" + str(len(back)) + " SHA=" + hashlib.sha256(back).hexdigest().upper() + " CNT=" + str(back.count(repl)))