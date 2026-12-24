import os, glob
ROOT = r"C:\Perpl_onprem"
print("TOOLS=%r" % sorted([os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "tools", "*prefect*"))]))
print("BIN=%r" % sorted([os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "bin", "*prefect*"))]))
print("PY=%r" % sorted([os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "tools", "*.py"))])[:20])
