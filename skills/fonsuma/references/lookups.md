<!-- Written by scripts/sync_spec.mjs from the website's own list. Do not edit by hand. -->
# Lookups, options and fields

`fonsuma quote LOOKUP TARGET [options]` shows the price. `fonsuma run LOOKUP TARGET [options]` runs it after approval. Prices are not listed here because they change. Use `fonsuma capabilities` for current prices, typical waiting times and anything that is paused.

## Lookups

| Lookup | What it does | Target | Marketplaces |
| --- | --- | --- | --- |
| `search` | Search for products | a keyword, with `--marketplaces` | taobao, jd, douyin, xiaohongshu, pinduoduo, xianyu, 1688 |
| `photo` | Search by photo | the web address of a picture | 1688 |
| `product` | Get product details | a link | taobao, jd, douyin, xiaohongshu, pinduoduo, xianyu, 1688 |
| `skus` | Get JD variants | a link | jd |
| `description_images` | Get JD detail images | a link | jd |
| `complete_skus` | Get all Taobao variants | a link | taobao |
| `reviews` | Get reviews | a link | taobao, jd, douyin, xiaohongshu, pinduoduo, xianyu, 1688 |
| `summary` | Get a review summary | a link | jd, 1688 |
| `questions` | Get buyer questions | a link | jd |
| `shop` | Get a shop’s products | a link | taobao, jd, pinduoduo, xianyu, 1688 |
| `seller` | Get a shop profile | a link | jd, pinduoduo, xianyu, 1688 |
| `factories` | Find factories | a keyword | 1688 |
| `wholesale` | Find wholesale products | a keyword | 1688 |
| `keywords` | Get keyword ideas | a keyword, with `--marketplaces` | jd, pinduoduo, xianyu, 1688 |
| `trending` | Get trending searches | none, with `--marketplaces` | pinduoduo, xianyu, 1688 |

For everything about one product, `--marketplace NAME --id NUMBER` from an earlier result can replace the link.

## Options of a lookup

| Option | Used with | Meaning |
| --- | --- | --- |
| `--marketplaces` | `search` | Required. One or more of `taobao`, `jd`, `douyin`, `xiaohongshu`, `pinduoduo`, `xianyu`, `1688`. |
| `--limit` | `search` | The number of products per marketplace, up to 100. If omitted, one page is returned, which is 5 to 20 products. |
| `--page` | `search`, `reviews`, `questions`, `shop`, `factories`, `wholesale` | To retrieve more results, send the same request again with the `next_page` value that was returned. Leave it out of the first request. |
| `--marketplace` | `product`, `skus`, `description_images`, `complete_skus`, `reviews`, `summary` | Together with `id`, can be used instead of `url`. |
| `--id` | `product`, `skus`, `description_images`, `complete_skus`, `reviews`, `summary` | The product number from a search result. |
| `--limit` | `skus` | 1 to 100 variants. Defaults to 10. Charged per returned variant. No pagination. |
| `--sort` | `reviews` | JD only. `default` uses JD’s order. `newest` puts recent reviews first. |
| `--filter` | `reviews` | JD only. Choose `all` (default), `positive`, `neutral`, `negative`, `with_photos`, `with_videos` or `with_followup`. |
| `--same-sku` | `reviews` | JD only. Keep only reviews with a matching `item_id` within the sample. |
| `--limit` | `reviews` | Reviews to check, up to 100. Defaults to one page. For consecutive JD pages use multiples of 10 to avoid skipping reviews. |
| `--limit` | `questions` | The number of questions, up to 100. If omitted, one page is returned. |
| `--limit` | `shop` | The number of products, up to 100. If omitted, one page is returned. |
| `--limit` | `factories` | The number of factories, up to 100. If omitted, one page of about 20 is returned. |
| `--sort` | `wholesale` | `dropship_30d` puts the most dropshipped first, `price_asc` and `price_desc` sort by price, `newest` by listing date. If omitted, 1688’s own order is used. |
| `--min-price` | `wholesale` | The lowest price per piece, in yuan. A product is listed if any of its options is in the range, so the `price` of the cheapest option can be outside it. |
| `--max-price` | `wholesale` | The highest price per piece, in yuan, applied in the same way. |
| `--limit` | `wholesale` | The number of products, up to 100. If omitted, one page of 50 is returned. |
| `--marketplaces` | `keywords` | Required. One or more of `jd`, `pinduoduo`, `xianyu`, `1688`. |
| `--marketplaces` | `trending` | Required. One or more of `pinduoduo`, `xianyu`, `1688`. |
| `--after` | `search`, `reviews`, `questions`, `shop`, `factories`, `wholesale` | The number of an earlier result (`lk_…`). Continues where it stopped, for one marketplace. Use this instead of `--page`, whose value can be a thousand characters long. |

## Shopping requests

`fonsuma shop KEYWORD [options]` is for anything to buy or to source. Fonsuma chooses the marketplaces by what is wanted, and the quote names them. `--quote-only` stops after the quote.

| `--mode` | What it does |
| --- | --- |
| `quick` | Searches the two or three marketplaces that suit the request best. For speed or low cost. |
| `full` | Searches all available marketplaces, up to seven. This is the default. |
| `deep` | Also looks up details and one page of reviews of up to two shortlisted products, and compares them. |

| `--intent` | What is wanted |
| --- | --- |
| `retail` | Buy new. New products from retail marketplaces. This is the default. |
| `low_price` | Lowest price. New products, with lower prices ranked higher. |
| `used` | Second-hand. Second-hand listings, compared by condition and the seller’s sales. |
| `wholesale` | Wholesale. Suppliers and bulk listings, compared by minimum order and repeat purchases. |
| `popular` | Trending. Products sold on content platforms, Xiaohongshu and Douyin first. |

Without `--intent`, Fonsuma reads it from the keyword. With `--marketplaces`, only those are searched.

## Fields

Marketplaces show different things, so a result only has the fields that the marketplace provided. A missing field is not zero.

### In every result

For one lookup.

| Field | Meaning |
| --- | --- |
| `lookup_id` | The number of this lookup. Use it to retrieve the result again, free of charge. |
| `credits_used`, `credits_left` | Credits used by this lookup, and the credits that remain. |
| `marketplaces` | When several marketplaces are searched: the `name`, `status`, `count` and `next_page` of each. |
| `next_page` | Send it as `page` to retrieve the next page. `null` means there are no further results. The next page always starts on a new full page. To read every result in turn, set `limit` to whole pages. |
| `missing_fields` | Details that the marketplace did not return this time, such as `price`. The lookup is charged as usual. A later one may include them and is charged separately. |
| `missing_counts` | In lists: how many results lack each of these details. |
| `incomplete` | Present only when a marketplace stopped part of the way: the number `requested`, the number `delivered` and the `reason`. Only the pages that were returned are charged. You can [request the rest](https://fonsuma.com/docs/results/) separately. |
| `checks` | Present only when you ask for a sort order or a filter. `sort` and `filter` are `confirmed`, `not_applied` or `not_verifiable`. `filter_mismatches` is the number of results that do not match the filter. |
| `from_second_source` | The number of results that came from a second source, after the first stopped part of the way. Reviews that cannot be told apart from one already returned are left out: the same date and the same wording, not counting punctuation, symbols and emoji. The order can differ. |
| `marketplace` | The marketplace that the result comes from, when only one is looked up. |
| `fetched_at` | The time of the lookup, in Beijing time. |

### Products

`search`, `photo` and `shop`, in `items`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `id`, `url` | The marketplace, the product number and the link. |
| `title` | The original title on the marketplace, in Chinese. |
| `price`, `price_max` | Price in yuan. Where there is a range, `price` is the lowest and `price_max` the highest. |
| `price_type` | JD uses `public` for a public price and `masked` for a partly hidden one. A masked price omits the numeric `price`. `converted` is the yuan price on Taobao’s overseas site. On Taobao, `page` is the displayed price, `promo` the promotional price and `list` the price before a sale. |
| `coupon_price`, `original_price` | The price after the coupon, and the price before any sale. |
| `currency` | Always `CNY`. |
| `shop_name`, `shop_url` | The name and page of the shop. |
| `is_tmall`, `sold_by_jd` | Whether the shop is a Tmall store, and whether the product is sold by JD itself. |
| `sold_count`, `sold_label` | Units sold. Where the marketplace shows a rounded figure, `sold_label` keeps the original text, such as 2万+ (over 20,000). |
| `sold_30d` | Units sold in the last 30 days, where the marketplace shows it. |
| `review_count`, `good_rate`, `repeat_rate` | Number of reviews, positive rate and repeat purchase rate. The last two are percentages. |
| `min_order` | The minimum order quantity, on 1688 only. |
| `in_stock`, `stock` | Whether the product is available, and the remaining stock. |
| `city`, `want_count`, `posted_at` | The shipping location. On Xianyu, also the number of interested buyers and the date posted. |
| `image_url`, `fetched_at` | The main photo and the time of the lookup. |

### Product details

`product` and `complete_skus`, in addition to the fields of a product.

| Field | Meaning |
| --- | --- |
| `options` | Variants with prices and stock. Taobao may include a variant ID (`id`) and photo (`image_url`). JD provides links to individual variants. |
| `details`, `images` | Specifications, including those available on JD, and product photos. |
| `detail_images`, `video_url` | Images in the description on Taobao, Xiaohongshu and 1688, and the product video on 1688. Use `description_images` separately for JD. |
| `price_display`, `price_masked` | JD’s price text and whether any digits are hidden. |
| `color`, `size` | Color and size of the selected JD variant. |
| `variant_count` | The number of variants JD reports for the product. |
| `stock_region`, `stock_state`, `stock_state_label` | JD’s stock region, availability code and original label. |
| `collected_at` | When the JD data was collected. |
| `delivery_scope` | JD stock and delivery apply to the default region (`default`). Confirm the date for your address at checkout. |
| `shipping_estimate_text` | Douyin’s estimate of when the seller will dispatch the order. |
| `brand`, `model`, `government_subsidy` | JD only. |
| `billion_subsidy`, `subsidy_price` | JD only: whether the product is in the Ten Billion Subsidy program, and its price there. |
| `listed_at`, `warranty`, `ranking` | JD only: the listing date, the warranty and the sales ranking. |
| `services` | Service promises such as free returns, on JD and 1688. |
| `delivery_note`, `return_policy`, `shipping_note` | JD’s own wording on delivery, returns and shipping, in Chinese. |
| `description`, `condition` | Xianyu only: the seller’s description and the condition of the item. |
| `view_count`, `favorite_count` | Xianyu only: how many people viewed the item and how many saved it. |
| `shop_rating`, `shop_sold_count` | The shop’s rating out of 5, and its total units sold. |
| `shipping_fee`, `ship_from` | The shipping fee and location. 0 means free shipping. |
| `price_tiers` | 1688 only: the price at each order quantity, where the supplier sets them. |

### JD variants

`skus`, in `skus`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `title`, `image_url` | Marketplace, product title and variant photo. |
| `id`, `url`, `name` | JD variant number, link and name. |
| `is_requested` | Whether the variant matches the number in your request. |
| `price`, `price_type`, `currency` | Price in yuan (CNY) and its type. A masked price omits `price`. |
| `price_display`, `price_masked` | JD’s price text and whether any digits are hidden. |
| `on_sale`, `is_presale`, `purchase_limit` | Whether the variant is listed for sale or preorder, and how many a buyer can order. |
| `stock_region`, `collected_at` | Region of the stock check and when the data was collected. |
| `sold_by_jd`, `government_subsidy` | Whether JD sells the variant directly and whether it qualifies for a government subsidy. |
| `billion_subsidy`, `subsidy_price` | Whether the variant is in the Ten Billion Subsidy program and its price there. |
| `stock`, `in_stock`, `stock_state` | Stock count, availability and status code. |
| `properties` | Variant attributes such as color and size. |
| `variant_count` | The number of variants JD reports for the product. |
| `delivery_note` | JD’s own wording on delivery. |
| `delivery_scope` | JD stock and delivery apply to the default region (`default`). Confirm the date for your address at checkout. |

### JD detail images

`description_images`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `id`, `url` | The marketplace, the product number and the link. |
| `detail_images` | Image links in the order they appear in the description. |

### Reviews

`reviews`, in `reviews`. The sample counts are next to the list, not inside it.

| Field | Meaning |
| --- | --- |
| `has_video` | Whether a JD review includes video. |
| `item_id`, `same_sku` | On JD, the purchased variant number and whether it matches the requested number. A missing number cannot establish a match. |
| `useful_count`, `review_append_days` | On JD, helpful votes and days between the original review and the follow-up. |
| `rating`, `positive` | One to five stars. Xianyu only distinguishes positive and negative reviews. |
| `text`, `later_comment` | The review text and any follow-up review. |
| `posted_at`, `option` | The review date and the version purchased. |
| `quantity`, `repeat_buyer` | Quantity purchased, on 1688 only. Whether the buyer ordered again, on 1688 and JD. |
| `service_rating`, `delivery_rating` | Xiaohongshu and Pinduoduo only. |
| `tags`, `photos` | Review tags and buyers’ photos. |
| `auto_review` | `true` when the buyer left no text and the marketplace assigned five stars automatically. |
| `review_filters` | JD sort order and filters used for the lookup. |
| `sampled_count`, `matched_count` | JD reviews sampled before filtering and the number with the requested variant ID. A review returned twice is counted once, and automatic reviews are included. |
| `mixed_count`, `unknown_sku_count` | JD reviews with a different variant ID and reviews without a variant ID, counted before filtering. These two counts plus matched_count equal sampled_count. |

### Review summary

`summary`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `rating`, `review_count` | The marketplace, the average rating out of 5 and the number of reviews. |
| `good_rate`, `neutral_rate`, `bad_rate` | The share of positive, neutral and negative reviews, in percent. |
| `good_count`, `neutral_count`, `bad_count` | The number of reviews of each kind, on JD only. |
| `labels` | JD shows rounded figures. This keeps the original text, such as 50万+ (over 500,000). |
| `with_photos`, `with_video`, `follow_up_count` | Reviews with photos, with video, and with a follow-up. |
| `auto_review_count` | Reviews that the marketplace filled in automatically because the buyer wrote nothing. |
| `tags` | The most frequent comments, each with the number of buyers who made it. |

### Buyer questions

`questions`, in `questions`.

| Field | Meaning |
| --- | --- |
| `question`, `asked_at` | The question and the date it was asked. |
| `answer_count` | The number of answers in total. |
| `answers` | Up to two answers, each with `text` and `answered_at`. `by_seller` is `true` when the shop answered. |

### Shop profile

`seller`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `id`, `name`, `url` | The shop’s or seller’s name, number and page. |
| `rating`, `good_rate`, `review_count` | Rating out of 5, positive rate in percent and number of reviews. |
| `follower_count`, `sold_count`, `sold_label`, `product_count` | Followers, total units sold and items for sale. |
| `sold_by_jd`, `credit_level`, `open` | Whether JD runs the shop, the credit level on Xianyu, and whether the shop is open. |
| `city`, `services`, `description`, `tags` | Location, service promises, introduction and frequent comments. |
| `factory`, `area_m2`, `employees` | Whether the supplier is a factory, its floor area in square meters and its number of staff. |
| `repeat_rate`, `response_rate`, `on_time_rate` | Repeat purchase rate, response rate and the rate of orders fulfilled, in percent. |
| `years_on_1688`, `interested_buyers` | Years on 1688 and the number of interested buyers. |
| `super_factory`, `verified_merchant`, `badge` | Badges granted by 1688. |
| `audits`, `rankings`, `makes` | Companies that audited the factory, its rankings on 1688 and its main products. |
| `address`, `established_at`, `company` | 1688 factories only: address, founding date and registered company. |
| `equipment`, `production_lines`, `monthly_output`, `yearly_trade` | 1688 factories only: machines, production lines, monthly output and yearly trade. |
| `processing`, `customization`, `certificates`, `min_order`, `vat_invoice`, `patents` | 1688 factories only: custom work, options, certificates, minimum order, VAT invoice and patents. |
| `photos`, `video_url` | 1688 factories only: photos and a video of the factory. |

### Factories

`factories`, in `factories`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `id`, `name` | The marketplace, and the factory’s number and name. |
| `url`, `city` | The factory’s page and location. |
| `factory`, `area_m2`, `employees` | Whether the supplier is a factory, its floor area in square meters and its number of staff. |
| `repeat_rate`, `response_rate`, `on_time_rate` | Repeat purchase rate, response rate and the rate of orders fulfilled, in percent. |
| `years_on_1688`, `interested_buyers` | Years on 1688 and the number of interested buyers. |
| `super_factory`, `verified_merchant`, `badge` | Badges granted by 1688. |
| `audits`, `rankings`, `makes` | Companies that audited the factory, its rankings on 1688 and its main products. |
| `services`, `products` | What the factory offers, and up to a few sample products with title, link and photo. |
| `sponsored` | `true` when the factory paid for its place in the results. |

### Wholesale products

`wholesale`, in `offers`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `id`, `url` | The marketplace, the product number and the link. |
| `title`, `image_url` | The original title in Chinese, and the main photo. |
| `price`, `currency` | The price of one piece of the cheapest option, in yuan. |
| `sold_30d`, `sold_30d_label` | Units sold in the last 30 days, and the figure as shown on 1688. When 1688 only says fewer than 100, there is a label but no number. |
| `dropship_30d`, `dropship_30d_label` | Units dropshipped for resellers in the last 30 days, and the figure as shown. |
| `repeat_rate`, `quality_score` | Repeat purchase rate in percent, and the quality score out of 5. |
| `ship_24h_rate`, `ship_48h_rate` | Share of orders collected by the courier within 24 and 48 hours, in percent. |
| `dropship_free_shipping`, `pay_later` | Whether dropshipped orders ship free, and whether you can pay after delivery. |
| `services`, `listed_at` | Service promises, and the date the product was listed. |
| `shop_name`, `years_on_1688`, `seller_rank` | The supplier, its years on 1688 and its rank in the category. |
| `super_factory`, `verified_merchant` | Badges granted by 1688. |

### Search terms

`keywords` and `trending`, in `keywords`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `keyword`, `rank` | The marketplace, the search term in Chinese and its position. |
| `tags` | Notes from the marketplace, such as 近期热搜 (popular recently). |

### Quote of a shopping request

`shop`, before it runs.

| Field | Meaning |
| --- | --- |
| `mode`, `keyword` | The selected mode and one product keyword. |
| `plan_id`, `expires_at` | The plan number and its expiry in ISO 8601 format. Quotes are valid for 30 minutes. |
| `intent` | What the marketplaces were chosen for: the value you sent, or the one read from the keyword. |
| `marketplaces`, `unavailable` | Marketplaces in the search and those currently unavailable. |
| `candidate_marketplaces` | Marketplaces from which deep shopping picks products to compare. Empty in the other modes. |
| `search_credits`, `extra_credits` | Search cost and the upper limit for additional product and review lookups. |
| `candidate_limit` | Maximum number of products to check in detail. |
| `credits` | Maximum total charge. Copy this value to `max_credits` after approval. |
| `usd` | The same amount in US dollars. |
| `credits_left`, `enough` | Remaining balance, and whether both your account and this key cover the quote. If not, `reason` is the error code it would return. |

### Recommended products

`shop` in `deep` mode, in `recommendations`, the strongest match first. The results of the search are in `search`.

| Field | Meaning |
| --- | --- |
| `marketplace`, `id`, `title`, `url`, `shop_name`, `image_url` | Product and seller details from the marketplace. |
| `brand`, `model` | Brand and model from product details or specifications, when available. |
| `price`, `price_max`, `price_type`, `price_masked`, `price_display`, `currency` | Price, source and display text, as in product details. |
| `pack_count`, `price_per_piece` | The number of pieces sold together, and the price per piece in yuan. |
| `volume_ml` | The capacity stated in the title, in milliliters. |
| `condition`, `min_order`, `sold_count`, `repeat_rate`, `shop_sold_count`, `coupon_price` | Condition of second-hand goods, minimum order, units sold, repeat purchase rate, the shop’s total sales and the price after a coupon, where available. |
| `details` | Up to 12 specifications as stated by the seller. |
| `grams`, `price_per_gram`, `origin` | For goods sold by weight, the weight in grams and yuan per gram. Also the stated origin, where available. |
| `in_stock`, `stock_region`, `stock_state`, `collected_at` | Availability, region, stock status and collection time. |
| `delivery_scope`, `delivery_note`, `shipping_estimate_text` | JD’s delivery scope and wording, or Douyin’s dispatch estimate. |
| `sampled_count`, `matched_count` | JD reviews sampled before filtering and the number with the requested variant ID. A review returned twice is counted once, and automatic reviews are included. |
| `review_count_checked` | Distinct, readable reviews used in the comparison. JD requires a matching variant ID. Automatic reviews are excluded. |
| `negative_count`, `followup_count`, `photo_count` | Reviews with negative feedback, follow-ups or photos in this sample. |
| `same_sku_count`, `auto_count` | Confirmed variant matches used in the comparison and automatic reviews excluded during comparison. |
| `mixed_count`, `unknown_sku_count` | Reviews for other variants and reviews with an unknown variant. JD counts both before filtering. |
| `signals` | What supports the comparison and what remains uncertain. |
| `examples` | Up to three review excerpts, favoring negative feedback and follow-ups. |

### Signals

What a recommendation is based on, and what is still uncertain. In `signals` of a recommended product.

| Signal | Meaning |
| --- | --- |
| `jd_self` | JD marks the listing as sold by JD. |
| `flagship_claim` | The shop name includes a flagship claim. Check the seller’s identity separately. |
| `product_missing` | Product details were temporarily unavailable. The comparison uses the search listing and any available reviews. |
| `partial_match` | The title does not contain every word of the keyword. |
| `origin_claim` | The seller states an origin, which has not been verified. |
| `listing_price` | The product page returned no price. The price shown comes from the search results, which were retrieved at a different moment. |
| `mixed_packs`, `mixed_sizes` | The compared products differ in the number of pieces per pack or in capacity, so their prices are not directly comparable. |
| `min_order_applies` | The price applies from the minimum order quantity. |
| `price_masked`, `price_unknown`, `stock_unknown` | Some price digits are hidden, the price is missing or stock is unknown. |
| `default_region` | JD uses a default region for stock and delivery. |
| `same_sku`, `mixed_skus`, `sku_unverified` | Some reviews match the variant, other variants were excluded, or some variant numbers are unknown. |
| `auto_excluded`, `photo_reviews`, `no_reviews` | Automatic reviews were excluded, buyers included photos, or there were no usable reviews. |
