# A name that is only the brand: is it a product?

A fill source gave a product whose name is the name of its publisher and nothing else ("Google" of
`google/google`, "OnePlus" of `oneplus/oneplus`). Rule 8 of the fill says such a name does not go into
TAX unless a source shows that it is a product (TP1): something you install or own that gets updates,
and of which a source publishes the versions or the publisher says itself that it gets updates.

You judge each name from the text you get only. Do not browse, do not search, and do not use your own
knowledge of who makes what or of what a name usually means. If the text does not show that it is a
product, the answer is `no-product`: that is the default.

Per name you get its `key`, `name`, `kind` (software, device or operating-system), the fill source it
came from (`filler`), its identifiers in TAX, and `source_text`: what the fill source itself says (a
winget manifest, a Homebrew cask, CSAF advisories, a CVE record, an endoflife.date entry, rows of the
Google Play list of devices, or the text of a page).

## The question

Does the text show one thing that you install or own and that gets updates?

- `product`: yes. The text names one installable program, package, app, operating system or device,
  and shows that it has versions or gets updates: a version number of the thing itself, a list of
  releases, an installer of a given version, an advisory that names fixed versions of it, a device
  row with its own model. Give the `quote` from the text that shows it, at most 25 words, word for word.
  Give `name`: the name the text gives the product. That may be another name than the brand: the
  winget id `Google.GoogleAppForDesktop` names the product "Google app for desktop"; a cask named
  "Threema" for "Threema Desktop" names "Threema Desktop". Keep the brand out of `name` when something
  is left without it; when the product's own name is only the brand, `name` is the brand.
- `no-product`: no. The text names the company, a brand, a family of many products, a list of devices
  that do not share one model, a service you only use on the web, or it does not say enough. Give in
  `reason` what the text shows instead.

One name can stand for several things (a brand of many devices). It is a product only when the text
shows one thing.

## The answer

A JSON list with one object per name, in the input order:

    {"key": "...", "verdict": "product|no-product", "name": "...", "quote": "...", "reason": "..."}

`name` and `quote` only with `product`. `reason` with every name, a product too: one short English
sentence that says what in the text decides it, for example "the manifest installs JackTrip 3.0.1, an audio program" or "the rows
are different TV models under one brand; no one product".
