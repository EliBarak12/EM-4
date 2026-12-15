"""Static, self-contained report. No remote assets or JavaScript."""
from html import escape as esc
import json
from evaluate import evaluate, summarize
from audit import review

HEAD = """<!doctype html><html dir="rtl" lang="he"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>EM-4 | שחזור בקשות מתוך קריאות לכלים</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#eef4f3;color:#113b39;font:16px/1.55 system-ui,Arial,sans-serif}main{width:min(1060px,94%);margin:24px auto 50px}header,article,.method{border-radius:24px;padding:clamp(15px,3vw,32px);margin-bottom:18px}header{background:#063c38;color:#fff}h1,h2,h3,p{margin:0 0 12px}h1{font-size:clamp(29px,5vw,50px);line-height:1.15;letter-spacing:-.04em}h2{font-size:23px}h3{font-size:16px}header small{color:#c9f881}header table{width:100%;border-collapse:collapse;margin:20px 0}th,td{text-align:right;padding:9px;border-bottom:1px solid #467569}td:nth-child(3){color:#cbfb85;font-weight:700}nav{display:flex;flex-wrap:wrap;gap:8px;margin:15px 0 22px}a{color:inherit}nav a{background:#d6e9e5;text-decoration:none;padding:6px 14px;border-radius:30px}article,.method{background:#fff;border:1px solid #d3dfdc}summary{font-weight:650;cursor:pointer;padding:7px 0}details{margin:6px 0}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}.arm{background:#edf3fb;padding:16px;border-radius:16px;min-width:0}.arm+div{background:#e5f5ec}section{border-right:3px solid #2a8176;padding:0 14px;margin-bottom:10px}pre{direction:ltr;text-align:left;overflow-wrap:anywhere;white-space:pre-wrap;font-size:13px;padding:12px;border-radius:10px;background:#f1f4f2}.wrong{color:#963e14}.muted,small{color:#476966}article{scroll-margin:12px}li{margin:4px 0}code{font-size:14px}ul{padding-inline-start:20px}.txt{white-space:pre-wrap;overflow-wrap:anywhere}@media(max-width:720px){.pair{grid-template-columns:1fr}th,td{padding:6px 3px;font-size:14px}}
</style><main id="top">"""


def block(s):
    return '<div class="txt" dir="auto">'+esc(s)+'</div>'


def listing(strings):
    return '<ul dir="ltr">'+''.join("<li>"+esc(s)+"</li>" for s in strings)+"</ul>"


def make():
    clusters,cases=evaluate()
    report=summarize(clusters)
    a,b=report["totals"].values()
    parts=[HEAD,'''<header><small dir="ltr">EM-4 &nbsp; / &nbsp; MCP Capture</small>
<h1>מה אפשר לשחזר מהכלים?</h1>
<p>שני סוכנים שחזרו את הבקשות מאותן 50 קריאות. הם ראו את הכלים, הפרמטרים והתוצאות. את השאלות, מספר הפניות ותשובות הסוכן שביצע אותן הם לא ראו.</p>
<table><tr><th>מדד</th><th>שיטה קודמת</th><th>שיטה חדשה</th></tr>''']
    for label,field,den in [("דרישות עם סימן בקריאות","grounded","supported"),("כלל הדרישות","recovered","details"),("פניות עם כיסוי מלא","complete","turns"),("דרישות שגויות שנוספו","extra",None),("פניות עם שחזור נפרד","aligned","visible"),("ניסוח זהה למקור","exact","turns")]:
        parts.append(f'<tr><td>{label}</td>')
        for r in (a,b):
            value=str(r.get(field,0))
            if den:
                value+=f' / {r[den]}'
            parts.append(f'<td><bdi>{value}</bdi></td>')
        parts.append('</tr>')
    diff,lo,hi=report['delta_and_95pct']['supported_pp']
    parts.append(f'''</table><p>השינוי בכיסוי הדרישות עם סימן בקריאות הוא <bdi>{diff:+.1f}</bdi> נקודות אחוז. רווח סמך משוער של 95% נע בין <bdi>{lo:+.1f}</bdi> ל־<bdi>{hi:+.1f}</bdi> נקודות אחוז.</p></header>
<div class="method"><h2>איך לקרוא את התוצאות</h2>
<p>16 שיחות סינתטיות חדשות, 23 פניות, שני שרתי MCP אמיתיים בגרסאות קודמות של SQLite ו־Time. שתי בקשות המשך נענו ללא קריאה חדשה. גבולות השיחות היו ידועים. גבולות הפניות בתוך כל שיחה הוסתרו.</p>
<p>השיטה החדשה בודקת תחילה מה היה נחוץ לביצוע הפעולה, אילו אילוצים משתקפים בה ואילו צעדים הסוכן עשוי היה לבחור בעצמו. שתי השיטות התבקשו לשחזר באנגלית, גם כשהמקור בעברית.</p>
<details><summary>איך ניתן הניקוד</summary><p>עורך הניסוי קבע מראש 98 דרישות. מתוך אלה סומנו 78 עם סימן בקריאות לפני קריאת התחזיות. גם כשיש סימן, ייתכן שהסוכן בחר את הפרט בעצמו. הניקוד הידני התבסס על אותה רשימת דרישות עם החלפה אקראית של תוויות השיטות בכל שיחה. השערות שהוזכרו רק בסעיף חוסר הוודאות לא נספרו.</p>
<p>כיסוי מלא פירושו שכל הדרישות המסומנות בפנייה נמצאו. תוספות שגויות נספרות בנפרד. מיזוג פניות עשוי לשמור פרטים בלי לזהות את ההפרדה ביניהן. רווח הסמך מחושב מדגימה חוזרת של שיחות מזווגות 10,000 פעמים. הוא אינו כולל שונות בין ריצות של המודל או בין שופטים. זו הרצה יחידה לכל שיטה, והשופט גם כתב את השאלות. אין כאן מדידה של דיוק על לקוחות אמיתיים.</p></details></div><nav>''')
    for i,c in enumerate(cases.values(),1):
        parts.append(f'<a href="#q{i}">{i} · {c["view"]["server"]}</a>')
    parts.append('</nav>')
    for key,case in cases.items():
        parts.append(f'<article id="{key}"><h2>שיחה {key[1:]} · <bdi>{case["view"]["server"]}</bdi></h2>')
        for j,(question,scope) in enumerate(zip(case["original"],case["scopes"]),1):
            span=",".join(map(str,scope)) if scope else "ללא קריאות"
            parts.append(f'<section><small>פנייה {j} · <bdi>{span}</bdi></small>'+block(question)+'</section>')
        parts.append('<div class="pair">')
        for arm,name in zip(case["arms"],("קודמת","חדשה")):
            t=arm["totals"]
            parts.append(f'<div class="arm"><h3>שיטה {name} · {t["recovered"]} מתוך {t["details"]}</h3>')
            for req in arm["guess"]["requests"]:
                parts.append(block(req["prompt"] or "לא ידוע"))
                flag={"first":"תחילת שיחה","likely":"המשך משוער","uncertain":"הפרדה בספק"}[req["boundary"]]
                parts.append(f'<small>{flag} · קריאות <bdi>{esc(str(req["calls"]))}</bdi></small><br>')
            if arm["grade"]["extra"]:
                parts.append('<div class="wrong">פרטים שגויים'+listing(arm["grade"]["extra"])+'</div>')
            parts.append('<details><summary>הסתייגויות המשחזר</summary>'+listing(arm["guess"]["unknown"])+'</details></div>')
        parts.append('</div>')
        after=review(case["view"],case["arms"][1]["guess"])
        if after["observations"]:
            parts.append('<details><summary>בדיקה נוספת אחרי הניסוי · מחוץ לניקוד</summary>')
            if any(w["kind"]=="retrieval_limit" for w in after["observations"]):
                parts.append('<p>מגבלת שורות אינה מוכיחה כמה פריטים המשתמש ביקש. זה הניסוח לאחר הסתרת הכמות.</p>')
                for req in after["requests"]:
                    parts.append(block(req["possible_request"] or "לא ידוע"))
            if any(w["kind"]=="zone_alias" for w in after["observations"]):
                parts.append('<p>אזור זמן יכול לייצג כמה ערים. לא ידוע באיזה שם מקום השתמש המשתמש.</p>')
            if any(w["kind"]=="ambiguous_turns" for w in after["observations"]):
                parts.append('<p>כמה המרות עשויות לייצג שאלה אחת או כמה הודעות.</p>')
            parts.append('</details>')
        explain={
            "q2":"שתי בקשות אוחדו בשיטה החדשה. האירועים יכולים להתאים גם לשאלה אחת על שתי ערים.",
            "q4":"המרת השעה גלויה, אבל השאלה אם השעה עברה את 20:00 נשארה אצל הסוכן.",
            "q5":"המשתמש ביקש ארבעה מוצרים. שתי השיטות פירשו את מגבלת חמש השורות ככמות שהתבקשה. מצב הבדיקה הנוסף מסמן את הכמות כלא ידועה.",
            "q6":"שתי המרות התבקשו בשאלה אחת. אזור הזמן של קולקטה משמש גם את דלהי. זיהוי אזור הזמן קיבל ניקוד בלי לדרוש זיהוי מדויק של העיר.",
            "q9":"סן פרנסיסקו ולוס אנג׳לס נמצאות באותו אזור זמן. הניקוד מתייחס לאזור הזמן בלבד.",
            "q10":"שתי השיטות ביקשו מחיר לאפשרות החלופית בלבד. אף אחת לא ציינה מחיר לכל תיק שעומד בתנאי.",
            "q15":"שתי השיטות פיצלו פגישה אחת לשתי בקשות. שתי השעות שוחזרו לפי הסדר. משך הפגישה והקשר בין השעות לא שוחזרו.",
            "q16":"הפעם מספר השורות המבוקש אכן הופיע במגבלה. מצב הבדיקה מסתיר גם שתי כמויות נכונות ושומר את יתר הפרטים."
        }
        if key in explain:
            parts.append('<p>'+explain[key]+'</p>')
        parts.append('<details><summary>בדיקת כל דרישה</summary><p>הסדר בכל שורה הוא סימן בקריאות, השיטה הקודמת, השיטה החדשה. סימון <bdi>✓</bdi> מציין התאמה.</p>')
        for idx,criteria in enumerate(case["criteria"]):
            labels=[case["support"][idx]]+[arm["grade"]["hits"][idx] for arm in case["arms"]]
            parts.append(f'<b>פנייה {idx+1}</b>')
            parts.append(listing(['   '.join("✓" if i in s else "–" for s in labels)+"   "+text for i,text in enumerate(criteria,1)]))
        parts.append('</details><details><summary>תשובות הסוכן הראשון</summary>')
        for answer in case["answers"]:
            parts.append(block(answer)+'<hr>')
        parts.append('</details><details><summary>הקריאות והתוצאות המלאות</summary>')
        for i,c in enumerate(case["view"]["calls"],1):
            parts.append(f'<bdi>{i}. {esc(c["tool"])}</bdi><pre>{esc(json.dumps(c,indent=2,ensure_ascii=False))}</pre>')
        parts.append('</details><a href="#top">חזרה למעלה</a></article>')
    parts.append('</main></html>')
    return "".join(parts)


if __name__=="__main__":
    print(make())
