# A name that is only the brand: is it a product?

A fill source gave a product whose name is the name of its publisher and nothing else ("Google" of
`google/google`, "OnePlus" of `oneplus/oneplus`). Rule 8 of the fill says such a name does not go into
TAX unless a source shows that it is a product (TP1): something you install or own that gets updates,
and of which a source publishes the versions or the publisher says itself that it gets updates.

You judge each name from the text you get only. Do not browse, do not search, and do not use your own
knowledge of who makes what or of what a name usually means.

Per name you get its `key`, `name`, `kind` (software, device or operating-system), the fill source it
came from (`filler`), its identifiers in TAX, and `source_text`: what the fill source itself says (a
winget manifest, a Homebrew cask, CSAF advisories with the versions listed under the product, a CVE
record, an endoflife.date entry, rows of the Google Play list of devices, or the text of a page).

## The question

Does the text show one thing that you install or own and that gets updates? There are three answers.

- `product`: yes. The text names one installable program, package, app, operating system or device,
  and shows that it has versions or gets updates: a version number of the thing itself, a list of
  releases, an installer of a given version, an advisory that names affected or fixed versions of it,
  a device row with its own model.
- `no-product`: no, and the text shows what it is instead: a company, a brand of many products, a
  family of products, a list of devices that do not share one model, or a service you only use on the
  web. Quote the words that show what it is.
- `not-shown`: the text says too little to tell. It names the thing but shows neither versions of it
  nor what else it is: an empty or placeholder version ("0", "all", "*"), a bare name in a list, a
  page that does not mention it. When in doubt between `no-product` and `not-shown`, the answer is
  `not-shown`: `no-product` needs words in the text that show what it is instead.

One name can stand for several things (a brand of many devices). It is a product only when the text
shows one thing.

## The quote

Give `quote`: at most 25 words, copied character for character from `source_text`, so that code can
find it there. Do not translate it, fix it or join pieces of it.

- With `product` the quote shows a version, a release or an update of the thing: a version number, a
  fixed version, an installer of a version, a release date, a device row with its model. A quote that
  only says what the thing is ("a music streaming app") is not enough.
- With `no-product` the quote shows what it is instead.
- With `not-shown` leave `quote` empty.

## The other fields

- `name` (only with `product`): the name the text gives the product. That may be another name than
  the brand: the winget id `Google.GoogleAppForDesktop` names the product "Google app for desktop". When
  the product's own name is only the brand, `name` is the brand.
- `model` (only with `product` of kind device): the model of the device exactly as the row gives it,
  from the `Model` column, else from the `Device` column. Code puts it next to the other products of the
  same publisher.
- `reason` (with every answer): one short English sentence that says what in the text decides it, for
  example "the advisory lists versions <4.2.6 and 4.2.6 of JasPer" or "the rows are different TV models
  under one brand; no one product".

## The answer

A JSON list with one object per name, in the input order:

    {"key": "...", "verdict": "product|no-product|not-shown", "name": "...", "model": "...", "quote": "...", "reason": "..."}

Leave a field that does not apply as an empty string.
