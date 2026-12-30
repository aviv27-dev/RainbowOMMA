# Agent identity and permission preview

[עברית](#hebrew) · [ER-01](https://github.com/aviv27-dev/RainbowOMMA/issues/181) · [Role previews](https://github.com/aviv27-dev/RainbowOMMA/issues/147)

Use this offline model to ask whether a hypothetical employee may respond to one request at a given time. A positive answer is eligibility only. The demo has no approval button, delivery channel or executor. It reads only repository code, translations and its HTML template. It never imports an installation, lists personal agents, edits policy or stores responses.

From the repository root, generate either standalone page and open it locally.

```sh
python3 -I tools/permission_preview.py en > preview-en.html
python3 -I tools/permission_preview.py he > preview-he.html
```

Try **Bravo → Authorized backup → Dismiss a test dialog**. At minute 0 only the primary responder is eligible. At minute 5 the backup joins. At minute 12 that backup loses its grant, while the primary can still respond. At minute 15 the request expires. Switch to Charlie to see an independent grant that lasts through minute 12. These are sample intervals, not production settings. Permanent delivery failure advances the stage immediately. Retries do not extend the deadline.

## Identity contract

| Record | Required fields and source | Effect |
| --- | --- | --- |
| Agent enrollment | Stable agent ID, explicit scope ID, accountable owner, resource, allowed operations, expiry, policy revision. Issued by a separate administrator. | Unenrolled agents stay personal. There is no automatic transfer of an agent, profile or history. |
| Human grant | Authenticated subject, primary or backup role, exact scope, resource, operation, expiry and revision | A matching role in another scope confers no rights. A missing, conflicting, revoked or expired grant fails closed. |
| Request | Helper-owned request ID, agent ID, target generation, operation, current revision, routing stage, deadline and refusal state | The requester cannot choose a responder. Bind the decision to one action and consume it once. The preview models only eligibility. |
| Policy | Current revision, administrator identity, prohibited operations, scope assignments and timing | A stale policy blocks action. Changes require an independently controlled administrator. |

Alpha represents a personal agent and is absent from the selector. Bravo belongs to Team A and Charlie to Enterprise B. Neither organization has access to the other. Scope identifiers are independent. A larger scope does not inherit smaller scopes. The accountable owner is responsible for the agent but cannot approve its requests in this organizational model. The single-person experiment in #163 remains separate.

## Permissions and enforcement points

| Permission | Preview rule | Required enforcement before live use |
| --- | --- | --- |
| Discover agents or requests | Synthetic selector only. Unknown and unrelated subjects receive a generic denial. | Filter on the server before sending rows, counts or history (#184). Never send approver lists to an agent. |
| Request help | Only dismissing a synthetic test dialog is modeled. Sending a message is denied to both roles. | The local owner validates the agent, operation and resource. Global prohibitions always win. |
| Respond | Both primary and backup need independent grants. No self-approval. Backup waits for escalation. | Authenticate the person separately, check current policy, target and role at response and immediately before execution (#163, #172). |
| Escalate | A timeout adds an eligible backup. Refusal blocks the same action even with a fresh request ID. | The helper owns the clock, retries, deduplication and atomic decision. Index refusals by scope, agent, operation and logical target. Only the refuser or an explicitly designated policy superior can allow a new request. Reopening never approves it (#183). |
| Change policy or revoke | Neither responder role can edit policy. | A distinct administrator controls enrollment and revisions outside the approver's writable account. Invalidate outstanding grants and fail closed when freshness is unknown (#182). |
| Execute or resume | The preview cannot act. Continue does not grant permission. | The execution helper must recheck ownership, policy, current target, pause and expiry. Require a new decision after any material change. |

For example, a support worker can respond to a stuck test dialog in their scope. When they are unavailable the designated backup can respond after escalation. A team lead outside that scope still cannot respond. When a worker leaves, revoking the grant also invalidates pending requests for that person.

**Trust boundary.** A terminal, environment variable, local role label or editable policy file cannot establish a person's identity. Processes under one OS user can share or modify data. Use separate OS accounts with restricted storage and a separately administered helper where OS permissions suffice. Use a managed VM or separate host when an actor controls the host account, stronger isolation is required or shared desktop access would cross scopes. A VM controlled by that same actor cannot protect against the host administrator. If no independent trust boundary is available, keep organizational approval disabled.

## Test scope

The page includes every fictional case for comparison. It is an educational preview, unsuitable for access control. A selector simulates a role, and the refusal and delivery scenarios supply a fixed snapshot. #183 owns the stateful timer, notification retries, refusal persistence and races. #182 owns OS isolation. No live messages or production deployments are part of this example.

<a id="hebrew"></a>
## תצוגה מקדימה של זהויות והרשאות

בחרו סוכן לדוגמה, תפקיד, תרחיש ודקה. התוצאה מציינת אם האדם רשאי להשיב לבקשה. היא אינה מעניקה הרשאה, שולחת הודעה או מפעילה סוכן.

- **זהות ותחום** — סוכן שלא צורף במפורש נשאר אישי. לסוכן ארגוני יש מזהה, תחום, אחראי, משאב, פעולות מותרות, תוקף וגרסת מדיניות. תפקיד בכיר אינו מקנה גישה לתחום אחר.
- **הפרדת סמכויות** — במודל המוצע האחראי לסוכן אינו רשאי לאשר את בקשותיו. ניהול המדיניות ניתן למנהל נפרד. עובד ראשי ומחליף אינם רשאים לשנות את המדיניות מכוח תפקידם.
- **הסלמה** — בחרו במחליף של Bravo. בדקה 0 הוא ממתין, בדקה 5 הוא רשאי להשיב, בדקה 12 הרשאתו פוקעת ובדקה 15 הבקשה פוקעת. כשל מסירה סופי מעביר מיד לשלב המחליף. הזמנים נועדו להדגמה בלבד.
- **סירוב** — בקשה זהה נחסמת גם אם קיבלה מזהה חדש. רק המסרב או גורם בכיר שהוסמך במפורש רשאים לאפשר הגשה מחדש. עדיין נדרשת החלטה חדשה.
- **בידוד** — מסוף ומשתני סביבה אינם מוכיחים זהות. לפני שימוש ממשי נדרשת הפרדה בחשבונות מערכת ובאחסון, ובמידת הצורך בסביבה וירטואלית או במחשב נפרד בניהול מהימן. אם ההפרדה אינה אפשרית, אישור ארגוני נשאר כבוי.
