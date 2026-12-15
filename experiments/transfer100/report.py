"""Standalone Hebrew report, including all graded cases and the captured evidence."""
import json
import sys
from pathlib import Path
from html import escape as esc
from study import rows, summary, SERVICES


def show_call(call):
    result = call['result']['content'][0]['text']
    try:
        result = json.loads(result)
    except ValueError:
        pass
    value = dict(input=call['arguments'], output=result, error=call['error'])
    return '<details><summary dir="ltr">'+esc(call['tool'])+'</summary><pre dir="ltr">'+esc(
        json.dumps(value, indent=2, ensure_ascii=False))+'</pre></details>'


def example(r):
    score = r['score']
    flags = ['write' if r['write'] else 'read', str(score)]
    if r['clean']:
        flags.append('clean')
    if r['extra']:
        flags.append('extra')
    if r['twins']:
        flags.append('twin')
    checks = ''.join(f'<li class="{"ok" if hit else "miss"}">{"✓" if hit else "×"} {esc(c)}</li>'
                     for hit,c in zip(r['recovered'],r['criteria']))
    warning = ('<p class="miss">דרישה שנוספה בשחזור</p><p dir="auto">'+esc(r['extra'])+'</p>') if r['extra'] else ''
    twin = f'<p class="mark">אותן קריאות ותוצאות בדיוק כמו בניסוי {r["twins"][0]} באותו שירות</p>' if r['twins'] else ''
    evidence = ''.join(show_call(c) for c in r['calls'])
    return f"""
    <details class="case" data-s="{r['service']}" data-k="{' '.join(flags)}">
    <summary><b dir="ltr">{r['service']} · {r['number']:02}</b>
    <span dir="auto">{esc(r['prompt'])}</span>
    <strong dir="ltr" class="{'ok' if r['clean'] else 'miss' if r['extra'] else ''}">{score}/3{' +' if r['extra'] else ''}</strong></summary>
    <div class="inside">{twin}<div class="pair"><section><label>מה הסוכן שחזר</label>
    <p dir="auto">{esc(r['paraphrase'])}</p>{warning}<label>מה נשאר לא ידוע לפי הסוכן</label>
    <p dir="auto">{esc(' '.join(r['unknown']))}</p></section>
    <section><label>שלוש הדרישות שנבדקו</label><ul dir="ltr">{checks}</ul>
    <label>תשובת הסוכן שביצע את המשימה</label><p dir="auto">{esc(r['answer'])}</p></section></div>
    <details><summary>{len(r['calls'])} קריאות לכלים · {'כולל שינוי' if r['write'] else 'קריאה בלבד'} · <bdi>{r['key']}</bdi></summary>
    {evidence}</details></div></details>"""


def report(data):
    all_stats = summary(data)
    ranking = []
    for name in SERVICES.values():
        group = [r for r in data if r['service']==name]
        m = summary(group)
        ranking.append((m['hits'],f"""<tr><th dir="ltr">{name}</th>
        <td><div class="bar"><i style="width:{100*m['hits']/30:.2f}%"></i></div><bdi>{m['hits']}/30</bdi></td>
        <td>{m['full']}</td><td>{m['clean']}</td><td>{m['extras']}</td><td>{m['calls']}</td></tr>"""))
    table = ''.join(html for _,html in sorted(ranking,reverse=True))
    opts = ''.join(f'<option>{x}</option>' for x in SERVICES.values())
    cards = ''.join(example(r) for r in data)
    return '''<!DOCTYPE html><html lang="he" dir="rtl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>EM-4 · שחזור כוונה ב־100 ניסויים</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f5ef;color:#102d2a;font:17px/1.55 Arial,sans-serif}
main,header>div{max-width:1040px;margin:auto;padding:24px}header{background:#092e2c;color:#f8faf2}
header p{color:#c0d7d3;max-width:720px}header small{color:#c7ff84;letter-spacing:2px;font-weight:bold}
h1{font-size:clamp(32px,5vw,56px);line-height:1.12;letter-spacing:-1px;margin:24px 0 10px}h2{font-size:26px;margin:28px 0 10px}
.stats,.pair,.filters{display:flex;gap:18px;flex-wrap:wrap}.stats{border-top:1px solid #396360;padding:18px 0}
.stats>div{flex:1;min-width:116px}.stats b{display:block;font-size:clamp(29px,4.5vw,48px);line-height:1.25;color:#c7ff84}
.stats span,label{font-size:14px}.pair>section{flex:1;min-width:240px;overflow-wrap:anywhere}
article,.case,table{background:white;border:1px solid #dce4dc;border-radius:12px}article{padding:16px 20px;margin:16px 0}
a,label,.ok{color:#076653}label{font-weight:bold}.miss{color:#a73c20}.mark{background:#f1f9d5;padding:8px}
table{width:100%;border-spacing:0;font-variant-numeric:tabular-nums}th,td{padding:8px;text-align:center;border-bottom:1px solid #e5ebe3}
th:first-child{text-align:right}thead{font-size:14px}.bar{width:55%;display:inline-block;background:#edf4ee;margin-left:10px;border-radius:6px;overflow:hidden}
i{display:block;background:#118376;height:10px;border-radius:6px}td:nth-child(2){width:34%}
summary{cursor:pointer;padding:11px;overflow-wrap:anywhere}.case{margin:10px 0}.case>summary{display:grid;grid-template-columns:155px auto 48px;align-items:center;gap:14px;padding:16px}
.case>summary b{color:#096855;font-size:15px}.case>summary b:before{content:"+ ";color:#688781}.case[open]>summary b:before{content:"− "}
.case[open]>summary{background:#e4f0e9}.inside{padding:16px}.inside details{border-top:1px solid #c9d9d1}
ul{list-style:none;padding:0}pre{font:13px/1.5 monospace;background:#0c3432;color:white;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere}
.filters{gap:7px;position:sticky;top:0;padding:12px 0;background:#f3f5ef}select,input{font:inherit;background:white;border:1px solid #a5beb9;border-radius:7px;padding:9px;min-width:0;flex:1}
@media(max-width:640px){main,header>div{padding:15px}body{font-size:16px}th,td{padding:7px 2px;font-size:12px}.bar{display:none}td:nth-child(2){width:auto}
.stats>div{min-width:42%}.case>summary{grid-template-columns:auto 40px;gap:4px}.case>summary span{grid-row:2;grid-column:1/3}
.filters input{flex-basis:100%}select{font-size:14px}.inside{padding:12px}.pair{gap:6px}}
</style><header><div><small dir="ltr">EM-4 &nbsp; / &nbsp; MCP CAPTURE &nbsp; · &nbsp; 10 × 10</small>
<h1>מה אפשר לשחזר מקריאות לכלים?</h1>
<p>סוכן אחד ביצע בקשות על נתוני דמו. סוכן אחר ראה את הכלים, הפרמטרים והתוצאות לאחר הסתרת מידע, וניסה לשחזר את הבקשה. מדדנו משמעות. הניסוח המקורי לא נדרש.</p>
''' + f"""<div class="stats"><div><b dir="ltr">{all_stats['hits']}/300</b><span>דרישות שזוהו</span></div>
<div><b>{all_stats['full']}</b><span>בקשות עם כל שלוש הדרישות</span></div>
<div><b>{all_stats['clean']}</b><span>מתוכן ללא תוספת שגויה</span></div>
<div><b>{all_stats['extras']}</b><span>בקשות שכללו תוספת שגויה</span></div></div></div></header>
<main><h2>עשר בקשות לכל שירות</h2>
<table><thead><tr><th>שירות</th><th>דרישות</th><th>כל ה־3</th><th>מלא ונקי</th><th>עם תוספת</th><th>קריאות</th></tr></thead><tbody>{table}</tbody></table>
<article><b>האם אפשר לזהות מה ביקשו לעשות עם המידע?</b>
<p>ב־Jira וב־Linear שאלנו מי אחראי למשימה ומתי היא אמורה להסתיים. ב־Jira השדות הופיעו בשאילתה ושניהם שוחזרו. ב־Linear נשלח רק מזהה והמשחזר הסתפק באיתור המשימה. בשני השירותים התאריך בתוצאה סווג בטעות כמספר טלפון.</p>
<p>ב־Notion אותן קריאות בדיוק שימשו לספירת דפים שמזכירים תוכנית גשם ולמציאת הסדנה שמתחילה ראשונה. אפשר לזהות אילו דפים נבדקו. אי אפשר להכריע בין השאלות על סמך התיעוד הזה בלבד.</p>
<p>מבין 22 בקשות ששינו נתונים, 12 שוחזרו במלואן בלי להוסיף דרישה. מבין 78 בקשות קריאה, 10 עמדו באותו מבחן. סוגי המשימות שונים ולכן הפער אינו מוכיח השפעה סיבתית.</p></article>
<details><summary>שיטת הניסוי, מקורות ומגבלות</summary>
<p>השתמשנו בעשרה שירותים שהופיעו גם ב־<a href="https://mcpmanager.ai/blog/mcp-adoption-statistics/">דירוג החיפושים מאוקטובר 2025</a> וגם ב־<a href="https://github.com/OpenRouterTeam/tool-bench/tree/285b5896e3487b0e052bda1b606e0ae1863bc4a8">OpenRouter tool-bench</a>. חיברנו את Jira ו־Atlassian ובחרנו ב־CloudWatch עבור AWS. המדד משקף חיפושים היסטוריים. אין כאן דירוג לפי משתמשים פעילים.</p>
<p>מימשנו עשרה שרתי MCP מקומיים עם נתונים סינתטיים ו־56 הגדרות כלים מהמאגר. הפעלנו את הלקוח ואת מנגנון הלכידה של EM-4. לא התחברנו לשרתי הספקים. כל אחת מ־243 הקריאות שוחזרה בסביבה נקייה. לא היו שגיאות MCP.</p>
<p>חמישה סוכנים יצרו את הדוגמאות ואת הקריטריונים וביצעו את הבקשות. חמישה סוכנים בהקשרים נפרדים קיבלו 95 רצפים ייחודיים ללא השאלות והתשובות. חמישה זוגות זהים קיבלו שחזור משותף. כל בקשה נוקדה בנפרד. סוכן שיפוט אחד השווה את המשמעות לשלוש דרישות בכל בקשה. השערות שצוינו כחוסר ודאות לא קיבלו ניקוד.</p>
<p>הציון רגיש לאופן שבו הוגדרו הדרישות. ב־Stripe כל השאלות ציינו את סביבת הבדיקה Beacon, והמשחזר השמיט אותה. גם זיהוי נכון של הלקוח לבדו לא קיבל נקודה על דרישה שכללה את שניהם. עשרה מקרים לכל שירות הם מדגם קטן, והסוכנים הכירו את נתוני הדמו כשחיברו את השאלות. לא נמדדה הצלחת משתמשים אמיתיים או היכולת לשחזר שיחה מרובת הודעות.</p></details>
<h2>כל 100 הניסויים</h2>
<p>פתחו בקשה כדי לראות מה שוחזר ומה נשאר לא ידוע. סימן פלוס ליד הציון מציין דרישה נוספת שהמשתמש לא ביקש.</p>
<div class="filters"><select aria-label="שירות" id="svc"><option value="">כל השירותים</option>{opts}</select>
<select aria-label="סוג תוצאה" id="kind"><option value="">כל התוצאות</option><option value="clean">מלא ונקי</option><option value="extra">תוספת שגויה</option>
<option value="twin">רצפים זהים</option><option value="write">שינוי נתונים</option><option value="read">קריאה בלבד</option>
<option value="0">אפס דרישות</option><option value="1">דרישה אחת</option><option value="2">שתי דרישות</option><option value="3">כל הדרישות</option></select>
<input id="query" type="search" placeholder="חיפוש בבקשה ובשחזור" aria-label="חיפוש"></div>
<output id="count">100 / 100</output>{cards}</main>""" + '''
<script>
const byId=id=>document.getElementById(id), cases=[...document.querySelectorAll('.case')];
function filter(){
 let shown=0;
 for(const el of cases){
 const q=byId('query').value.trim().toLowerCase(),s=byId('svc').value,k=byId('kind').value;
 const text=el.querySelector('summary span').textContent+' '+el.querySelector('section p').textContent;
 el.hidden=!!((s&&s!==el.dataset.s)||(k&&!el.dataset.k.split(' ').includes(k))||!text.toLowerCase().includes(q));
 if(!el.hidden)shown++;
 }
 byId('count').textContent=shown+' / 100';
}
document.querySelector('.filters').addEventListener('input',filter);
</script></html>'''


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(report(list(rows())),encoding='utf8')
