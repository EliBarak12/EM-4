"""Build a standalone Hebrew report from the frozen synthetic run."""
from html import escape
import json
from score import load, score

notes = [
    "זוהו המוצרים, הדירוג, הסכומים, התקופה וסינון ההזמנות. התאריך במסד הוא מועד ההזמנה. מועד המסירה בפועל אינו זמין.",
    "אותה קריאה בדיוק מופיעה בשיחה 6. אי אפשר להסיק מהקריאה שצריך לענות בשעה בלבד.",
    "הסינון וכמות המלאי שוחזרו. השאילתה מיינה לפי המלאי, אך המשחזר השאיר את הסדר בספק. הוא לא ידע שמטרת המשתמש היא לחדש מלאי.",
    "שתי המרות קובצו נכון. הסוכן לא ידע שהמשתמש ביקש לציין מעבר יום או שהזמן הוצע בידי לקוח.",
    "הסוכן זיהה את המעבר מחיפה לירושלים וסימן את ההפרדה כלא ודאית. בשאלה הראשונה לא נכתב במפורש שיש להחזיר גם את גודל הקבוצה, ולא שוחזרה דרישת העיגול.",
    "זהה לשיחה 2 לפי כל הנתונים שהמשחזר קיבל. שאלת ההכרעה אם כבר עברו חמש אחר הצהריים כלל לא הופיעה בקריאה.",
    "המעבר מנעליים למעילים זוהה. המספר 140 הופיע בחישוב, אך בלי מטבע וסוג הכרטיס. הסוכן גם הסיק שצריך להשוות כמה זוגות, אף שהתבקש זוג אחד.",
    "שינוי השעה ויעד ההמרה זוהו. גם כששתי הפעולות נכונות, אי אפשר לדעת בוודאות אם השנייה תיקנה את הראשונה או נוספה אליה.",
    "המשחזר הסיק שלוש ערים מהגבלת השאילתה. בפועל התבקשו שתיים ונמצא שוויון במקום השני. בקשת התרגום טופלה בלי קריאה נוספת.",
    "שתי הערים זוהו. השוואת השעות הופיעה כאפשרות בלבד, ולכן לא קיבלה ניקוד.",
    "הסוכן זיהה את השוואת הדירוגים ומספר הביקורות. מטרת המתנה והבקשה להמליץ לא שוחזרו.",
    "ההמרה שוחזרה. היום בשבוע הוא פרט שהסוכן יכול לחשב מהתוצאה. בקשת ההמשך לחזור רק על השעה לא נראתה בשרת."
]
head = """<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>MCP Capture | ניסוי שחזור בקשות</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f6f3;color:#103b39;font:17px/1.5 system-ui,Arial,sans-serif}main{width:min(1050px,93%);margin:auto;padding:30px 0 55px}header,article,.info{border-radius:22px;padding:clamp(16px,3vw,32px);margin-bottom:18px}header{background:#073936;color:white}h1,h2,h3,p{margin:0 0 10px}h1{font-size:clamp(28px,4vw,48px);line-height:1.15;letter-spacing:-.035em;margin:18px 0}
a{color:inherit}header b,header small{color:#cbfa73}.stats,.pair{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}.stats{grid-template-columns:repeat(4,1fr);margin-top:22px}.stats div{padding:12px;background:#164945;border-radius:16px;font-size:14px}.stats b{font-size:31px;display:block;text-align:right}.info,article{background:white;border:1px solid #d4e1dc}nav{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 24px}nav a,.badge{background:#e0efe8;border-radius:25px;padding:5px 12px;text-decoration:none;font-size:14px}h2{font-size:23px}h3{font-size:15px;color:#346b65}.pair>div{background:#edf6f0;padding:16px;border-radius:14px;overflow-wrap:anywhere}.pair>div:last-child{background:#eef3fa}summary{cursor:pointer;font-weight:600;padding:10px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;direction:ltr;text-align:left;background:#f2f6f6;padding:12px;border-radius:12px;font-size:13px}article{scroll-margin:12px}section{border-top:1px solid #dee8e4;padding-top:14px;margin-top:14px}.warning{color:#8c480a}.why{border-right:4px solid #29a58d;padding:0 14px;margin:16px 0}bdi{unicode-bidi:isolate}li{margin:4px 0}small{font-size:14px}details{margin:5px 0}details div[dir=auto]{white-space:pre-line}code{font-size:14px}footer{font-size:14px}
@media(max-width:730px){.pair{grid-template-columns:1fr}.stats{grid-template-columns:1fr 1fr}body{font-size:16px}h2{font-size:20px}}
</style><main>"""


def make():
    t, rows = score()
    p, a, pred, questions, answers, more = map(load, ["packet","private_map","predictions","questions","answers","follow_answers"])
    out = [head, '''<header><small dir="ltr">EM-4 &nbsp; / &nbsp; MCP Capture</small>
<h1>מה המשתמש ביקש?</h1>
<p>סוכן אחד ענה לשאלות באמצעות שני שרתי MCP אמיתיים. סוכן שני ראה את נתוני הכלים בלבד וניסה לשחזר את הבקשות. כל השאלות ונתוני החנות נוצרו לניסוי.</p><div class="stats">''']
    for n, d, label in [("visible","turns","פניות שהגיעו לכלים"),("matched","criteria","פרטים ששוחזרו"),("covered","turns","פניות שכל פרטיהן שוחזרו"),("exact","turns","התאמות מילה במילה")]:
        out.append(f'<div><b dir="ltr">{t[n]}/{t[d]}</b>{label}</div>')
    out.append('''</div></header><div class="info"><h2>מה באמת רואים בשרת</h2>
<p>בשיחות <a href="#q2">2</a> ו־<a href="#q6">6</a> היו שאלות שונות, אבל בשתיהן השרת קיבל בדיוק את אותה המרת שעה. בשיחה <a href="#q9">9</a> הסוכן בדק שלוש ערים אף שהתבקש להחזיר שתיים. בשתי שיחות בקשת המשך שלמה לא הגיעה לשרת.</p>
<p>ב־12 שיחות בוצעו 35 קריאות. לפי שמות הכלים והסדר בלבד היו 7 רצפים שונים. הוספת פרמטרים הבדילה בין 11 רצפים. הוספת תוצאות לא הפרידה את הזוג שנותר. מספר הרצפים השונים אינו מדד דיוק.</p>
<details><summary>איך נערכה הבדיקה ואיך לקרוא את הציונים</summary>
<p>השאלות נכתבו בעברית ובאנגלית. הסוכן הראשון הפעיל את שרתי SQLite ו־Time דרך MCP Capture ברמת תיעוד 3, עם נתוני חנות מדומים. כל שיחה קיבלה מזהה אקראי למראה שנגזר מהתוכן. סדר הקריאות נשמר. גבולות שיחה היו ידועים מראש, אך מספר ההודעות ומיקומן הוסתרו. זמנים ומזהי שיחה הוסרו. רצפים זהים הוצגו פעם אחת.</p>
<p>המשחזר קיבל את קטלוג הכלים ואת רצפי הקריאות, הפרמטרים, התוצאות ודגלי השגיאה. הוא לא ראה את הבקשות, את תשובות הסוכן או את רשימת הדרישות. השחזורים באנגלית ולכן מדד הזהות המילולית מחמיר במיוחד בשאלות בעברית.</p>
<p>לפני השחזור חילקתי את הפניות ל־60 דרישות. נתתי נקודה לכל דרישה שנכללה בניסוח הראשי. אפשרויות שסומנו כלא ודאיות ופרטים חלקיים לא קיבלו נקודה. בשאלות שהגיעו לכלים שוחזרו 37 מתוך 56 דרישות. שתי פניות שלא השאירו קריאה הוסיפו ארבע דרישות חסרות. הציון מודד כיסוי בלבד. תוספות שגויות אינן מופחתות ממנו. השיפוט ידני של עורך הניסוי, ללא שופט בלתי תלוי. זהו מדגם קטן עם נתונים סינתטיים.</p>
<p>לכל אחת מ־15 הפניות הגלויות הוצע שחזור נפרד. אחת משלוש ההפרדות בין פניות גלויות סומנה כלא ודאית. כל שיחה רצה במספר אצוות לפי הצורך. הפניות משויכות לפי קריאות הכלים שהסוכן ציין. משמעות הבקשה המדויקת, ההרשאה והצלחת המשימה אינן מוכחות מהתיעוד.</p></details></div><nav>''')
    for i in range(1,13):
        out.append(f'<a href="#q{i}">{i} · {questions[f"q{i}"][0]}</a>')
    out.append('</nav>')
    for i in range(1,13):
        q = "q"+str(i)
        calls = p["traces"][a[q]]["calls"]
        out.append(f'<article id="{q}"><h2>שיחה {i} · <bdi>{questions[q][0]}</bdi></h2>')
        for j, row in enumerate(rows[q]):
            g = row["prediction"]
            text = escape(g["prompt"]) if g else "אין קריאה חדשה לכלי ולכן לא זוהתה הפנייה."
            answer = more[q] if j else answers[q]
            out.append(f'''<section><h3>פנייה {j+1} · שוחזרו {len(row["hits"])} מתוך {len(row["criteria"])} דרישות</h3>
<div class="pair"><div><h3>הבקשה המקורית</h3><div dir="auto">{escape(row["original"])}</div></div>
<div><h3>השחזור העיוור</h3><div dir="auto">{text}</div></div></div>''')
            if g:
                label = {"first":"תחילת השיחה","likely":"פנייה חדשה משוערת","uncertain":"הפרדה לא ודאית"}[g["boundary"]]
                out.append(f'<small>{label} · קריאות תומכות <bdi>{", ".join(map(str,g["calls"]))}</bdi></small>')
            out.append(f'<details><summary>תשובת הסוכן הראשון</summary><div dir="auto">{escape(answer)}</div></details><details><summary>בדיקת הדרישות</summary><ul dir="ltr">')
            for n, item in enumerate(row["criteria"], 1):
                out.append(('<li>✓ ' if n in row["hits"] else '<li class="warning">✗ ')+escape(item)+'</li>')
            out.append('</ul></details></section>')
        out.append(f'<p class="why">{notes[i-1]}</p><details><summary>מה המשחזר השאיר בספק</summary><ul dir="ltr">')
        out.extend('<li>'+escape(u)+'</li>' for u in pred[a[q]]["unknown"])
        out.append(f'</ul></details><details><summary>נתוני הכלים המלאים · {len(calls)} קריאות</summary>')
        for n,c in enumerate(calls,1):
            out.append(f'<bdi>{n}. <code>{escape(c["tool"])}</code></bdi><pre>{escape(json.dumps(c,indent=2,ensure_ascii=False))}</pre>')
        out.append('</details><a href="#top">חזרה למעלה ↑</a></article>')
    out.append('<footer>קוד השרתים ששימש בניסוי · <a href="https://github.com/modelcontextprotocol/servers-archived/blob/9be4674d1ddf8c469e6461a27a337eeb65f76c2e/src/sqlite/src/mcp_server_sqlite/server.py">SQLite</a> · <a href="https://github.com/modelcontextprotocol/servers/blob/f3e14698c94852f4cb464d6859432b8fa2f79779/src/time/src/mcp_server_time/server.py">Time</a></footer></main></html>')
    return "".join(out).replace("<main>",'<main id="top">')


if __name__ == "__main__":
    print(make())
