"""Что делает ветка установки в env после сообщения о настройке."""
import os

EP = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\cmd\agentsecrets\commands\env.go"
s = open(EP, encoding="utf-8", errors="replace").read().splitlines()
for i in range(215, 238):
    if i < len(s):
        print(str(i + 1) + ">" + s[i].strip().encode("ascii", "replace").decode("ascii")[:70])