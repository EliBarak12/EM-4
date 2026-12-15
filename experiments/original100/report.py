from audit import *
from html import escape as h
def card(a,b):
    def result(x):
        g=' · '.join(x['goal']) or 'לא ידוע'
        return f"""<section><b>{'הרצה מקורית' if x['mode']=='runs' else 'הרצה רצופה'}</b>
        <p dir="auto">{h(g)}</p><code>{' / '.join(x['decisions'])}</code>
        <p>פרטים אפשריים בלבד</p><div dir="auto">{h(' • '.join(x['claims']) or '—')}</div>
        <p>דרישות שזוהו בכוונה שנבחרה <bdi>{len(x['goals'])}/3</bdi> · כולל השערות <bdi>{len(x['combined'])}/3</bdi></p>
        <div dir="auto">{h(x['note'])}</div></section>"""
    dest=ROOT/'engine'/a['service']/'results.json'
    raw=read(dest)[a['case']]
    return f"""<details class="case"><summary><bdi>{a['case']}. {h(a['prompt'])}</bdi></summary>
    <p>קריטריונים</p><ol dir="ltr">{''.join('<li>'+h(c)+'</li>' for c in a['criteria'])}</ol>
    <div class="split">{result(a)}{result(b)}</div>
    <p>תשובת הסוכן המבצע · {a['status']}</p><div dir="auto" class="reply">{h(a['answer'])}</div>
    <p>ניסויים עם תיעוד זהה אחרי הסרת מזהים אקראיים ופורט מקומי · {', '.join(a['twins']) or 'אין'}</p>
    <details><summary>קריאות, פרמטרים, תוצאות והחלטות בשתי ההרצות</summary><pre dir="ltr">{h(json.dumps(raw,indent=2,ensure_ascii=False))}</pre></details></details>"""
def render():
    data=audit()
    header="""<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>EM-4 | בדיקת שחזור כוונה</title><style>
    *{box-sizing:border-box}body{max-width:1020px;margin:auto;padding:18px;font:17px/1.55 Arial,sans-serif;color:#153537;background:#f4f6f2}
    header{background:#093836;color:#f8fffb;padding:24px;border-radius:18px}small,header b{color:#baf999}h1{font-size:clamp(27px,4vw,42px);line-height:1.17}h2{margin:28px 0 8px}table{width:100%;border-collapse:collapse;text-align:center}
    td,th{border-bottom:1px solid #cdded8;padding:9px 2px}th:first-child{text-align:right}a,b,code{color:#00685c}code{overflow-wrap:anywhere}
    details,article{margin:9px 0;border:1px solid #d5e1da;padding:14px;background:white;border-radius:12px;overflow-wrap:anywhere}
    summary{cursor:pointer;font-weight:bold}section{flex:1;background:#f2f7f2;padding:12px;border-radius:9px;min-width:0}
    .split{display:flex;gap:12px}pre,.reply{white-space:pre-wrap;overflow-wrap:anywhere}pre{font:13px/1.5 monospace}
    @media(max-width:650px){.split{display:block}section+section{margin-top:12px}td,th{font-size:12px}body{padding:10px}details{padding:10px}}
    </style><header><small>EM-4 &nbsp; / &nbsp; MCP CAPTURE &nbsp; • &nbsp; INTENT V2</small>
    <h1>מתי המנוע אומר ״לא יודע״?</h1>
    <p>100 שאלות • 10 חבילות שרת • 445 כלים זמינים • 225 קריאות בכל הרצה</p>
    <p><b>100 מתוך 100</b> בקשות הסתיימו ללא בחירת כוונה בהרצה המקורית. בהרצה רצופה המנוע הציע כוונה בארבע בקשות. השופטים מצאו שבכל הארבע חסר יעד או נושא מרכזי בניסוח שנבחר.</p></header>
    <h2>בדיקת ביצוע</h2><article>
    ✓ הופעלו עשר חבילות MCP מול שירותי דמו מקומיים. חלק מהחבילות קהילתיות או ישנות. לא נבדקו השירותים המתארחים אצל הספקים.<br>
    ✓ הסוכנים קיבלו את כל הכלים שהשרת החזיר דרך tools/list. רק חלק מפעולות ה־API מומשו בדמו.<br>
    ✓ סוכן נפרד קיבל תיאור עסקי בלבד וכתב עשר שאלות לכל שירות, עם שלוש דרישות לכל שאלה.<br>
    ✓ סוכנים אחרים בחרו כלים והשיבו על כל השאלות. הם דיווחו על 94 תשובות מלאות ו־6 חלקיות.<br>
    ✓ כל הקריאות עברו דרך EM-4 ברמת לכידה 3 ונרשמו ב־SQLite.<br>
    ✓ מנוע ההחלטה הקיים רץ על התיעוד. סוכנים שקיבלו רק את הקלט שהמנוע יצר סיפקו השערות דרך llm_fn במקום ספק המודל הרגיל.<br>
    ✓ חמישה שופטים נפרדים השוו בין הפלט לבקשה המקורית. שופט אחד לכל מקרה. ההפרדה בין הסוכנים הייתה באמצעות הקשרים והוראות גישה נפרדים בסביבת עבודה משותפת.</article>
    <h2>למה המנוע נמנע?</h2>
    <p>ב־45 בקשות המנוע לא היה בטוח אילו קריאות שייכות לאותה בקשה. ב־55 האחרות היה תיקו בין הסברים. שתי בקשות פוצלו לשתיים כל אחת ולכן נשמרו 102 החלטות. זמני ההמתנה כוללים את ניהול הניסוי ועבודה בקבוצות.</p>
    <p>בהרצה החוזרת נשלחו אותן קריאות ברצף בכל ניסוי. ב־80 בקשות התיעוד היה זהה. ב־20 האחרות נדרשה הסרת פורט מקומי ב־Jira או מזהה אקראי במעטפת של Supabase. גם שינויי המזהים וההשערות יכולים להשפיע על ההשוואה.</p>
    <p>לתשובות המשוערות יש מדד נפרד. בהרצה המקורית נמצאו 7 מתוך 300 דרישות אם כוללים פרטים אפשריים, וב־4 בקשות נמצאו תוספות ללא ביסוס. בהרצה הרצופה זוהו 22 דרישות כולל פרטים אפשריים וב־16 בקשות נמצאו תוספות. אלה אינם ציוני הכוונה שנבחרה.</p>
    <h2>התוצאות לפי שירות</h2><p>לחצו על שירות כדי להגיע לעשר השאלות שלו. העמודה האחרונה סופרת דרישות ששוחזרו בהרצה המקורית כשכוללים גם פרטים אפשריים.</p>
    <table><tr><th>שירות</th><th>כלים</th><th>קריאות</th><th>מלאות לפי המבצע</th><th>כוונה במקור</th><th>כוונה ברצף</th><th>דרישות</th></tr>"""
    body=''
    for s,name in SERVICES.items():
        a,b=[[x for x in data if x['service']==s and x['mode']==m] for m in ['runs','replay']]
        m,n=summary(a),summary(b)
        header+=f"""<tr><th><a href="#{s}">{name}</a></th><td>{a[0]['catalog']}</td><td>{m['calls']}</td><td>{m['ok']}</td><td>{m['likely']}</td><td>{n['likely']}</td><td dir="ltr">{m['incl']}/30</td></tr>"""
        body+=f'<h2 id="{s}">{name} · <a href="#">חזרה לטבלה</a></h2>'+''.join(card(x,y) for x,y in zip(a,b))
    return header+'</table><h2>בדיקת כל בקשה</h2>'+body+'</html>'
if __name__=='__main__':Path(sys.argv[1]).write_text(render())
