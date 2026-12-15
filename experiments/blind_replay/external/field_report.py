"""Render the archived comparison to a self-contained report."""
from html import escape
import json
import sys
from results import DATA, HERE, NAMES, by_server, evaluate, summarize, Counter
sys.path.insert(0,str(HERE.parent/"paired"))
from render import HEAD, block, listing
from execute import PINS
from low import low_score

SOURCES={
    "crm":("crm","שרת דמו של Greyfield עם חברות, אנשי קשר ועסקאות בדויים."),
    "erp":("erp","שרת קהילתי של Antoni Romera במצב דמו עם חשבוניות, לקוחות ומוצרים."),
    "water":("water","מחבר קהילתי ל־AVEVA Connect במצב דמו של ספק מים בדיוני. גרסה תואמת ל־SDK מסדרה 1."),
    "sentry":("arc","שרת ייחוס של MCP שכבר הועבר לארכיון. שכבת HTTP מקומית שלנו החזירה שלוש תקלות מדומות."),
    "metabase":("forest","הדמיה של Forest Admin עם נתוני דוחות והתראות. השתמשנו במתאם מקומי לתקשורת."),
    "intercom":("forest","הדמיה של Forest Admin עם כרטיסי תמיכה שהוזנו מקומית. כל שיחה מבודדת. פעולות כתיבה נשארו בהדמיה.")
}


def pair(a,b):
    return f'<bdi>{a} / {b}</bdi>'


def make():
    clusters,cases=evaluate(DATA)
    summary=summarize(clusters)
    a,b=summary["totals"].values()
    small,low=low_score(cases)
    sub=by_server(cases)
    out=[HEAD.replace("שחזור בקשות מתוך קריאות לכלים","בדיקת העברה לשישה שרתי MCP").replace(
        '</style>','''.gridbox{overflow-x:auto}.measure{width:100%;border-collapse:collapse} .measure td,.measure th{border-color:#d2e3dd;padding:10px 6px}.measure td:nth-child(3){color:#07574f} .measure th{font-size:14px}
        .strong{font-size:clamp(32px,5vw,56px);font-weight:750;color:#c9f881} .small{font-size:14px}.bar{height:6px;background:#d4e4e2;border-radius:6px}.bar div{height:100%;border-radius:6px;background:#078171}.three{grid-template-columns:repeat(3,minmax(0,1fr))}.three .arm:last-child{background:#fbf2df}
        @media(max-width:780px){.three{grid-template-columns:1fr}.measure td,.measure th{font-size:13px}} </style>'''),
        '''<header><small dir="ltr">EM-4 &nbsp; / &nbsp; MCP CAPTURE &nbsp; / &nbsp; 14 DEC 2026</small>
<h1>כמה מהבקשה מגיע לשרת?</h1><div class="strong" dir="ltr" style="text-align:right">57 / 111</div>
<p>דרישות ששוחזרו בשיטה החדשה מתוך כל הדרישות שהוגדרו מראש. ב־24 שאלות הפתיחה לא היה שחזור מלא אפילו פעם אחת. שלוש משש שאלות ההמשך שוחזרו במלואן.</p>
<p>שישה יעדי MCP חיצוניים · 22 כלים זמינים · 39 קריאות · 30 פניות סינתטיות · ללא חיבור לנתוני לקוחות</p></header>
<div class="method"><h2>איך השיטות עמדו במבחן</h2>
<div class="gridbox"><table class="measure"><tr><th>מדד</th><th>קודמת<br>L3</th><th>חדשה<br>L3</th><th>חדשה<br>L1</th></tr>''']
    for title,key,den in [("דרישות ששוחזרו","recovered","details"),("פניות עם כיסוי מלא","complete","turns"),
                          ("דרישות שגויות שנוספו","extra",None),("שחזור נפרד לפנייה גלויה","aligned","visible")]:
        out.append('<tr><td>'+title+'</td>')
        for t in (a,b,small):
            val=pair(t.get(key,0),t[den]) if den else str(t.get(key,0))
            out.append('<td>'+val+'</td>')
        out.append('</tr>')
    diff,lo,hi=summary['delta_and_95pct']['overall_pp']
    out.append(f'''</table></div><p class="small">בשתי העמודות הראשונות הסוכן קיבל קטלוג כלים, שמות, פרמטרים, שגיאות ותוצאות שעברו סינון. העמודה השלישית היא בדיקת המשך נפרדת ברמת התיעוד הרגילה, עם פרמטרים מוסתרים חלקית וללא תוצאות. השיפוט שלה נעשה לאחר חשיפת שתי השיטות.</p>
<p>השינוי בכיסוי הכללי הוא <bdi>{diff:+.1f}</bdi> נקודות אחוז. רווח סמך משוער של 95% מדגימה חוזרת של שיחות עם אותם נתונים נע בין <bdi>{lo:+.1f}</bdi> ל־<bdi>{hi:+.1f}</bdi> נקודות. תנאי ההצלחה כלל גם הימנעות מעלייה במספר התוספות השגויות. התנאי לא התקיים.</p>
<p>רק ל־56 דרישות מתוך 111 מצאתי סימן ישיר בקריאות. השיטה החדשה זיהתה 55 מהן ועוד שתיים שלא סימנתי מראש. דרישה לשדה מסוים לא נחשבה גלויה רק מפני שהכלי מחזיר אותו תמיד.</p></div>
<div class="method"><h2>התוצאות לפי שרת</h2>
<div class="gridbox"><table class="measure"><tr><th>שרת</th><th>קריאות</th><th>דרישות ששוחזרו ב־L3</th><th>אחוז כיסוי</th><th>תוספות שגויות</th></tr>''')
    for k,(first,t) in sub.items():
        pct=100*t['recovered']/t['details']
        out.append(f'<tr><td><a href="#{k}">{NAMES[k]}</a></td><td>{t["calls"]}</td><td>{pair(t["recovered"],t["details"])}</td><td>{pct:.1f}%<div class="bar"><div style="width:{pct:.1f}%"></div></div></td><td>{t["extra"]}</td></tr>')
    out.append('''</table></div><p class="small">ארבע שיחות לכל יעד. שני היעדים האחרונים הם הדמיות של Forest Admin. התוצאות אינן דירוג של המוצרים.</p>
<h3>מה נשאר מחוץ לקריאה</h3>
<p>בשיחות <a href="#q7">7</a> ו־<a href="#q8">8</a> השרת ראה בדיוק אותה קריאה על לקוח 1. בקשה אחת הייתה על כתובת חיוב, והשנייה על מדינה וסוג לקוח. גם בשיחות <a href="#q13">13</a> ו־<a href="#q14">14</a> שאלה על מספר הופעות תקלה ושאלה על מקור התקלה יצרו תיעוד זהה.</p>
<p>בשיחה <a href="#q6">6</a> המשתמש רצה לדעת אם המלאי יספיק ל־150 יחידות. לשרת הגיע שם המוצר בלבד. הסוכן ביצע את החיסור אצלו. בשיחה <a href="#q21">21</a> תוכן הפנייה עצמו הועבר לכלי יצירת הכרטיס.</p>
<details><summary>שיטת הבדיקה ומגבלותיה</summary><p>סוכן ביצוע קיבל שאלות בעברית ובאנגלית. שני סוכני שחזור נפרדים קיבלו את אותו קובץ נתונים עם ההנחיות מהניסוי הקודם, ללא שאלות, תשובות הסוכן, מספרי הפניות או גבולות בתוך שיחה. גבולות השיחות היו ידועים. עקבות זהות הוצגו פעם אחת. הפרדת ההקשר התבססה על הנחיות בסביבת עבודה משותפת.</p>
<p>הגדרתי את הדרישות וסימנתי את הסימנים בקריאות לפני קריאת השחזורים. נתתי ניקוד ידני בסדר אקראי לכל שיחה עם תוויות מוסתרות. רק הניסוח הראשי נספר. אפשרויות מסויגות לא קיבלו נקודות. שגיאות נספרו בנפרד. המדגם קטן, ושופט יחיד שגם כתב את השאלות בדק אותו. רווחי הסמך מבוססים על 10,000 דגימות מזווגות של 22 קבוצות עם איחוד שיחות זהות. הם לא משקפים שונות בין הרצות ושופטים.</p>
<p>המספרים מתארים את סוכני השחזור הניסיוניים. מנגנון ההחלטה הרגיל של EM-4 נמנע מייחוס מטרה על סמך קריאה בודדת. ל־22 מתוך 29 הפניות שהגיעו לשרת הייתה קריאה אחת בלבד. הודעה נוספת לא כללה שום קריאה. זו מגבלת כיסוי נפרדת.</p>
<p>בהרצה נוספת כל 39 הקריאות התאימו. בשש תוצאות השתנו רק זמני יצירה ועדכון. הסינון של EM-4 פירש גם תאריכי חשבוניות וחותמות זמן מספריות כטלפונים. בחלק מהתוצאות השינוי שיבש את ה־JSON הפנימי. ההשוואה נשמרה כפי שנראתה למשחזרים. אין להסיק מהדוגמאות על פרטיות הנתונים בשירותים פעילים.</p></details>
<details><summary>מקור הקוד והגרסאות</summary>''')
    for server,(name,note) in SOURCES.items():
        repo,sha=PINS[name]
        out.append(f'<p><a href="https://github.com/{repo}/tree/{sha}"><bdi>{NAMES[server]} · {sha[:8]}</bdi></a> — {note}</p>')
    out.append('</details></div><nav>')
    for k in sub:
        out.append(f'<a href="#{k}">{NAMES[k]}</a>')
    out.append('</nav>')
    for name,(repo,desc) in SOURCES.items():
        out.append(f'<div class="method" id="{name}"><h2>{NAMES[name]}</h2><p>{desc}</p><nav>')
        local={q:c for q,c in cases.items() if c["view"]["server"]==name}
        for q in local:
            out.append(f'<a href="#{q}">שיחה {q[1:]}</a>')
        out.append('</nav></div>')
        for q,c in local.items():
            out.append(f'<article id="{q}"><h2>שיחה {q[1:]} · <bdi>{NAMES[name]}</bdi></h2>')
            for i,(question,indices) in enumerate(zip(c["original"],c["scopes"]),1):
                where="קריאות "+", ".join(map(str,indices)) if indices else "ללא קריאה לכלי"
                out.append(f'<section><small>פנייה {i} · <bdi>{where}</bdi></small>'+block(question)+'</section>')
            out.append('<div class="pair three">')
            arms=c["arms"]+[low[q]]
            for title,arm in zip(("קודמת · L3","חדשה · L3","חדשה · L1"),arms):
                t=arm["totals"]
                out.append(f'<div class="arm"><h3>{title} · {pair(t["recovered"],t["details"])}</h3>')
                for req in arm["guess"]["requests"]:
                    tag={"first":"תחילת שיחה","likely":"המשך משוער","uncertain":"הפרדה בספק"}[req["boundary"]]
                    out.append(block(req["prompt"] or "לא ידוע")+f'<small>{tag} · <bdi>{escape(str(req["calls"]))}</bdi></small><br>')
                if arm["grade"]["extra"]:
                    out.append('<div class="wrong">תוספות שלא התבקשו'+listing(arm["grade"]["extra"])+'</div>')
                out.append('<details><summary>מה נשאר בספק</summary>'+listing(arm["guess"]["unknown"])+'</details></div>')
            out.append('</div><details><summary>ניקוד לפי דרישה</summary><p class="small">סדר העמודות משמאל לימין הוא סימן בקריאות, שיטה קודמת, שיטה חדשה, שיטה חדשה ללא תוצאות. הסימון ✓ מציין התאמה.</p>')
            for i,criteria in enumerate(c["criteria"]):
                marks=[c["support"][i]]+[a["grade"]["hits"][i] for a in arms]
                out.append(f'<b>פנייה {i+1}</b>')
                out.append(listing(['  |  '.join('✓' if n in hits else '–' for hits in marks)+'   '+label for n,label in enumerate(criteria,1)]))
            out.append('</details><details><summary>מה הסוכן הראשון ענה</summary>')
            for answer in c["answers"]:
                out.append(block(answer)+'<hr>')
            out.append('</details>')
            for view,title in ((c["view"],"קריאות ותוצאות ברמה 3"),(low[q]["view"],"הנתונים בברירת המחדל")):
                out.append(f'<details><summary>{title}</summary>')
                for i,call in enumerate(view["calls"],1):
                    out.append(f'<bdi>{i}. {escape(call["tool"])}</bdi><pre>{escape(json.dumps(call,indent=2,ensure_ascii=False))}</pre>')
                out.append('</details>')
            out.append('<a href="#top">חזרה לתוצאות</a></article>')
    out.append('</main></html>')
    return ''.join(out)


if __name__=="__main__":
    print(make())
