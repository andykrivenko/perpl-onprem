import base64, json
txt = open("C:/Perpl_onprem/docs/perpl-docs-registry.json", encoding="utf-8").read()
i = txt.find("perpl-plan-dovodki")
print("SLICE1=" + base64.b64encode(txt[max(0, i - 150):i + 650].encode("utf-8")).decode("ascii"))
c = open("C:/Perpl_onprem/docs/perpl-docs-changelog.md", encoding="utf-8").read()
print("SLICE2=" + base64.b64encode(c[-1000:].encode("utf-8")).decode("ascii"))
print("SLICE3=" + base64.b64encode(c[:300].encode("utf-8")).decode("ascii"))
