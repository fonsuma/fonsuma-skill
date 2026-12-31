# What the results mean

## Kinds of price

All prices are in yuan (CNY) and can change until checkout. `price_type` says which one it is.

| `price_type` | Meaning |
| --- | --- |
| `public` | JD's public price. |
| `masked` | JD hides some digits. There is no number in `price`, only the text in `price_display`. Never complete the digits. |
| `page` | The price displayed on Taobao's product page. |
| `promo` | A promotional price on Taobao. |
| `list` | The price before a sale on Taobao. The current price may be lower. |
| `converted` | The yuan price on Taobao's overseas site. |

`coupon_price` is the price after a coupon, `original_price` the one before a sale, `price_max` the most expensive variant. Without `price_type`, go by the list below.

## On each marketplace

<!-- facts: written by scripts/sync_spec.mjs from the website's list -->
- **Taobao & Tmall** (`taobao`). Search results often show a promotional price, and the product page can be considerably higher. One bottle we tested was ¥49 in search and ¥349 on its page. Search results do not include units sold. To list a shop’s products, use its link in the shop123456.taobao.com format. Only Tmall shops are supported at present, and prices are shown before any sale.
- **JD** (`jd`). JD does not show units sold. The number of reviews is provided instead. Use JD variants to compare prices across versions. Stock and delivery refer to JD’s default region. Your address and discounts can change what you see at checkout.
- **Douyin Mall** (`douyin`). Search results do not include the shop name. It is available in the product details. A search usually returns five products, and further pages are not available. Search results and product details sometimes come without a price, options or units sold. These lookups are charged as usual. The most detailed reviews come first, and most of them are positive. Request more pages for a balanced view. Shop products are not available yet.
- **Xiaohongshu** (`xiaohongshu`). This covers products in shops, not posts. Some reviews contain only a star rating, without text. Shop products are not available yet.
- **Pinduoduo** (`pinduoduo`). Units sold is the total since the product was listed, not the current month. Some product links cannot be opened. These lookups are not charged.
- **Xianyu** (`xianyu`). Prices are asking prices, not final sale prices. Reviews are about the seller, not the item. Some searches return no results. These are not charged.
- **1688** (`1688`). Search results show the lowest price, which usually requires a larger order. Prices assume you meet the minimum order. A photo search requires the web address of a picture. Right-click the picture on a web page and copy its address.
<!-- end of facts -->

## Notes

Each entry in `notes` has a `code`, the facts, and a `text` that can be passed on.

| `code` | Meaning |
| --- | --- |
| `price_type` | Which kinds of price are in the result, and how many of each. |
| `missing_fields` | Fields the marketplace did not provide, and for how many results. Charged as usual. Another lookup may have them and is charged again. |
| `incomplete` | Fewer results came than were requested. `reason` says why: `no_answer`, `unavailable`, `unreadable`, `time_limit` or `repeated_results`. If nothing new came at all but there are more pages, that is free, and `missing` or `--after` goes on from there. |
| `no_answer`, `unavailable` | This marketplace gave nothing. Not charged. The others are not affected. |
| `nothing_found` | It answered, and there is nothing. Not charged. |
| `not_charged` | Lines of a batch that failed, with the `reason`. |
| `repeated` | Lines of a batch that are the same as an earlier line. Charged once. |
| `sort_not_applied`, `filter_not_applied` | The marketplace ignored the requested order or filter. Do not present the result as sorted or filtered. |
| `sort_not_verifiable`, `filter_not_verifiable` | It could not be checked. Say so. |
| `filter_mismatches` | Some results do not match the filter. |
| `second_source` | The main source stopped, and some results come from another one. Duplicates are removed, the order may differ. |
| `automatic_reviews` | The buyer wrote nothing and the marketplace gave five stars. Do not count these as praise. |
| `sample` | How many reviews were checked, and how many of them are for the requested variant. |
| `default_region` | JD's stock and delivery are for its default region, not for the customer's address. |
| `more` | There are more results, or more pages to look at. Repeat the lookup with this marketplace only and `--after NUMBER`. It is a new lookup with its own cost. After `shop`, use `fonsuma run search` with the same keyword. |
| `paused` | This marketplace was paused when the shopping request was quoted. Not searched, not charged. |
| `no_details` | The details or the reviews of a compared product did not come. Not charged. |
| `not_compared` | A `deep` request stopped after its search, with the `reason`, such as `not_enough_credits`. |
| `no_recommendation` | Nothing fits closely enough to be recommended. Do not present the first results as a recommendation. |
| `plan_ended` | The search was done and charged, the comparison was not. `reason` says why: the plan ended (`plan_expired`), prices changed (`plan_changed`), or Fonsuma does not know the plan any more (`not_found`). |

`unreadable` means that the marketplace sent an incomplete reply. It does not mean that the product is gone.
