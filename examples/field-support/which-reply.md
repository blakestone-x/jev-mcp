# Which reply counts?

The front desk transfers a fictional museum call to the gallery.
After entry 3, the gallery asks: **“Would you like audio guides?”**

| Arrival | Desk | Reply |
| --- | --- | --- |
| 3 | gallery | yes |
| 4 | gallery | no |
| 5 | gallery | yes |
| 6 | front | yes |

Reply 3 arrived too early. Reply 6 came from the previous desk.
Try linking replies 4 and 5 to the question. The words never change.

<details open>
<summary>Link only reply 4</summary>

**Accepted: no.** Reply 4 matches the reviewed booking.

</details>

<details>
<summary>Switch the link to reply 5</summary>

**Accepted: yes.** Reply 5 contradicts the reviewed booking.

</details>

<details>
<summary>Link both replies</summary>

**Conflict.** The two answers disagree. The later one doesn’t automatically win.

</details>

<details>
<summary>Link neither reply</summary>

**Missing.** Both replies belong to another question. Leave this one unanswered.

</details>

<details>
<summary>Link only reply 4 again, but check when it was spoken</summary>

**Missing.** The “no” arrived late. It ended at **950 ms**, before the question began at **1000 ms**. The link alone was misleading.

</details>

These are scripted annotations, not proof of what anyone heard.
[Inspect the timed trace](consensus/timed-turn.json) or try the four link choices locally.
From the repository root, choose a new filename and open it in a browser:

```sh
python -B -S examples/field-support/turn_demo.py --output turn.html
```
