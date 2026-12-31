# Orders, files and exit codes

## Commands

| Command | What it does | Cost |
| --- | --- | --- |
| `fonsuma capabilities` | What can be looked up where, for how many credits, and what is paused. | free, no key |
| `fonsuma check LINK` | Whether links can be used. `--resolve` follows a short link and needs the key. | free |
| `fonsuma shop KEYWORD` | Finds something to buy on the marketplaces that suit the request, after approval. `--quote-only` stops after the quote. | credits, the quote is free |
| `fonsuma quote LOOKUP TARGET` | The most a lookup can cost. `--file list.csv` prices a list. | free, no key |
| `fonsuma run LOOKUP TARGET` | Runs one lookup after approval. | credits |
| `fonsuma batch FILE` | Runs up to 100 lookups after approval. | credits |
| `fonsuma status NUMBER` | Progress. Without a number, which lookups work right now. | free |
| `fonsuma get NUMBER` | Shows a result again. | free |
| `fonsuma resume NUMBER` | Continues after an interruption. Nothing is paid for twice. | free, a shopping plan costs what was approved |
| `fonsuma find NUMBER` | Asks what became of an order. Without a number, lists the orders on this computer. | free |
| `fonsuma missing NUMBER` | What a result still lacks, with a price. `--run` buys it after approval. | free, credits with `--run` |
| `fonsuma cancel NUMBER` | Stops what has not started, closes an order that was never confirmed, or gives up a shopping plan. | free |
| `fonsuma export NUMBER` | Saves a result as `csv`, `jsonl` or `md`. | free |
| `fonsuma credits` | Credits left and the limits of the key. | free |

NUMBER is a lookup (`lk_…`), a batch (`bt_…`), an order (`fz-…`) or a shopping plan (`sp_…`). The first letters of an order or plan number are enough.

## How an order stays single

1. The quote is shown. A yes, or `--yes --max-credits N`, approves it. Above N nothing is sent.
2. An order number is written to disk, and only then is the order sent, with the quote and the approved limit.
3. If the reply is lost, the program asks Fonsuma about that number. It never sends it again.
4. `not received` proves nothing, because the order may still be on its way. Running the same command again therefore closes the old number first. After that, a late arrival is refused, and a new order starts with a new quote.
5. If the records at Fonsuma were deleted at the customer's request, Fonsuma only says that the order was handled. It may have been charged. Nothing is bought in its place until `fonsuma cancel NUMBER` gives it up. After that the same command is a new purchase.

The same request cannot have two open orders on one computer, even from two terminals. Once its result has been shown, the same command is a new purchase.

## Shopping plans

`shop` gets a plan from Fonsuma with the marketplaces, the highest cost and a number, `sp_…`. After approval the plan is written to disk and carried out: first the search, a lookup `lk_…`, and in `deep` mode the details and reviews of up to two products, a batch `bt_…`.

- Fonsuma charges a plan once, however often its request arrives. So after a lost connection the program repeats the approved request, and never asks for a second plan while the first one may be running.
- The next step only starts when the plan is continued. `resume`, or the same command, does that within the approved cost. `status`, `find` and `get` only read.
- A plan ends 30 minutes after its quote, or when prices change. After that it buys nothing more. `resume` still shows what a plan has found, for 30 days. If the details had not been started by then, there is no comparison, and they are not charged.
- If a plan never ran before its end, `resume` says so. Then nothing was charged, and it cannot run any more. The same command starts a new request, with a new quote and its own approval.
- Only when Fonsuma does not know a plan any more can nobody say whether it ran. The program says that too. Look for the search in the [history](https://fonsuma.com/console/history) of the console before you start again, then run `fonsuma cancel NUMBER`.
- `get` with the number of a finished plan shows all of it. Otherwise the number of a plan means its search, also for `export` and `missing`. Use the batch number for the details and reviews.

## Lists

Up to 100 lookups. The names are the ones in [lookups.md](lookups.md).

- `.jsonl`: one object per line, such as `{"action": "product", "marketplace": "jd", "id": "100012043978"}`. Write numbers as text.
- `.csv`: the first line names the columns, such as `action,marketplace,id`. Separate several marketplaces with `|`.
- Text: one keyword or link per line, with `--action`, such as `fonsuma batch links.txt --action product`.

Lines that cannot run stop a command with `--yes` before anything is sent. `--skip-invalid` runs the others.

## Exit codes

| Code | `state` | Charged |
| --- | --- | --- |
| 0 | `finished`, `quoted`, `accepted` | as reported |
| 1 | `unexpected`, a fault in this program | check with `fonsuma find` |
| 2 | `not_understood` | no |
| 3 | `approval_needed`, `declined`, `over_limit`, `closed` | no |
| 4 | `refused`, for example no credits or a limit of the key | no |
| 5 | `nothing_found` | no |
| 6 | `incomplete` | as reported |
| 7 | `running` | when it finishes, once |
| 8 | `unconfirmed`, `deleted` | not known here |
| 9 | `offline` | no |
| 130 | `interrupted` | check with `fonsuma resume` |

## JSON

One object on standard output. `result` is what the API returned, with one exception: a `next_page` that is a long token is replaced by `"more": true`. Continue with `--after NUMBER`.

For a shopping plan, `order` is its number, `lookup_id` its search and `batch_id` its details and reviews. `result` has the products in `search.items` and, in `deep` mode, `recommendations`.

```json
{
  "state": "incomplete",
  "exit_code": 6,
  "order": "fz-0f7c…",
  "lookup_id": "lk_5b1e…",
  "credits": {"approved": 73, "used": 20, "left": 4980},
  "notes": [{"code": "no_answer", "marketplace": "taobao", "text": "Taobao & Tmall: no response, not charged."}],
  "next": ["fonsuma missing lk_5b1e…"],
  "result": {"items": []}
}
```

`message` explains any other ending, `error` has Fonsuma's own code, and `messages` lists what happened on the way.

## Export

`fonsuma export NUMBER --output results.csv --fields marketplace,id,title,price,url`. Long numbers are kept as text, with an apostrophe in front in a CSV file. Text that a spreadsheet would run as a formula gets one too. An existing file is not replaced without `--overwrite`. What is still running cannot be exported yet.
