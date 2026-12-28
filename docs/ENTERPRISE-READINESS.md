# Enterprise Readiness

[Work queue](https://github.com/aviv27-dev/RainbowOMMA/milestone/1) · [עברית](#hebrew) · [Review process](../HANDOFF.md)

The first deliverable is an offline permission preview for one synthetic agent, a primary responder and a backup. It must explain who may decide, what is denied, and what happens when nobody answers. No real accounts, messages, installations or remote access are needed. Existing agents stay personal. Participation in a team never gives access to a personal agent, its profile or its history.

## Work order

ER numbers order this track only. Existing release priorities remain in force. Leads are proposed until confirmed in [#173](https://github.com/aviv27-dev/RainbowOMMA/issues/173). The other development session reviews each change. Local Rainbow runs reviewed Mac scenarios with disposable data.

| Step | Lead | Deliverable and exit condition |
| --- | --- | --- |
| [ER-01](https://github.com/aviv27-dev/RainbowOMMA/issues/181) | Codex | Map identity, scope, role, expiry and enforcement points. Specify whether a person may approve their own agent’s requests and who administers policy on an approver’s machine. [#147](https://github.com/aviv27-dev/RainbowOMMA/issues/147) demonstrates an allowed and a denied decision for each role. |
| [ER-02](https://github.com/aviv27-dev/RainbowOMMA/issues/182) | Claude Cloud | Demonstrate scope isolation and revocation under separate OS identities or VMs, including stale and offline policy. |
| [ER-03](https://github.com/aviv27-dev/RainbowOMMA/issues/183) | Codex | Simulate [#172](https://github.com/aviv27-dev/RainbowOMMA/issues/172) with a fake clock. Check eligibility, timeout, refusal and duplicate responses. Can run in parallel with ER-02 after ER-01. |
| [ER-04](https://github.com/aviv27-dev/RainbowOMMA/issues/184) | Codex | After both branches pass, restrict [#142](https://github.com/aviv27-dev/RainbowOMMA/issues/142) by viewer and distinguish delivery, decision, release and observed activity. Verify minimal audit records. |
| [ER-05](https://github.com/aviv27-dev/RainbowOMMA/issues/185) | Claude Cloud | Rehearse pause, cancellation, restart and recovery without repeating actions or disturbing another scope. |
| [ER-06](https://github.com/aviv27-dev/RainbowOMMA/issues/186) | Local Rainbow | Repeat the reviewed scenarios in an isolated lab. Codex and Claude Cloud assess the evidence independently. |
| [ER-07](https://github.com/aviv27-dev/RainbowOMMA/issues/187) | Codex | After the rehearsal and [#150](https://github.com/aviv27-dev/RainbowOMMA/issues/150), assess identity providers, managed devices, operating systems, adapters, resource limits and multi-device status. Discovery only. |

## Routing and escalation

1. Match an authoritative policy to the operation, resource and scope. Unknown or prohibited operations are denied. A role alone never overrides a prohibition. The agent cannot select a responder.
2. Notify the authorized employee. When the configured response interval elapses without a decision, notify the next eligible backup exactly once. Skip unavailable or revoked recipients. Escalation adds an eligible responder without granting new privileges. An earlier responder must still be eligible and use the current request revision.
3. Count one escalation per stage and record delivery retries separately. Retries never reset the clock. A confirmed permanent delivery failure advances immediately to the next eligible stage. A refusal closes the request and blocks equivalent requests across new IDs until the original refuser or an explicitly authorized policy superior lifts the block. Lifting it only permits a fresh request. An authenticated handoff pauses routing only until its own timeout. With no eligible route left or at the overall deadline, expire the request and keep the agent held.
4. Count distinct eligible people for a quorum. Commit the decision once, reject stale replies and recheck authority, policy and target before acting. A longer routing window never extends an action approval. Continue, elapsed time and observed activity cannot authorize a new action.

The simulation can begin before [#163](https://github.com/aviv27-dev/RainbowOMMA/issues/163). Execution requires the reviewed single-person flow and its safety checks first. Codex owns policy and eligibility. Claude Cloud owns the helper, timing, request verification and execution. Terminal checks are insufficient to establish human identity or provide OS isolation.

## Evidence and limits

Keep credentials, content, profiles, raw addresses and session data local. Scope queue visibility and audit access independently. Record only necessary event codes, opaque references, policy revisions and times. Define retention and deletion before collecting events. Share synthetic fixtures and aggregate results only.

Measure response delay, escalation, expiry, delivery failures and repeated actions. Any unauthorized action, duplicate execution or cross-scope disclosure stops the exercise. Record skipped checks and rollback evidence. A passing rehearsal does not authorize deployment. The panel remains local.

<a id="hebrew"></a>
## תוכנית עבודה בעברית

[רשימת המשימות](https://github.com/aviv27-dev/RainbowOMMA/milestone/1) מסודרת לפי שלבי עבודה. כל התרגילים מתבצעים עם נתונים מומצאים. סוכנים אישיים נשארים נפרדים מסוכני צוות, גם כאשר משתמש מצטרף לצוות. אין צירוף אוטומטי או שיתוף של פרופילים, הרשאות והיסטוריה.

| שלב | אחריות מוצעת | תנאי מעבר |
| --- | --- | --- |
| [01](https://github.com/aviv27-dev/RainbowOMMA/issues/181) | Codex | תצוגה מקדימה לשני תפקידים, כללים לאישור עצמי והפרדת ניהול המדיניות מסמכות האישור |
| [02](https://github.com/aviv27-dev/RainbowOMMA/issues/182) | Claude Cloud | הפרדה בין סביבות וביטול גישה גם כשהרשאה בוטלה בזמן המתנה |
| [03](https://github.com/aviv27-dev/RainbowOMMA/issues/183) | Codex | הדמיית הסלמה בשעון מדומה. אפשר להתקדם במקביל לשלב 02 אחרי שלב 01 |
| [04](https://github.com/aviv27-dev/RainbowOMMA/issues/184) | Codex | תור אישי למורשים בלבד ויומן אירועים מצומצם שמפריד בין מסירה, החלטה ופעילות |
| [05](https://github.com/aviv27-dev/RainbowOMMA/issues/185) | Claude Cloud | עצירת חירום והתאוששות בלי ביצוע כפול ובלי פגיעה בסביבה אחרת |
| [06](https://github.com/aviv27-dev/RainbowOMMA/issues/186) | Local Rainbow | בדיקה מבודדת של גרסה שנבדקה מראש ודיווח תוצאות מצרפיות בלבד |
| [07](https://github.com/aviv27-dev/RainbowOMMA/issues/187) | Codex | בחינת ניהול כמה תחנות, זהות ארגונית, תמיכה במערכות נוספות ומחברים. אין פתיחת גישה מרחוק |

**אם אין מענה בזמן**, הבקשה מופנית לעובד המוסמך הבא לפי המדיניות. תפקיד בכיר אינו מקנה סמכות אוטומטית. כל שלב מקבל חלון תגובה מוגדר ויש מועד פקיעה כולל. ניסיון מסירה חוזר אינו מאפס את הזמן. כשל מסירה סופי מקדם מיד לשלב הבא. סירוב מפורש חוסם גם בקשה חוזרת לאותה פעולה עד להסרת החסימה בידי המסרב או גורם בכיר שהוסמך לכך במפורש. הסרת החסימה מאפשרת רק הגשת בקשה חדשה. אם איש אינו עונה, הבקשה פוקעת והסוכן נשאר בהמתנה.

המערכת בודקת שוב את ההרשאה ואת היעד לפני פעולה. שינוי יעד מחייב אישור חדש. לחיצה על המשך אינה אישור. חריגה מהרשאה, חשיפת מידע בין סביבות או ביצוע כפול עוצרים את התרגיל. מעבר הבדיקות אינו אישור לפריסה.
