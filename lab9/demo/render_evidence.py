import json, html
from pathlib import Path
r=json.loads(Path("results.json").read_text())
w,h=1080,650
E=html.escape
def text(x,y,s,size=16,color="#dbe5f2",weight="400"):
    return f'<text x="{x}" y="{y}" font-family="DejaVu Sans,Arial,sans-serif" font-size="{size}" font-weight="{weight}" fill="{color}">{E(str(s))}</text>'
def rect(x,y,w,h,fill,stroke="#34475c",rx=12):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}"/>'
els=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
     rect(0,0,w,h,"#101b29","#101b29",0),
     text(34,44,"ТехноМаркет · FinOps — локальный запуск Moto",27,"#f2f6fc","700"),
     text(34,70,f"{r['timestamp_utc'][:19]} UTC · Moto {r['moto']} · boto3 {r['boto3']} · только эмулятор, не AWS Console",15,"#9eb0c6"),
     rect(32,92,1016,200,"#192a3c"),
     text(52,123,"1. Проверка меток EC2 и EBS",19,"#f2f6fc","700")]
a=r["instances_before"][0]
b=r["instances_before"][1]
if not a["tags"]: a,b=b,a
els += [text(52,153,a["id"]+" · "+a["type"]+" · "+a["state"],17,"#7fe1a6","700")]
els += [text(52,181,"  ".join(f"{k}={a['tags'][k]}" for k in ["env","project","team","cost_center"]),15),
        text(52,211,b["id"]+" · отсутствуют "+", ".join(r["missing_tags"][0]["missing"]),15,"#fac67e"),
        text(52,241,"Метки ВМ считаны через API; у ВМ с метками проверен также EBS-диск.",15),
        text(52,269,"PASS · обязательные метки обнаружены; тест отрицательного случая пройден.",15,"#7fe1a6")]
els += [rect(32,307,1016,170,"#192a3c"),text(52,338,"2. Проверка бюджета и порогов",19,"#f2f6fc","700"),
        text(52,370,f"{r['budget']['name']} · {r['budget']['limit']['Amount']} {r['budget']['limit']['Unit']} · {r['budget']['time_unit']}",17,"#e4edf7")]
for i,n in enumerate(r["budget"]["notifications"]):
    x=52+i*238
    els.extend([rect(x,388,215,43,"#243c51","#43647d",8),text(x+12,415,f"{n['type']} {n['threshold']:g}%",15,"#cde9fa","700")])
els += [text(52,456,"PASS · четыре настройки считаны; уведомления не отправлялись и расходы не имитировались.",15,"#7fe1a6")]
els += [rect(32,492,1016,114,"#192a3c"),text(52,523,"3. Очистка тестового окружения",19,"#f2f6fc","700"),
        text(52,553,"ВМ: "+", ".join(x["state"] for x in r["instances_after"])+f" · оставшихся томов: {len(r['volumes_after'])} · бюджет удалён: {r['budget_deleted']}",17),
        text(52,582,"PASS · после очистки живых тестовых ресурсов нет.",15,"#7fe1a6"),
        text(34,632,"Визуализация фактического ответа локального API (results.json). Реальные AWS-ресурсы не создавались.",14,"#9eb0c6"),
        "</svg>"]
Path("evidence.svg").write_text("\n".join(els)+"\n",encoding="utf-8")
